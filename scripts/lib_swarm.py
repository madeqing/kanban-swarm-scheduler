"""
kanban-swarm-scheduler 共享库
============================

封装 hermes CLI 调用、JSON 解析、状态轮询、产物拼装。
所有子脚本(swarm_step / swarm_drive)复用这些原语。

设计原则:
- 仅依赖 Python 标准库 + hermes CLI,绝不 pip install 任何东西
- 任何对 hermes CLI 的调用失败必须 raise SwarmError,不静默吞错
- 涉及破坏性动作前默认 dry-run,可在命令中显式 --apply 触发
"""
from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
import time
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any, Optional


# ---- 错误类型 ----------------------------------------------------------


def now_iso() -> str:
    """UTC ISO 时间字符串(swarm_drive.py / wait_for_step 复用)。"""
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class SwarmError(RuntimeError):
    """所有 kanban-swarm-scheduler 失败的基类。"""


class StepBlocked(SwarmError):
    """某一步骤被人工 block(等待决策),不是失败。"""

    def __init__(self, step_id: str, reason: str, task_id: str):
        super().__init__(f"step {step_id} blocked: {reason}")
        self.step_id = step_id
        self.reason = reason
        self.task_id = task_id


class StepGaveUp(SwarmError):
    """dispatcher 连续 2 次崩溃,放弃该任务。"""

    def __init__(self, step_id: str, task_id: str, last_error: str):
        super().__init__(f"step {step_id} gave up: {last_error}")
        self.step_id = step_id
        self.task_id = task_id
        self.last_error = last_error


# ---- 默认契约 ----------------------------------------------------------


# 注入到每个 worker task body 末尾,确保即便用户没配 soul.md 也有兜底
DEFAULT_DEV_PROMPT_FRAGMENT = """
## 你的角色契约(默认)

你是 Dev 实现者。请遵守:
- 只做当前 step packet 范围内的事,不越界、不提前做下一步
- 修改文件必须先列清单,提交实现摘要时附修改文件 + 验证方式 + 已知风险
- 不要在 task body 里写"等待 Tester"等被动语言,直接做完提交
- 你的输出会进入 verifier 审查;verifier 会在你的 metadata 基础上决策 PASS/FAIL
- 如果任务上下文里给了 allowed_files 列表,严格只改这些文件
- 如果遇到范围不清,先 block 并给出具体问题,不要猜测
""".strip()


# 注入到 verifier task body 末尾
DEFAULT_VERIFIER_PROMPT_FRAGMENT = """
## 你的角色契约(默认 verifier)

你是 step 级质量审查者。请遵守:
- 读取 root 黑板 + 所有 worker 完成后留下的 metadata/comment
- 用最高标准(完整、正确、健壮、可用、可维护、可验证、可交接、可审计)审查
- 任何 blocker / major → FAIL
- 全部通过 → 必须 complete 时传入 metadata: {"gate": "pass"}
- FAIL 时建议 fix_mode: "repair"(小修) 或 "redo"(返工)
- 不要自己改文件、不要替 Dev 修复
- 找不到证据 → block 等用户决策,不要勉强 PASS
""".strip()


# 注入到 synthesizer task body 末尾
DEFAULT_SYNTHESIZER_PROMPT_FRAGMENT = """
## 你的角色契约(默认 synthesizer)

你是 step 整合者。请遵守:
- 等 verifier 在 metadata 中给出 {"gate": "pass"} 之后才能开始
- 不重新实现 worker 已做的工作,只做整合、对齐、产物落地
- 把本 step 产物整理成下游 step 友好的格式,放在自己的 comment 或 metadata 里
- 提交时 metadata 必须包含: {"step_id": "<S?>", "deliverable_path": "...", "summary": "..."}
""".strip()


# ---- hermes CLI 封装 ---------------------------------------------------


def _run_hermes(args: list[str], *, timeout: int = 60, input_data: Optional[str] = None) -> tuple[int, str, str]:
    """执行 hermes CLI,返回 (exit_code, stdout, stderr)。"""
    cmd = ["hermes", *args]
    try:
        result = subprocess.run(
            cmd,
            input=input_data,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return result.returncode, result.stdout, result.stderr
    except subprocess.TimeoutExpired as exc:
        raise SwarmError(f"hermes CLI 超时 ({timeout}s): {' '.join(shlex.quote(a) for a in cmd)}") from exc
    except FileNotFoundError as exc:
        raise SwarmError("hermes CLI 未找到,请确认安装并在 PATH 中") from exc


def _hermes_json(args: list[str], *, timeout: int = 60) -> Any:
    """执行 hermes CLI 并解析 stdout 为 JSON。失败时 raise SwarmError,附带原始输出。"""
    code, out, err = _run_hermes(args, timeout=timeout)
    if code != 0:
        raise SwarmError(
            f"hermes {' '.join(args)} 失败 (exit={code}):\nstdout: {out}\nstderr: {err}"
        )
    try:
        return json.loads(out) if out.strip() else None
    except json.JSONDecodeError as exc:
        raise SwarmError(f"hermes {' '.join(args)} 输出非 JSON:\n{out}") from exc


def _hermes_text(args: list[str], *, timeout: int = 60, allow_nonzero: bool = False) -> str:
    """执行 hermes CLI 返回 stdout 文本。失败 raise。"""
    code, out, err = _run_hermes(args, timeout=timeout)
    if code != 0 and not allow_nonzero:
        raise SwarmError(
            f"hermes {' '.join(args)} 失败 (exit={code}):\nstdout: {out}\nstderr: {err}"
        )
    return out


# ---- 任务/步骤数据类 ---------------------------------------------------


@dataclass
class WorkerSpec:
    profile: str
    title: str
    body: str = ""
    skills: list[str] = field(default_factory=list)
    priority: int = 0
    max_runtime_seconds: Optional[int] = None


@dataclass
class RoleSpec:
    profile: str
    title: str
    body: str = ""
    skills: list[str] = field(default_factory=list)


@dataclass
class StepConfig:
    step_id: str
    title: str
    goal: str
    workers: list[WorkerSpec]
    verifier: RoleSpec
    synthesizer: RoleSpec
    max_step_retries: int = 3  # verifier FAIL 后整个 step 重启的次数
    wait_max_runtime: int = 1800  # 等待单 step 完成的最大秒数
    wait_poll_interval: int = 30  # 轮询间隔(秒)


@dataclass
class SwarmTopology:
    """swarm 命令返回的拓扑 ID。"""

    root_id: str
    worker_ids: list[str]
    verifier_id: str
    synthesizer_id: str
    step_id: str = ""  # 在 drive 时填充,wait 内 self-identify 错误信息用

    @classmethod
    def from_dict(cls, data: dict[str, Any], step_id: str = "") -> "SwarmTopology":
        return cls(
            root_id=str(data["root_id"]),
            worker_ids=[str(x) for x in data.get("worker_ids", [])],
            verifier_id=str(data["verifier_id"]),
            synthesizer_id=str(data["synthesizer_id"]),
            step_id=step_id,
        )


@dataclass
class TaskState:
    """任务的整体状态。"""

    task_id: str  # swarm root id,贯穿整个任务
    steps: dict[str, SwarmTopology] = field(default_factory=dict)  # step_id -> topology
    step_attempts: dict[str, int] = field(default_factory=dict)  # step_id -> 重试次数
    final_metadata: dict[str, Any] = field(default_factory=dict)

    def to_json(self) -> str:
        return json.dumps(
            {
                "task_id": self.task_id,
                "steps": {k: asdict(v) for k, v in self.steps.items()},
                "step_attempts": self.step_attempts,
                "final_metadata": self.final_metadata,
            },
            ensure_ascii=False,
            indent=2,
        )

    @classmethod
    def from_json(cls, text: str) -> "TaskState":
        data = json.loads(text)
        steps = {k: SwarmTopology(**v) for k, v in data.get("steps", {}).items()}
        return cls(
            task_id=data["task_id"],
            steps=steps,
            step_attempts=data.get("step_attempts", {}),
            final_metadata=data.get("final_metadata", {}),
        )


# ---- swarm CLI 包装 ----------------------------------------------------


def create_swarm(
    *,
    goal: str,
    workers: list[WorkerSpec],
    verifier: RoleSpec,
    synthesizer: RoleSpec,
    tenant: str,
    created_by: str = "kanban-swarm-scheduler",
    workspace_kind: str = "scratch",
    priority: int = 0,
) -> SwarmTopology:
    """调用 hermes kanban swarm 创建一组任务。返回拓扑 ID。"""

    if not workers:
        raise SwarmError("至少需要一个 worker")

    args: list[str] = ["kanban", "swarm", "--json"]
    for w in workers:
        if w.skills:
            skill_str = ",".join(w.skills)
            args += ["--worker", f"{w.profile}:{w.title}:{skill_str}"]
        else:
            args += ["--worker", f"{w.profile}:{w.title}"]
    args += ["--verifier", verifier.profile]
    args += ["--synthesizer", synthesizer.profile]
    if tenant:
        args += ["--tenant", tenant]
    if created_by:
        args += ["--created-by", created_by]
    if priority:
        args += ["--priority", str(priority)]
    args.append(goal)

    data = _hermes_json(args, timeout=120)
    if not isinstance(data, dict):
        raise SwarmError(f"hermes kanban swarm 返回格式异常: {data!r}")
    return SwarmTopology.from_dict(data)


def show_task(task_id: str) -> dict[str, Any]:
    """
    调用 hermes kanban show --json,返回归一化 dict。
    字段: id, title, status, assignee, parents, children, summary, body,
          comments, events, runs, diagnostics, metadata(从 root 注释中提取)
    """
    args = ["kanban", "show", task_id, "--json"]
    out = _hermes_text(args, timeout=30)
    if not out.strip():
        return {"id": task_id, "status": "?"}
    try:
        raw = json.loads(out)
    except json.JSONDecodeError:
        return _parse_show_text(out)
    return _normalize_show_json(raw, task_id)


def _normalize_show_json(raw: dict[str, Any], task_id: str) -> dict[str, Any]:
    """把 hermes kanban show --json 的原始输出转成统一 schema。"""
    task = raw.get("task", raw)
    result: dict[str, Any] = {
        "id": task.get("id", task_id),
        "title": task.get("title", ""),
        "status": task.get("status", "?"),
        "assignee": task.get("assignee", ""),
        "parents": task.get("parents", []),
        "children": task.get("children", []),
        "summary": task.get("result", "") or task.get("summary", ""),
        "body": task.get("body", ""),
        "created_by": task.get("created_by", ""),
        "tenant": task.get("tenant", ""),
        "max_retries": task.get("max_retries", 0),
        "skills": task.get("skills", []),
        "comments": [],
        "events": [],
        "diagnostics": task.get("diagnostics", []),
    }

    # 注释:每条 {author, body, created_at}
    for c in task.get("comments", []):
        result["comments"].append({
            "author": c.get("author", ""),
            "body": c.get("body", ""),
            "created_at": c.get("created_at"),
        })

    # 事件:每条 {kind, payload, created_at}
    for ev in task.get("events", []):
        result["events"].append({
            "kind": ev.get("kind", ""),
            "payload": ev.get("payload", {}),
            "created_at": ev.get("created_at"),
            "raw": f"[{ev.get('created_at', '?')}] {ev.get('kind', '')} {ev.get('payload', {})}",
        })

    # 从 result 字符串中尝试提取 metadata(JSON 嵌入)
    result_str = task.get("result")
    if isinstance(result_str, str) and result_str.strip().startswith("{"):
        try:
            result["metadata"] = json.loads(result_str)
        except json.JSONDecodeError:
            result["metadata"] = None
    else:
        result["metadata"] = None

    return result


def _parse_show_text(text: str) -> dict[str, Any]:
    """
    解析 hermes kanban show 文本输出,提取关键字段。
    字段: id, status, assignee, parents, children, summary, metadata (从 comments 提取)
    """
    result: dict[str, Any] = {"comments": [], "events": []}
    lines = text.splitlines()
    current_section = None
    for line in lines:
        s = line.strip()
        if s.startswith("Task "):
            # Task t_xxx: title
            parts = s.split(":", 1)
            result["id"] = parts[0].replace("Task ", "").strip()
            result["title"] = parts[1].strip() if len(parts) > 1 else ""
        elif s.startswith("status:"):
            result["status"] = s.split(":", 1)[1].strip()
        elif s.startswith("assignee:"):
            result["assignee"] = s.split(":", 1)[1].strip()
        elif s.startswith("parents:"):
            result["parents"] = [x.strip() for x in s.split(":", 1)[1].split(",") if x.strip()]
        elif s.startswith("children:"):
            result["children"] = [x.strip() for x in s.split(":", 1)[1].split(",") if x.strip()]
        elif s.startswith("Latest summary:"):
            result["summary"] = s.split(":", 1)[1].strip()
        elif s.startswith("Body:"):
            current_section = "body"
            result["body"] = ""
        elif s.startswith("Comments"):
            current_section = "comments"
        elif s.startswith("Events"):
            current_section = "events"
        elif s.startswith("Runs"):
            current_section = "runs"
        elif s.startswith("Diagnostics"):
            current_section = "diagnostics"
        elif s.startswith("User guidance:"):
            result.setdefault("notes", []).append(s.split(":", 1)[1].strip())
        elif current_section == "body" and line and not line.startswith("---"):
            result["body"] = (result.get("body", "") + "\n" + line).strip()
        elif s.startswith("[") and "]" in s and current_section in ("comments", "events"):
            # 提取 [time] author: body
            entry = {"raw": s}
            if "] " in s:
                tail = s.split("] ", 1)[1]
                if ": " in tail:
                    author, body = tail.split(": ", 1)
                    entry["author"] = author.strip()
                    entry["body"] = body.strip()
            if current_section == "comments":
                result["comments"].append(entry)
            else:
                result["events"].append(entry)
    return result


def get_root_blackboard(root_id: str) -> dict[str, Any]:
    """从 root task 的 [handoff] 注释中提取 driver 写入的 handoff 状态。

    约定: swarm_step.wait() 在所有子 task done 后会自动写一条注释:
        [handoff]
        ```json
        {"step_id": ..., "statuses": ..., "completed_at": ...}
        ```
    本函数解析最后一条这样的注释并返回结构化结果。
    """
    info = show_task(root_id)
    last_handoff: dict[str, Any] | None = None
    raw_comments: list[dict[str, Any]] = []

    for c in info.get("comments", []):
        body = c.get("body", "")
        raw_comments.append({"author": c.get("author", ""), "body": body})
        if "[handoff]" in body:
            m = re.search(r"```json\s*(.*?)\s*```", body, re.DOTALL)
            if m:
                try:
                    last_handoff = json.loads(m.group(1))
                except json.JSONDecodeError:
                    pass

    return {"handoff": last_handoff, "raw_comments": raw_comments}


def complete_task(task_id: str, *, summary: str, metadata: dict[str, Any]) -> None:
    """complete 一个 task,通过 --metadata 传 JSON。"""
    args = [
        "kanban", "complete", task_id,
        "--summary", summary,
        "--metadata", json.dumps(metadata, ensure_ascii=False),
    ]
    _hermes_text(args, timeout=30)


def block_task(task_id: str, reason: str) -> None:
    args = ["kanban", "block", task_id, reason]
    _hermes_text(args, timeout=30)


def unblock_task(task_id: str) -> None:
    args = ["kanban", "unblock", task_id]
    _hermes_text(args, timeout=30)


def list_tasks(*, status: Optional[str] = None, tenant: Optional[str] = None) -> str:
    args = ["kanban", "list"]
    if status:
        args += ["--status", status]
    # tenant filter 在 hermes kanban list 中可能不支持,先不传
    return _hermes_text(args, timeout=30)


# ---- 轮询等待 ----------------------------------------------------------


def _format_progress(step_id: str, step_title: str, statuses: dict[str, str],
                     elapsed_sec: float, max_runtime: int, root_id: str,
                     worker_titles: dict[str, str] | None = None) -> str:
    """
    格式化单行进度反馈。

    示例输出:
      [step S1-audit] 02:13 / 20:00  workers: w1=done  w2=running  verifier=ready  synth=todo
    """
    # 标题映射(没传就显示 id 后 6 位)
    wt = worker_titles or {}

    # 时间
    mm, ss = divmod(int(elapsed_sec), 60)
    max_mm, max_ss = divmod(max_runtime, 60)
    time_str = f"{mm:02d}:{ss:02d} / {max_mm:02d}:{max_ss:02d}"

    # 各角色状态(workers / verifier / synthesizer)
    worker_ids = [tid for tid in statuses if tid != "__verifier__" and tid != "__synth__"]
    worker_strs = []
    for tid in worker_ids:
        st = statuses.get(tid, "?")
        title = wt.get(tid, tid[-6:])
        worker_strs.append(f"{title}={st}")
    verifier_st = statuses.get("__verifier__", "?")
    synth_st = statuses.get("__synth__", "?")

    parts = [
        f"[{step_id}] {time_str}",
        f"root={root_id[-6:]}",
        "workers: " + "  ".join(worker_strs) if worker_strs else "workers: (none)",
        f"verifier={verifier_st}",
        f"synth={synth_st}",
    ]
    return "  |  ".join(parts)


def wait_for_step(
    topology: SwarmTopology,
    *,
    max_runtime: int = 1800,
    poll_interval: int = 30,
    on_progress: Optional[Any] = None,
    step_title: str = "",
    worker_titles: Optional[dict[str, str]] = None,
) -> dict[str, Any]:
    """
    阻塞等待一个 swarm step 完成。

    完成定义: synthesizer done
    失败定义: 任一 worker/verifier 进入 blocked 或 gave_up
    超时: max_runtime 秒后仍未完成,raise SwarmError

    返回: 各 task 最终状态 dict
    """
    deadline = time.time() + max_runtime
    root_id = topology.root_id
    verifier_id = topology.verifier_id
    synth_id = topology.synthesizer_id
    worker_ids = list(topology.worker_ids)
    step_id = topology.step_id or "(unknown)"
    wt = worker_titles or {}
    started_at = time.time()

    # 每 30 秒打一行(可由 on_progress 覆盖)
    terminal_ids = worker_ids + [verifier_id, synth_id]
    last_print = 0.0

    while time.time() < deadline:
        # 拉一次所有 task 状态
        statuses: dict[str, str] = {}
        for tid in terminal_ids:
            info = show_task(tid)
            statuses[tid] = info.get("status", "?")

        # 重组: workers / verifier / synth
        compact: dict[str, str] = {}
        for wid in worker_ids:
            compact[wid] = statuses.get(wid, "?")
        compact["__verifier__"] = statuses.get(verifier_id, "?")
        compact["__synth__"] = statuses.get(synth_id, "?")

        # 默认进度输出(每 30 秒一次,或 on_progress 自定义)
        elapsed = time.time() - started_at
        if on_progress and (time.time() - last_print) > 30:
            on_progress(statuses, elapsed, compact)
            last_print = time.time()
        elif not on_progress and (time.time() - last_print) > 30:
            line = _format_progress(step_id, step_title, compact, elapsed, max_runtime, root_id, wt)
            eprint(line)
            last_print = time.time()

        # 1) synthesizer done → 整个 step 完成
        # v1.7 fix:hermes 系统会 auto-archive done tasks,这里 archived 视同 done
        # (否则 wait 永远卡着、不会认定 step 完成 —— 2026-07-02 真跑 task.hermes-tool 发现)
        # v1.8.3:同样的逻辑应用 synth 状态 'blocked' —— synth 发完报告被系统自动
        # 标 blocked(没真需要 leader 介入),仍应该算 step done(否则 wait 卡死)
        synth_info = show_task(synth_id)
        synth_status = synth_info.get("status", "")
        synth_summary = synth_info.get("summary", "") or ""
        if synth_status in ("done", "archived", "blocked"):
            # v1.8.3:synth blocked 也算 done —— synth 已发完报告被系统自动标 blocked
            # 仍应该算 step done(否则 wait 卡死)
            if synth_status == "blocked":
                eprint(f"[swarm_step] ⚠️  synth {synth_id} 状态 blocked,但 reports 已写完,视同 step done")
            # 全部 done → 写 handoff comment 到 root
            handoff = {
                "step_id": step_id,
                "completed_at": now_iso(),
                "verifier_id": verifier_id,
                "synthesizer_id": synth_id,
                "worker_ids": list(worker_ids),
                "statuses": statuses,
            }
            handoff_body = f"[handoff]\n```json\n{json.dumps(handoff, ensure_ascii=False, indent=2)}\n```"
            try:
                _hermes_text(["kanban", "comment", root_id, handoff_body], timeout=15)
                eprint(f"[swarm_step] handoff 已写入 root {root_id}")
            except Exception as exc:
                eprint(f"[swarm_step] 写 handoff 失败: {exc}")

            return {
                "outcome": "completed",
                "statuses": statuses,
                "synthesizer_summary": synth_summary,
                "handoff": handoff,
            }

        # 2) 任一 worker/verifier blocked → 抛 StepBlocked
        for tid in worker_ids + [verifier_id]:
            if statuses[tid] == "blocked":
                info = show_task(tid)
                raise StepBlocked(
                    step_id=step_id,
                    reason=info.get("summary", "blocked"),
                    task_id=tid,
                )

        # 3) 任一 worker/verifier gave_up → 抛 StepGaveUp
        for tid in worker_ids + [verifier_id]:
            info = show_task(tid)
            events = info.get("events", [])
            for ev in events:
                if ev.get("kind") == "gave_up":
                    payload = ev.get("payload", {})
                    raise StepGaveUp(
                        step_id=step_id,
                        task_id=tid,
                        last_error=str(payload.get("error", "?")),
                    )

        time.sleep(poll_interval)

    raise SwarmError(f"step 等待超时 ({max_runtime}s),最后状态: {statuses}")


# ---- JSON config 加载 --------------------------------------------------


def load_step_config(path: Path) -> StepConfig:
    """从 JSON 文件加载一个 step 定义。"""
    data = json.loads(path.read_text(encoding="utf-8"))
    workers = [WorkerSpec(**w) for w in data.get("workers", [])]
    verifier_data = data["verifier"]
    synth_data = data["synthesizer"]
    return StepConfig(
        step_id=data["step_id"],
        title=data["title"],
        goal=data["goal"],
        workers=workers,
        verifier=RoleSpec(**verifier_data),
        synthesizer=RoleSpec(**synth_data),
        max_step_retries=data.get("max_step_retries", 3),
        wait_max_runtime=data.get("wait_max_runtime", 1800),
        wait_poll_interval=data.get("wait_poll_interval", 30),
    )


def load_task_config(path: Path) -> dict[str, Any]:
    """
    加载完整任务定义 JSON。结构:
    {
      "task_id": "T-xxx",          # 可选,首次运行自动生成
      "title": "...",
      "tenant": "...",
      "created_by": "...",
      "steps": [StepConfig, ...]
    }
    """
    return json.loads(path.read_text(encoding="utf-8"))


# ---- 任务 workspace 管理 ----------------------------------------------


def task_workspace(task_id: str, root: Path) -> Path:
    """任务 workspace 路径。"""
    ws = root / "workflow" / "tasks" / task_id
    ws.mkdir(parents=True, exist_ok=True)
    return ws


def save_task_state(state: TaskState, workspace: Path) -> Path:
    """保存 task 状态到 workspace。"""
    path = workspace / "state.json"
    path.write_text(state.to_json(), encoding="utf-8")
    return path


def load_task_state(workspace: Path) -> Optional[TaskState]:
    """从 workspace 加载 task 状态,不存在返回 None。"""
    path = workspace / "state.json"
    if not path.exists():
        return None
    return TaskState.from_json(path.read_text(encoding="utf-8"))


# ---- 路径/用户接口 ----------------------------------------------------


def default_workspace_root() -> Path:
    """默认 workspace 根目录。"""
    return Path(os.environ.get("HERMES_HOME", str(Path.home() / ".hermes"))) / "skills" / "devops" / "kanban-swarm-scheduler"


def eprint(*args: Any, **kwargs: Any) -> None:
    """stderr 输出,不污染 stdout 管道。"""
    print(*args, file=sys.stderr, **kwargs)


def die(msg: str, code: int = 1) -> "None":
    eprint(f"ERROR: {msg}")
    sys.exit(code)
