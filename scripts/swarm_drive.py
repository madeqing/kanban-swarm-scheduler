"""
swarm_drive.py — 步骤驱动器
===========================

接收完整任务定义 JSON,串行执行所有 step。
每个 step 内部是 swarm(并行 workers → verifier → synthesizer)。

特性:
- 自动重试(整 step 重启,默认 3 次)
- 步骤间产物串联: 提取 synthesizer 产物 → 注入下个 step 的 goal
- 状态持久化(workspace/task_id/state.json),支持中断恢复
- 失败时清晰给出恢复指引

用法:
  # 启动或恢复
  python3 swarm_drive.py run --task examples/task.simple.json [--workspace DIR]

  # 查询当前状态
  python3 swarm_drive.py status --task-id T-xxx

  # 列出所有任务
  python3 swarm_drive.py list

退出码:
  0 = 全部完成
  2 = 配置错误
  3 = 用户需决策(blocked)
  4 = 连续 gave_up,需用户决策
  5 = 超时
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

# 跨平台兼容:subprocess 启动解释器用 sys.executable,而不是硬编码 "python3"
# (Windows 上没有 python3 命令,且 venv 路径也不一定在 PATH)
_PYTHON = sys.executable

sys.path.insert(0, str(Path(__file__).parent))

from lib_swarm import (  # noqa: E402
    StepBlocked,
    StepConfig,
    StepGaveUp,
    SwarmError,
    SwarmTopology,
    TaskState,
    WorkerSpec,
    RoleSpec,
    default_workspace_root,
    die,
    eprint,
    load_step_config,
    load_task_state,
    save_task_state,
    show_task,
    task_workspace,
)


# ---- 步骤状态机 -------------------------------------------------------


STEP_STATUS_PENDING = "pending"
STEP_STATUS_RUNNING = "running"
STEP_STATUS_DONE = "done"
STEP_STATUS_FAILED = "failed"
STEP_STATUS_BLOCKED = "blocked"


# ---- 工具函数 ----------------------------------------------------------


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def find_step_config(step_id: str, task_def: dict[str, Any], task_dir: Path) -> Path:
    """
    定位 step config 文件。优先:
    1. step config 里的 "config" 字段
    2. 同目录 steps/<step_id>.json
    3. examples 目录的同名文件
    """
    # 1) 显式声明
    for step in task_def.get("steps", []):
        if step.get("step_id") == step_id and "config" in step:
            p = Path(step["config"])
            if p.exists():
                return p.resolve()
            else:
                die(f"step {step_id} config 路径不存在: {p}", code=2)

    # 2) task_dir 下的 steps/<step_id>.json
    candidate = task_dir / "steps" / f"{step_id}.json"
    if candidate.exists():
        return candidate.resolve()

    die(f"无法定位 step {step_id} 的 config 文件", code=2)


def _collect_template_vars(task_def: dict[str, Any]) -> dict[str, str]:
    """
    把 task JSON 顶层所有 string 字段(包括嵌套 dict 里的 string 值,
    如 _LEADER_CONFIG.project_dir)收集成 {{xxx}} 替换表。

    设计意图:leader 可以把"任务级配置"(如 project_dir、target_dir、api_url)
    放在 task 顶层任意位置(包括嵌套 dict),只要值的字符串里出现 {{key}},
    都会在 worker body / goal 里被替换为该 key 对应的值。

    冲突策略:嵌套里同名 key 顶层覆盖(更靠近顶层的优先级高)。
    """
    out: dict[str, str] = {}
    def walk(obj: Any) -> None:
        if isinstance(obj, dict):
            for k, v in obj.items():
                if isinstance(v, str) and v:  # 非空字符串当作变量
                    # 顶层 key 覆盖嵌套里的相同 key
                    if k not in out:
                        out[k] = v
                walk(v)
        elif isinstance(obj, list):
            for item in obj:
                walk(item)
    walk(task_def)
    return out


def _apply_placeholders(text: str, vars: dict[str, str]) -> str:
    """把 {{key}} 用 vars[k] 替换。未找到的 key 保留原样(让 swarm step 自己处理)。"""
    if not text or not vars:
        return text
    import re as _re
    pattern = _re.compile(r"\{\{(\w+)\}\}")
    def repl(m):
        key = m.group(1)
        if key in vars:
            return vars[key]
        return m.group(0)  # 未替换的占位符保留
    return pattern.sub(repl, text)


def build_inline_step_config(
    step_def: dict[str, Any],
    step_id: str,
    upstream_handoff: Optional[dict[str, Any]],
    task_def: Optional[dict[str, Any]] = None,
) -> StepConfig:
    """
    当 task JSON 内联 step 定义(无外部 config 文件)时,
    直接从 dict 构造 StepConfig。

    v1.5 起:支持 {{key}} 占位符替换,从 task_def 顶层收集变量。
    """
    # 收集替换变量(整 task 范围,跨 step 共享)
    template_vars = _collect_template_vars(task_def or {})

    goal_raw = step_def.get("goal", "")
    goal = _apply_placeholders(goal_raw, template_vars)
    if upstream_handoff:
        handoff_text = json.dumps(upstream_handoff, ensure_ascii=False, indent=2)
        goal = f"{goal}\n\n## 上一步交付物 (来自 {upstream_handoff.get('source_step', '?')})\n```json\n{handoff_text}\n```"

    workers = []
    for w in step_def.get("workers", []):
        workers.append(WorkerSpec(
            profile=w["profile"],
            title=_apply_placeholders(w.get("title", w["profile"]), template_vars),
            body=_apply_placeholders(w.get("body", ""), template_vars),
            skills=w.get("skills", []),
            priority=w.get("priority", 0),
        ))

    verifier_data = step_def.get("verifier", {"profile": "tester", "title": "审查"})
    synth_data = step_def.get("synthesizer", {"profile": "default", "title": "整合"})

    return StepConfig(
        step_id=step_id,
        title=_apply_placeholders(step_def.get("title", step_id), template_vars),
        goal=goal,
        workers=workers,
        verifier=RoleSpec(
            profile=verifier_data["profile"],
            title=_apply_placeholders(verifier_data.get("title", "verifier"), template_vars),
            body=_apply_placeholders(verifier_data.get("body", ""), template_vars),
            skills=verifier_data.get("skills", []),
        ),
        synthesizer=RoleSpec(
            profile=synth_data["profile"],
            title=_apply_placeholders(synth_data.get("title", "synthesizer"), template_vars),
            body=_apply_placeholders(synth_data.get("body", ""), template_vars),
            skills=synth_data.get("skills", []),
        ),
        max_step_retries=step_def.get("max_step_retries", 3),
        wait_max_runtime=step_def.get("wait_max_runtime", 1800),
        wait_poll_interval=step_def.get("wait_poll_interval", 30),
    )


# ---- 步骤执行 ----------------------------------------------------------


def _stream_wait(cmd: list[str]) -> "subprocess._CompletedProcess[str]":
    """
    v1.6:用 Popen 跑 cmd,line-by-line streaming 到 sys.stderr,
    并收集完整 stdout 返回 _CompletedProcess-like 对象。

    解决:before 用 capture_output=True 阻塞,user 看不到进度。

    v1.8.1:加 encoding='utf-8' errors='replace' 修 Windows GBK codec
    撞 ANSI 进度行时的 UnicodeDecodeError(后台 thread 报 _readerthread 异常)
    —— 不修则 user 在 log 里看到 stack trace,以为跑炸了。
    看到一行 'swarm_step wait (max 900s)' 后静默 5-15 分钟,然后才一次性 dump
    最终结果。streaming 让 user 实时看到 worker/verifier/synth 状态变化。

    修复时间点:2026-07-02 真实跑 task.hermes-tool.json 时发现(user 反馈 '看不到进度')。
    """
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,  # merge stderr into stdout for streaming
        text=True,
        bufsize=1,  # line buffered
        encoding="utf-8",
        errors="replace",  # v1.8.1:Windows GBK codec 撞 ANSI/emoji 时不报 UnicodeDecodeError
    )
    out_lines: list[str] = []
    try:
        assert proc.stdout is not None
        for line in proc.stdout:
            out_lines.append(line)
            sys.stderr.write(line)
            sys.stderr.flush()
    finally:
        proc.wait()
    class _R:
        def __init__(self, rc, out):
            self.returncode = rc
            self.stdout = out
            self.stderr = ""  # merged into stdout
    return _R(proc.returncode, "".join(out_lines))


def run_step_inline(
    step_id: str,
    step_def: dict[str, Any],
    upstream_handoff: Optional[dict[str, Any]],
    state: TaskState,
    workspace: Path,
    task_def: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """
    运行一个 inline step(无外部 config 文件)。
    通过 subprocess 调 swarm_step.py start + wait。
    返回:handoff 字典(给下个 step 用)
    """
    # 写临时 step config 到 workspace
    step_dir = workspace / "steps" / step_id
    step_dir.mkdir(parents=True, exist_ok=True)
    attempt = state.step_attempts.get(step_id, 0) + 1
    state.step_attempts[step_id] = attempt
    attempt_dir = step_dir / f"attempt-{attempt}"
    attempt_dir.mkdir(exist_ok=True)
    state.final_metadata["last_update"] = now_iso()
    save_task_state(state, workspace)

    # 构造 StepConfig
    step_cfg = build_inline_step_config(step_def, step_id, upstream_handoff, task_def=task_def)
    config_path = attempt_dir / "config.json"
    config_path.write_text(json.dumps({
        "step_id": step_cfg.step_id,
        "title": step_cfg.title,
        "goal": step_cfg.goal,
        "workers": [vars(w) for w in step_cfg.workers],
        "verifier": vars(step_cfg.verifier),
        "synthesizer": vars(step_cfg.synthesizer),
        "max_step_retries": step_cfg.max_step_retries,
        "wait_max_runtime": step_cfg.wait_max_runtime,
        "wait_poll_interval": step_cfg.wait_poll_interval,
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    # 调 swarm_step.py start
    start_args = [
        _PYTHON,
        str(Path(__file__).parent / "swarm_step.py"),
        "start",
        "--config", str(config_path),
        "--created-by", "kanban-swarm-scheduler",
    ]
    state_path = attempt_dir / "start.json"
    eprint(f"[drive] step {step_id} attempt {attempt}: swarm_step.py start")
    result = subprocess.run(start_args, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode != 0:
        raise SwarmError(
            f"swarm_step start 失败 (exit={result.returncode}):\n"
            f"  stdout: {result.stdout}\n  stderr: {result.stderr}"
        )
    topology_data = json.loads(result.stdout)
    state_path.write_text(result.stdout, encoding="utf-8")
    topology = SwarmTopology(**topology_data["topology"])
    state.steps[step_id] = topology
    save_task_state(state, workspace)

    # 调 swarm_step.py wait
    wait_args = [
        _PYTHON,
        str(Path(__file__).parent / "swarm_step.py"),
        "wait",
        "--root-id", topology.root_id,
        "--worker-ids", ",".join(topology.worker_ids),
        "--verifier-id", topology.verifier_id,
        "--synthesizer-id", topology.synthesizer_id,
        "--max-runtime", str(step_cfg.wait_max_runtime),
        "--poll", str(step_cfg.wait_poll_interval),
    ]
    eprint(f"[drive] step {step_id} attempt {attempt}: swarm_step.py wait (max {step_cfg.wait_max_runtime}s)")
    # v1.6:streaming wait 进度(同 _stream_wait)
    wait_result = _stream_wait(wait_args)
    wait_log = attempt_dir / "wait.json"
    wait_log.write_text(json.dumps({
        "returncode": wait_result.returncode,
        "stdout": wait_result.stdout,
        "stderr": wait_result.stderr,
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    if wait_result.returncode == 0:
        # v1.8.2:stdout 里既有 [swarm_step] 进度行 又有末尾 JSON 输出,
        # 不能直接 json.loads(wait_result.stdout)。从后往前找第一个
        # 以 '{' 开头(可能含空白)的行作为 JSON。
        stdout_text = wait_result.stdout or ""
        json_text = None
        for line in reversed(stdout_text.splitlines()):
            stripped = line.lstrip()
            if stripped.startswith("{"):
                json_text = stripped
                break
        if json_text is None:
            raise SwarmError(
                f"swarm_step wait 成功但 stdout 找不到 JSON:末尾 200 字符 = {stdout_text[-200:]!r}"
            )
        wait_data = json.loads(json_text)
        return {
            "source_step": step_id,
            "synthesizer_summary": wait_data.get("synthesizer_summary", ""),
            "synthesizer_id": topology.synthesizer_id,
            "root_id": topology.root_id,
            "outcome": wait_data.get("outcome", "completed"),
        }

    # 失败处理
    if wait_result.returncode == 3:  # blocked
        raise StepBlocked(step_id, "user intervention required", topology.synthesizer_id)
    if wait_result.returncode == 4:  # gave_up
        last_err = wait_result.stdout + " | " + wait_result.stderr
        raise StepGaveUp(step_id, topology.synthesizer_id, last_err[:500])
    raise SwarmError(
        f"swarm_step wait 返回 {wait_result.returncode}:\n  "
        f"stdout: {wait_result.stdout[:500]}\n  stderr: {wait_result.stderr[:500]}"
    )


def run_step_external(
    step_id: str,
    step_def: dict[str, Any],
    state: TaskState,
    workspace: Path,
    task_dir: Path,
) -> dict[str, Any]:
    """
    运行一个外部 step(config 文件指向独立 JSON)。
    """
    config_path = find_step_config(step_id, task_def, task_dir)
    attempt = state.step_attempts.get(step_id, 0) + 1
    state.step_attempts[step_id] = attempt
    eprint(f"[drive] step {step_id} attempt {attempt} from {config_path}")

    # 调 swarm_step.py start(不 stream:start 输出 JSON,eprint 噪音混进 stdout 会破坏 json.loads)
    start_args = [
        _PYTHON,
        str(Path(__file__).parent / "swarm_step.py"),
        "start",
        "--config", str(config_path),
    ]
    eprint(f"[drive] step {step_id} attempt {attempt}: swarm_step.py start")
    start_proc = subprocess.run(start_args, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if start_proc.returncode != 0:
        raise SwarmError(f"swarm_step start 失败:\n{start_proc.stdout}\n{start_proc.stderr}")
    topology_data = json.loads(start_proc.stdout)
    topology = SwarmTopology(**topology_data["topology"])
    state.steps[step_id] = topology
    save_task_state(state, workspace)

    # wait
    step_cfg = load_step_config(config_path)
    wait_args = [
        _PYTHON,
        str(Path(__file__).parent / "swarm_step.py"),
        "wait",
        "--root-id", topology.root_id,
        "--worker-ids", ",".join(topology.worker_ids),
        "--verifier-id", topology.verifier_id,
        "--synthesizer-id", topology.synthesizer_id,
        "--max-runtime", str(step_cfg.wait_max_runtime),
        "--poll", str(step_cfg.wait_poll_interval),
    ]
    eprint(f"[drive] step {step_id} attempt {attempt}: waiting (max {step_cfg.wait_max_runtime}s)")
    # v1.6:streaming wait 进度(同 run_step_inline 改法)
    wait_result = _stream_wait(wait_args)
    if wait_result.returncode == 0:
        wait_data = json.loads(wait_result.stdout)
        return {
            "source_step": step_id,
            "synthesizer_summary": wait_data.get("synthesizer_summary", ""),
            "synthesizer_id": topology.synthesizer_id,
            "root_id": topology.root_id,
        }
    if wait_result.returncode == 3:
        raise StepBlocked(step_id, "user intervention required", topology.synthesizer_id)
    if wait_result.returncode == 4:
        raise StepGaveUp(step_id, topology.synthesizer_id, wait_result.stdout[:500])
    raise SwarmError(f"swarm_step wait 失败: {wait_result.stdout}\n{wait_result.stderr}")


# ---- 主驱动 -----------------------------------------------------------


def execute_task(task_def: dict[str, Any], workspace_root: Path) -> int:
    """
    串行执行 task_def 中所有 step。
    返回最终退出码。
    """
    task_id = task_def.get("task_id") or f"T-{uuid.uuid4().hex[:8]}"
    task_def["task_id"] = task_id
    tenant = task_def.get("tenant", f"ks-{task_id.lower()}")
    workspace = task_workspace(task_id, workspace_root)
    workspace.mkdir(parents=True, exist_ok=True)

    # 写入原始 task 定义副本
    task_def_path = workspace / "task.json"
    task_def_path.write_text(json.dumps(task_def, ensure_ascii=False, indent=2), encoding="utf-8")

    # 加载或初始化 state
    state = load_task_state(workspace) or TaskState(task_id=task_id)
    state.task_id = task_id  # 确保 task_id 同步
    state.final_metadata["title"] = task_def.get("title", task_id)
    state.final_metadata["started_at"] = state.final_metadata.get("started_at") or now_iso()
    state.final_metadata["__ws_path__"] = str(workspace)  # 给 _sync_board_to_state 用
    save_task_state(state, workspace)

    # 注册 SIGINT 处理器:用户 Ctrl+C 时保存当前 state 并退出
    import signal as _signal

    def _on_sigint(sig, frame):  # noqa: ARG001
        eprint(f"\n[drive] ⚠️  收到中断信号,正在保存当前 state 到 {workspace / 'state.json'} ...")
        try:
            state.final_metadata["interrupted_at"] = now_iso()
            save_task_state(state, workspace)
            eprint("[drive] state 已保存。下次 `swarm_drive.py run` 会从断点续跑(已完成 step 跳过)。")
        except Exception as exc:
            eprint(f"[drive] 保存 state 失败:{exc}")
        sys.exit(130)  # 128+SIGINT(2)

    try:
        _signal.signal(_signal.SIGINT, _on_sigint)
    except (AttributeError, ValueError):
        pass  # Windows 上 SIGINT 处理可能不可用,正常

    # 启动时:先 sync 一次板子状态(防止上一次 SIGTERM 没保存时本地 stale)
    _sync_board_to_state(state)

    steps = task_def.get("steps", [])
    if not steps:
        die("task 必须包含至少一个 step", code=2)

    eprint(f"[drive] task {task_id}: {task_def.get('title', '')}")
    eprint(f"[drive] workspace: {workspace}")
    eprint(f"[drive] 共 {len(steps)} 个 step")

    upstream_handoff: Optional[dict[str, Any]] = None

    for step_def in steps:
        step_id = step_def["step_id"]
        max_retries = step_def.get("max_step_retries", 3)
        step_done = step_id in state.steps and _step_is_done(state, step_id)

        if step_done:
            eprint(f"[drive] step {step_id} 已完成,跳过")
            upstream_handoff = state.final_metadata.get("handoffs", {}).get(step_id)
            continue

        attempt = 0
        last_error: Optional[Exception] = None
        while attempt < max_retries:
            attempt += 1
            eprint(f"\n[drive] === step {step_id} attempt {attempt}/{max_retries} ===")
            # v1.8 fix:启动新 attempt 前,先 archive 上一次 attempt 的板子任务
            # (避免 3 个 attempts 同时在跑浪费 token —— 之前真跑 task.hermes-tool 发现)
            if attempt > 1:
                prev = state.steps.get(step_id)
                if prev:
                    prev_tenant = f"ks-{step_id.lower()}"
                    _archive_previous_attempt_tasks(state, step_id)
            try:
                if "config" in step_def:
                    handoff = run_step_external(step_id, step_def, state, workspace, task_def_path.parent)
                else:
                    handoff = run_step_inline(step_id, step_def, upstream_handoff, state, workspace, task_def=task_def)

                # 成功:写入 handoff,跳出重试
                state.final_metadata.setdefault("handoffs", {})[step_id] = handoff
                state.final_metadata["last_update"] = now_iso()
                save_task_state(state, workspace)
                upstream_handoff = handoff
                last_error = None
                break

            except StepBlocked as exc:
                eprint(f"[drive] step {step_id} BLOCKED: {exc.reason}")
                state.final_metadata["blocked_at"] = now_iso()
                state.final_metadata["blocked_step"] = step_id
                state.final_metadata["blocked_task_id"] = exc.task_id
                save_task_state(state, workspace)
                _print_recovery_hint(workspace, exc.task_id)
                return 3

            except StepGaveUp as exc:
                last_error = exc
                eprint(f"[drive] step {step_id} attempt {attempt} gave_up: {exc.last_error[:200]}")
                if attempt >= max_retries:
                    state.final_metadata["failed_step"] = step_id
                    state.final_metadata["failed_reason"] = str(exc.last_error)[:500]
                    state.final_metadata["failed_attempts"] = attempt
                    save_task_state(state, workspace)
                    _print_recovery_hint(workspace, exc.task_id)
                    return 4
                time.sleep(10)  # 重试前冷却

            except SwarmError as exc:
                last_error = exc
                eprint(f"[drive] step {step_id} attempt {attempt} 错误: {exc}")
                if attempt >= max_retries:
                    state.final_metadata["failed_step"] = step_id
                    state.final_metadata["failed_reason"] = str(exc)[:500]
                    state.final_metadata["failed_attempts"] = attempt
                    save_task_state(state, workspace)
                    return 5
                time.sleep(5)

        if last_error is not None and step_id not in state.final_metadata.get("handoffs", {}):
            eprint(f"[drive] step {step_id} 最终失败: {last_error}")
            return 5

    # 全部 step 完成
    state.final_metadata["status"] = "completed"
    state.final_metadata["completed_at"] = now_iso()
    save_task_state(state, workspace)
    eprint(f"\n[drive] === task {task_id} 全部完成 ===")
    eprint(f"[drive] state: {workspace / 'state.json'}")
    return 0


def _archive_previous_attempt_tasks(state: TaskState, step_id: str) -> None:
    """
    v1.8:archive 上一次 attempt 创建的 kanban tasks。
    之前大坑:attempts 同时跑浪费 token ×3(N)，现在删掉旧的避免浪费。
    同时也清理掉 state.steps[step_id] 里旧 root/worker/verifier/synth IDs。
    """
    prev = state.steps.get(step_id)
    if not prev:
        return
    to_archive: list[str] = []
    for key in ("root_id", "verifier_id", "synthesizer_id"):
        tid = getattr(prev, key, None)
        if tid:
            to_archive.append(tid)
    for wid in getattr(prev, "worker_ids", []) or []:
        to_archive.append(wid)
    # 用 hermes kanban archive 归档
    for tid in to_archive:
        try:
            subprocess.run(
                ["hermes", "kanban", "archive", tid],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15,
            )
        except Exception as exc:
            eprint(f"[drive] ⚠️  archive {tid} 失败:{exc}")
    # 清掉 state 里旧的 step 拓扑(让 drive 用 attempt_dir 配置)
    if step_id in state.steps:
        del state.steps[step_id]
    save_task_state(state, state_steps_dir := Path(state.final_metadata.get("__ws_path__", ".")))


def _sync_board_to_state(state: TaskState) -> None:
    """
    启动时把板子上的 step 状态同步到本地 state.json(保守策略)。

    场景:上一次 drive 进程被 SIGTERM/SIGKILL 杀掉,本地 state 没机会写 done,
    但板子上 step 其实跑成功了。再次 `swarm_drive.py run` 时,如果不 sync,
    会把已 done 的 step 又跑一遍。

    保守策略:**只有当 step 的所有 workers + verifier + synthesizer 板子上都 done**,
    才把这个 step 标 done(v1.3 之前只看 synth 会误判)。否则让 drive 重跑。
    """
    import time as _time

    any_synced = False
    for step_id, topology in state.steps.items():
        # 已经标 done 的 skip
        if step_id in state.final_metadata.get("handoffs", {}):
            continue

        # 收集这个 step 所有相关 task ID
        all_ids = list(topology.worker_ids) + [topology.verifier_id, topology.synthesizer_id]
        all_ids = [tid for tid in all_ids if tid]
        if not all_ids:
            continue

        statuses: dict[str, str] = {}
        for tid in all_ids:
            try:
                result = subprocess.run(
                    ["hermes", "kanban", "show", tid, "--json"],
                    capture_output=True,
                    text=True,
                    timeout=8,
                )
                if result.returncode != 0 or not result.stdout.strip():
                    statuses[tid] = "unknown"
                    continue
                data = json.loads(result.stdout)
                task = data.get("task", data)
                statuses[tid] = task.get("status", "unknown")
            except (FileNotFoundError, subprocess.TimeoutExpired, json.JSONDecodeError):
                statuses[tid] = "unknown"

        # 保守判断:只有全部 done 才标 done;有 blocked/failed 也立即标记
        if all(s == "done" for s in statuses.values()):
            state.final_metadata.setdefault("handoffs", {})[step_id] = {
                "source_step": step_id,
                "synthesizer_id": topology.synthesizer_id,
                "root_id": topology.root_id,
                "outcome": "synced_from_board",
                "synced_at": now_iso(),
                "verified_statuses": statuses,
            }
            state.final_metadata["last_update"] = now_iso()
            eprint(f"[drive] 🔄 step {step_id} 板子上全部 done,从板子 sync 到本地 state(避免重跑)")
            any_synced = True
        elif any(s == "blocked" for s in statuses.values()):
            state.final_metadata["blocked_at"] = now_iso()
            state.final_metadata["blocked_step"] = step_id
            state.final_metadata["blocked_task_id"] = next(
                (tid for tid, st in statuses.items() if st == "blocked"), None
            )
            state.final_metadata["last_update"] = now_iso()
            eprint(f"[drive] 🚫 step {step_id} 板子上有 blocked task,标记本地 state (statuses={statuses})")
            any_synced = True
        elif any(s == "failed" for s in statuses.values()):
            state.final_metadata["blocked_at"] = now_iso()
            state.final_metadata["blocked_step"] = step_id
            state.final_metadata["blocked_task_id"] = next(
                (tid for tid, st in statuses.items() if st == "failed"), None
            )
            state.final_metadata["last_update"] = now_iso()
            eprint(f"[drive] ❌ step {step_id} 板子上有 failed task,标记本地 state (statuses={statuses})")
            any_synced = True
        else:
            # 还有 worker/verifier/synth 不是 done(可能是 running / todo)
            # 不主动 sync,让 drive 正常重跑
            eprint(f"[drive] ⏳ step {step_id} 板子上尚未全部完成 (statuses={statuses}),本次将继续尝试")

    if any_synced:
        try:
            ws_path = state.final_metadata.get("__ws_path__")
            if ws_path:
                save_task_state(state, Path(ws_path))
        except Exception as exc:
            eprint(f"[drive] 保存 sync 后的 state 失败:{exc}")


def _step_is_done(state: TaskState, step_id: str) -> bool:
    """检查 step 是否在之前的运行中已完成(通过 handoffs dict 推断)。"""
    handoffs = state.final_metadata.get("handoffs", {})
    return step_id in handoffs


def _print_recovery_hint(workspace: Path, task_id: str) -> None:
    eprint("\n" + "=" * 60)
    eprint("恢复指引")
    eprint("=" * 60)
    eprint(f"  workspace: {workspace}")
    eprint(f"  查看 task: hermes kanban show {task_id}")
    eprint(f"  查看日志: hermes kanban log {task_id}")
    eprint(f"  手动决策:")
    eprint(f"    解除 block: hermes kanban unblock {task_id}")
    eprint(f"    重新派发:   hermes kanban dispatch {task_id}")
    eprint(f"    完成(FIX后):hermes kanban complete {task_id} --summary '...fix done'")
    eprint(f"    失败(GIVE_UP后):hermes kanban fail {task_id} --reason '...'")
    eprint(f"  恢复 drive: python3 scripts/swarm_drive.py run --task {workspace / 'task.json'}")
    eprint("=" * 60)


# ---- 子命令 -----------------------------------------------------------


def _sync_step_artifacts_to_project_dir(state: TaskState, step_id: str, task_def: dict[str, Any]) -> None:
    """
    v1.8:把 step worker 写出的代码文件从 worker workspace 复制到 task JSON
    _LEADER_CONFIG.project_dir 指定的真实项目目录。

    之前大坑(2026-07-02 真跑 task.hermes-tool):dev LLM 在 hermes 给的
    workspace 里写代码,不会写到用户目标目录。如果不 sync,S2/S3 worker
    引用 {{project_dir}}/hermes_finder.py 时找不到。

    同步策略:扫描该 step 所有 worker workspace,把 .py / .md / .txt / .yaml
    / .json / 配置文件 cp 到 project_dir 同名路径(覆盖式)。无 project_dir
    字段就跳过(纯 dev task 设计)。
    """
    leader_cfg = task_def.get("_LEADER_CONFIG") or {}
    project_dir = leader_cfg.get("project_dir")
    if not project_dir:
        return
    project_dir_path = Path(project_dir)
    if not project_dir_path.exists():
        try:
            project_dir_path.mkdir(parents=True, exist_ok=True)
        except Exception as exc:
            eprint(f"[drive] ⚠️  无法创建 project_dir {project_dir}:{exc}")
            return

    step = state.steps.get(step_id)
    if not step:
        return
    # 找到所有 worker workspace,从那里拉文件
    candidate_dirs: list[Path] = []
    worker_ids = getattr(step, "worker_ids", []) or []
    for wid in worker_ids:
        # hermes 默认 workspace 在 kanban/workspaces/<id>/
        cand = Path("C:/Users/ASUS/AppData/Local/hermes/kanban/workspaces") / wid
        if cand.exists():
            candidate_dirs.append(cand)
    # 也考虑 synth 的 workspace
    synth_id = getattr(step, "synthesizer_id", None)
    if synth_id:
        cand = Path("C:/Users/ASUS/AppData/Local/hermes/kanban/workspaces") / synth_id
        if cand.exists():
            candidate_dirs.append(cand)

    if not candidate_dirs:
        return

    exts = {".py", ".md", ".txt", ".yaml", ".yml", ".json", ".sh", ".bat"}
    synced: list[str] = []
    seen: set[str] = set()
    for src_dir in candidate_dirs:
        for f in src_dir.iterdir():
            if not f.is_file():
                continue
            if f.suffix.lower() not in exts:
                continue
            # 跳过嵌套目录(__pycache__, .pytest_cache 等)
            if "__pycache__" in str(f) or ".pytest_cache" in str(f):
                continue
            # 避免重复 cp 同一个文件
            key = str(f)
            if key in seen:
                continue
            seen.add(key)
            dest = project_dir_path / f.name
            try:
                dest.write_bytes(f.read_bytes())
                synced.append(f.name)
            except Exception as exc:
                eprint(f"[drive] ⚠️  cp {f.name} 失败:{exc}")

    if synced:
        eprint(f"[drive] 📦 同步 {len(synced)} 个文件到 {project_dir}:")
        for s in synced:
            eprint(f"   - {project_dir / s}")


def cmd_run(args: argparse.Namespace) -> int:
    task_def_path = Path(args.task).resolve()
    if not task_def_path.exists():
        die(f"task 配置文件不存在: {task_def_path}", code=2)
    task_def = json.loads(task_def_path.read_text(encoding="utf-8"))
    workspace_root = Path(args.workspace).resolve() if args.workspace else default_workspace_root()
    workspace = task_workspace(task_def.get("task_id", "T-dryrun"), workspace_root)

    if args.dry_run:
        _print_dry_run_plan(task_def, task_def_path, workspace_root)
        # 顺手做 profile 预检
        _preflight_profile_check(task_def)
        return 0

    rc = execute_task(task_def, workspace_root)
    # v1.8:全部 step 跑完,最后做一次 artifact 同步到 project_dir
    if rc == 0:
        state_path = workspace / "state.json"
        if state_path.exists():
            try:
                state = load_task_state(workspace) or TaskState(task_id=task_def.get("task_id","T-?"))
                for step in task_def.get("steps", []):
                    sid = step.get("step_id")
                    if sid:
                        _sync_step_artifacts_to_project_dir(state, sid, task_def)
            except Exception as exc:
                eprint(f"[drive] ⚠️  最后 artifact sync 失败:{exc}")
    return rc
    final_out.parent.mkdir(parents=True, exist_ok=True)
    final_out.write_text(final_md, encoding="utf-8")


def _print_dry_run_plan(task_def: dict[str, Any], task_path: Path, workspace_root: Path) -> None:
    """打印 DRY-RUN 计划:会做什么、创建什么 task、用什么 profile。"""
    eprint("=" * 70)
    eprint(f"[dry-run] task JSON: {task_path}")
    eprint(f"[dry-run] workspace root: {workspace_root}")
    title = task_def.get("title", "(no title)")
    eprint(f"[dry-run] title: {title}")
    tenant = task_def.get("tenant", "(default)")
    eprint(f"[dry-run] tenant: {tenant}")
    eprint(f"[dry-run] steps: {len(task_def.get('steps', []))}")
    eprint("")

    # 占位符检查:{{xxx}} 形式 —— v1.5:从任何嵌套位置收集可用 keys
    missing_placeholders, available_keys = _find_placeholders(task_def)
    placeholder_warnings = []
    if missing_placeholders:
        placeholder_warnings.append(f"发现 {len(missing_placeholders)} 个未替换的占位符:{missing_placeholders}")
    # 任何 string 字段的值,如果是占位符文字(如 "/path/to/your/repo" 或 "{{xxx}}")
    # 说明用户复制后没改,也要警告
    placeholder_template_values = _find_placeholder_template_values(task_def)
    if placeholder_template_values:
        placeholder_warnings.append(
            f"字段值看起来是占位模板,没改成实际值:{placeholder_template_values}"
        )
    if placeholder_warnings:
        for w in placeholder_warnings:
            eprint(f"[dry-run] ⚠️  {w}")
        eprint("[dry-run]    worker 会按字面内容去执行(扫描字面 '/path/to/your/repo' 等)")
        eprint("[dry-run]    修法:打开 task JSON,把模板值改成实际路径/字符串")
        eprint("")

    # 每个 step 的展开计划
    all_profiles: set[str] = set()
    for i, step in enumerate(task_def.get("steps", []), 1):
        sid = step.get("step_id", "?")
        stitle = step.get("title", sid)
        wait_max = step.get("wait_max_runtime", 1800)
        max_retry = step.get("max_step_retries", 3)
        eprint(f"  ── Step {i}/{len(task_def.get('steps', []))}: {sid} — {stitle}")
        eprint(f"     wait_max_runtime: {wait_max}s ({wait_max // 60}min) | max_step_retries: {max_retry}")
        for j, w in enumerate(step.get("workers", []), 1):
            profile = w.get("profile", "?")
            wtitle = w.get("title", "(no title)")
            skills = w.get("skills", [])
            skills_str = f"  skills=[{', '.join(skills)}]" if skills else ""
            body_preview = (w.get("body") or "")[:80].replace("\n", " ")
            body_str = f"  body={body_preview!r}..." if body_preview else "  (no body)"
            eprint(f"     worker[{j}]: profile=`{profile}` title={wtitle!r}{skills_str}")
            eprint(f"                {body_str}")
            all_profiles.add(profile)
        v = step.get("verifier", {})
        s = step.get("synthesizer", {})
        eprint(f"     verifier:    profile=`{v.get('profile', '?')}` title={v.get('title', '?')!r}")
        eprint(f"     synthesizer: profile=`{s.get('profile', '?')}` title={s.get('title', '?')!r}")
        all_profiles.add(v.get("profile", ""))
        all_profiles.add(s.get("profile", ""))
        eprint("")

    eprint(f"[dry-run] 将涉及 profile: {sorted(p for p in all_profiles if p)}")
    eprint(f"[dry-run] kanban tasks 预计创建: {1 + sum(1 + len(s.get('workers', [])) + 2 for s in task_def.get('steps', []))} (root + 每个 step 的 workers/verifier/synthesizer)")
    eprint(f"[dry-run] 状态写入: {workspace_root / 'workflow' / 'tasks' / '<task_id>' / 'state.json'}")
    eprint("[dry-run] 不会实际创建任何 kanban 任务")
    eprint("=" * 70)


def _find_placeholder_template_values(task_def: dict[str, Any]) -> list[str]:
    """
    检测顶层自定义字段的值是不是"占位模板字面值"(用户复制 task 没改)。

    启发式:值的字符串里包含 'your', 'placeholder', 'example', 'xxx', 'TODO',
    'CHANGEME' 或以 '/path/to/' / './your' / '<your' 开头。
    """
    if not isinstance(task_def, dict):
        return []
    markers = ["your", "placeholder", "example", "xxx", "todo", "changeme", "<your"]
    prefixes = ["/path/to/", "./your", "~/your", "<your", "${your"]
    findings: list[str] = []
    for k, v in task_def.items():
        if k in {"task_id", "title", "description", "tenant", "max_step_retries",
                 "steps", "created_by"}:
            continue
        if not isinstance(v, str):
            continue
        lv = v.lower()
        # 字符串值
        if any(m in lv for m in markers):
            findings.append(f"{k} = {v!r}")
            continue
        if any(v.startswith(p) for p in prefixes):
            findings.append(f"{k} = {v!r}")
    return findings


def _find_placeholders(task_def: dict[str, Any]) -> tuple[list[str], set[str]]:
    """扫描 task JSON 里所有 {{xxx}} 占位符。
    
    返回 (placeholder list, available_keys set)。
    placeholder 是 task 定义里用到的占位符;available_keys 是
    task_def 里所有可作为替换源的 key(从任意嵌套 dict / list 里收)。
    
    一个占位符 {{x}} 只算"未替换"如果 x 不在 available_keys 里。
    """
    import re as _re
    pattern = _re.compile(r"\{\{(\w+)\}\}")
    found: set[str] = set()
    available: set[str] = set()
    
    def collect_keys(obj: Any) -> None:
        """从任何嵌套位置收集 string-valued keys。"""
        if isinstance(obj, dict):
            for k, v in obj.items():
                if isinstance(v, str) and v:
                    available.add(k)
                collect_keys(v)
        elif isinstance(obj, list):
            for item in obj:
                collect_keys(item)
    
    def find_placeholders(obj: Any) -> None:
        if isinstance(obj, str):
            for m in pattern.finditer(obj):
                found.add(m.group(1))
        elif isinstance(obj, dict):
            for v in obj.values():
                find_placeholders(v)
        elif isinstance(obj, list):
            for item in obj:
                find_placeholders(item)
    
    collect_keys(task_def)
    find_placeholders(task_def)
    missing = sorted(p for p in found if p not in available)
    return missing, available


def _find_placeholder_template_values(task_def: dict[str, Any]) -> list[str]:
    """
    检测字段值是不是"占位模板字面值"(用户复制 task 没改)。

    启发式:值的字符串里包含 'your', 'placeholder', 'example', 'xxx', 'TODO',
    'CHANGEME' 或以 '/path/to/' / './your' / '<your' 开头。

    v1.5 调整:只查 *顶层* 字符串字段(避免 api.example.com 之类合法域名
    被 'example' 误判)。嵌套里的值都不查,因为 leader 把配置放嵌套
    是合法用法(变量通常放 _LEADER_CONFIG)。
    """
    if not isinstance(task_def, dict):
        return []
    markers = ["your", "placeholder", "example", "xxx", "todo", "changeme", "<your"]
    prefixes = ["/path/to/", "./your", "~/your", "<your", "${your"]
    findings: list[str] = []
    for k, v in task_def.items():
        # 嵌套 dict / list 不查(leader 设计的配置区)
        if isinstance(v, (dict, list)):
            continue
        if not isinstance(v, str):
            continue
        lv = v.lower()
        if any(m in lv for m in markers) or any(v.startswith(p) for p in prefixes):
            findings.append(f"{k} = {v[:50]!r}")
    return findings


def _preflight_profile_check(task_def: dict[str, Any]) -> None:
    """
    跑前预检:所有引用到的 profile 是否在 `hermes profile list` 存在。
    不存在 → 给清晰警告,告诉用户怎么补 profile 或改 task JSON。
    """
    try:
        result = subprocess.run(
            ["hermes", "profile", "list"],
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
        eprint(f"[dry-run] ⚠️  无法跑 `hermes profile list` ({exc}),跳过 profile 预检")
        return

    if result.returncode != 0:
        eprint(f"[dry-run] ⚠️  `hermes profile list` 退出码 {result.returncode},跳过预检")
        return

    # 解析 profile 名(简单启发式:第 1 列非空 + 跳过表头/分隔线)
    known: set[str] = set()
    for line in result.stdout.splitlines():
        line = line.strip()
        if not line or line.startswith("─") or "Profile" in line:
            continue
        parts = line.split()
        if parts:
            name = parts[0].lstrip("◆◇●").strip()
            if name and name != "Profile":
                known.add(name)

    # 收集 task JSON 中所有用到的 profile
    referenced: set[str] = set()
    for step in task_def.get("steps", []):
        for w in step.get("workers", []):
            p = w.get("profile")
            if p:
                referenced.add(p)
        v = step.get("verifier", {})
        s = step.get("synthesizer", {})
        for p in (v.get("profile"), s.get("profile")):
            if p:
                referenced.add(p)

    missing = referenced - known
    if missing:
        eprint("")
        eprint(f"[dry-run] ❌ 发现 {len(missing)} 个未注册 profile:{sorted(missing)}")
        eprint("[dry-run] 这会导致 worker 静默卡在 ready(详见 kanban-orchestrator skill 'Profiles are user-configured' 节)")
        eprint("[dry-run] 修复方法:")
        eprint("[dry-run]   方案 1:hermes profile create <name>  # 创建缺失 profile")
        eprint("[dry-run]   方案 2:编辑 task JSON,把不存在的 profile 改成已存在的(如 dev / tester / default)")
        eprint("")
    else:
        eprint(f"[dry-run] ✅ profile 预检通过,所有 {len(referenced)} 个 profile 都已注册: {sorted(referenced)}")


def cmd_status(args: argparse.Namespace) -> int:
    """查询 task 状态。
    1. 先查本地 state.json(完整进度,包括 step attempts / handoffs)
    2. 本地没找到 → fallback 到 hermes kanban show 看板子上状态
    """
    workspace_root = Path(args.workspace).resolve() if args.workspace else default_workspace_root()
    ws = task_workspace(args.task_id, workspace_root)
    state = load_task_state(ws)
    if state:
        print(_render_status_table(state))
        return 0

    # 本地没找到 → 看是不是一个 kanban board id
    eprint(f"[status] 本地 workspace 没找到 {args.task_id},尝试 hermes kanban show ...")
    try:
        result = subprocess.run(
            ["hermes", "kanban", "show", args.task_id, "--json"],
            capture_output=True,
            text=True,
            timeout=15,
        )
        if result.returncode == 0 and result.stdout.strip():
            data = json.loads(result.stdout)
            task = data.get("task", data)
            print(f"Task ID   : {task.get('id', args.task_id)}")
            print(f"Title     : {task.get('title', '(no title)')}")
            print(f"Status    : {task.get('status', '?')}")
            print(f"Assignee  : {task.get('assignee', '?')}")
            print(f"Tenant    : {task.get('tenant', '?')}")
            print(f"Source    : hermes kanban board (本地无 state.json)")
            print(f"\n详细:hermes kanban show {args.task_id}")
            return 0
        else:
            die(f"task {args.task_id} 在本地和板子上都找不到", code=2)
    except (FileNotFoundError, subprocess.TimeoutExpired, json.JSONDecodeError) as exc:
        die(f"task {args.task_id} 在本地没找到,查板子失败:{exc}", code=2)


def cmd_list(args: argparse.Namespace) -> int:
    """
    列所有 task。

    数据源两层:
      1. 本地 workflow/tasks/ 目录(state.json)—— 本机跑过的
      2. hermes kanban list --created-by kanban-swarm-scheduler —— 板子上的(包括被 archive 的)

    输出对齐的表格 + 一行总览。
    """
    workspace_root = Path(args.workspace).resolve() if args.workspace else default_workspace_root()
    tasks_dir = workspace_root / "workflow" / "tasks"

    rows: list[tuple[str, str, str, str, str]] = []  # (task_id, source, status, title, steps)

    # 1. 本地 workflow
    if tasks_dir.exists():
        for child in sorted(tasks_dir.iterdir()):
            state = load_task_state(child)
            if not state:
                continue
            meta = state.final_metadata
            rows.append((
                state.task_id,
                "local",
                meta.get("status", "in_progress"),
                meta.get("title", "")[:50],
                str(len(state.steps)),
            ))

    # 2. 板子上由本 skill 创建的(hermes kanban list 的 --tenant 是精确匹配,
    #    没有 "starts-with" 模式。策略:拉全部任务(--archived),在 client 端
    #    过滤 tenant 以 "ks-" 开头的)
    seen_roots = {r[0] for r in rows}
    try:
        result = subprocess.run(
            ["hermes", "kanban", "list", "--json", "--archived"],
            capture_output=True,
            text=True,
            timeout=15,
        )
        if result.returncode == 0 and result.stdout.strip():
            board_tasks = json.loads(result.stdout)
            for t in board_tasks:
                tid = t.get("id", "?")
                if tid in seen_roots:
                    continue
                tenant = (t.get("tenant") or "")
                # 本 skill 创建的 task 默认 tenant 形如 "ks-<step_id>"
                # (swarm_step.py: tenant = args.tenant or f"ks-{cfg.step_id.lower()}")
                if not tenant.startswith("ks-"):
                    continue
                rows.append((
                    tid,
                    "board",
                    t.get("status", "?"),
                    (t.get("title") or "")[:50],
                    str(t.get("max_retries", 0)),
                ))
                seen_roots.add(tid)
    except (FileNotFoundError, subprocess.TimeoutExpired, json.JSONDecodeError) as exc:
        eprint(f"[list] ⚠️  查 kanban 板子失败({exc}),只显示本地 task")

    if not rows:
        print("(无 task — 没在本地跑过,板子上也没用本 skill 创建的任务)")
        return 0

    # 对板子任务:只显示 root 任务(Swarm: [...] 命名的),过滤掉单个 worker/verifier/synth
    # 规则:title 以 "Swarm:" 开头(hermes kanban swarm 自动给 root 加这个前缀)
    # 对本地任务:保留全部(本地 task title 是用户自己定义的,如 "最小可用样例:代码审查 + 修复")
    def is_root(r: tuple[str, str, str, str, str]) -> bool:
        return r[1] != "board" or (r[3] or "").startswith("Swarm:")

    roots = [r for r in rows if is_root(r)]
    subs = [r for r in rows if not is_root(r)]
    if subs:
        # 只统计被过滤的 board 子任务
        filtered_subs = sum(1 for r in subs if r[1] == "board")
        if filtered_subs:
            eprint(f"  (另有 {filtered_subs} 个 worker/verifier/synth 子任务未显示,用 `hermes kanban show <root_id>` 看)")
        # 本地有非 Swarm: 开头的 task(正常用户 task),保留显示

    rows = roots

    # 排序:active 优先,然后按 task_id
    rows.sort(key=lambda r: (r[2] == "completed", r[2] in ("failed", "blocked"), r[0]))

    # 输出对齐表格
    print(f"{'TASK ID':<24} {'SOURCE':<8} {'STATUS':<14} {'STEPS':<6} TITLE")
    print("─" * 90)
    for tid, src, st, title, steps in rows:
        status_icon = {
            "completed": "✅ done",
            "in_progress": "🔄 running",
            "running": "🔄 running",
            "ready": "⏳ ready",
            "blocked": "🚫 blocked",
            "failed": "❌ failed",
            "todo": "📋 todo",
            "done": "✅ done",
            "archived": "📦 archived",
        }.get(st, f"  {st}")
        print(f"{tid:<24} {src:<8} {status_icon:<14} {steps:<6} {title}")

    print(f"\n共 {len(rows)} 个 task({sum(1 for r in rows if r[1] == 'local')} 本地 / {sum(1 for r in rows if r[1] == 'board')} 板子)")
    return 0


def _render_status_table(state) -> str:
    """把 TaskState 渲染成人类可读的多行表格,而不是裸 JSON dump。"""
    lines: list[str] = []
    meta = state.final_metadata
    lines.append(f"Task ID    : {state.task_id}")
    lines.append(f"Title      : {meta.get('title', '(no title)')}")
    lines.append(f"Status     : {meta.get('status', 'in_progress')}")
    lines.append(f"Started    : {meta.get('started_at', '?')}")
    lines.append(f"Last update: {meta.get('last_update', '?')}")
    if meta.get('status') == 'completed':
        lines.append(f"Completed  : {meta.get('completed_at', '?')}")
    if meta.get('failed_step'):
        lines.append(f"Failed step: {meta.get('failed_step')}")
        lines.append(f"Reason     : {meta.get('failed_reason', '?')[:200]}")
        lines.append(f"Attempts   : {meta.get('failed_attempts', '?')}")
    if meta.get('blocked_step'):
        lines.append(f"Blocked at : {meta.get('blocked_step')}")
        lines.append(f"Blocked task: {meta.get('blocked_task_id', '?')}")

    lines.append("")
    lines.append(f"Steps ({len(state.steps)}):")
    lines.append("─" * 70)
    lines.append(f"{'STEP ID':<16} {'STATUS':<14} {'ATTEMPTS':<10} {'ROOT':<18} SYNTHESIZER")
    lines.append("─" * 70)

    handoffs = meta.get("handoffs", {})
    for step_id, topology in state.steps.items():
        if step_id in handoffs:
            status_str = "✅ done"
        else:
            status_str = "🔄 running"
        attempts = state.step_attempts.get(step_id, 0)
        synth_short = topology.synthesizer_id[-12:] if topology.synthesizer_id else "?"
        root_short = topology.root_id[-12:] if topology.root_id else "?"
        lines.append(
            f"{step_id:<16} {status_str:<14} {attempts:<10} {root_short:<18} {synth_short}"
        )

    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="kanban-swarm-scheduler 步骤驱动器")
    sub = parser.add_subparsers(dest="command", required=True)

    p_run = sub.add_parser("run", help="运行或恢复 task")
    p_run.add_argument("--task", required=True, help="task JSON 路径")
    p_run.add_argument("--workspace", default=None, help="workspace 根(默认:技能目录)")
    p_run.add_argument("--dry-run", action="store_true", help="只打印计划 + profile 预检,不实际跑")
    p_run.set_defaults(func=cmd_run)

    p_status = sub.add_parser("status", help="查询 task 状态")
    p_status.add_argument("task_id")
    p_status.add_argument("--workspace", default=None)
    p_status.set_defaults(func=cmd_status)

    p_list = sub.add_parser("list", help="列出所有 task")
    p_list.add_argument("--workspace", default=None)
    p_list.set_defaults(func=cmd_list)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
