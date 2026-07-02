"""
sanity_check.py — 30 秒内验证 kanban-swarm-scheduler 在本机能跑通
=================================================================

不创建任何 kanban 任务,只检查 5 个关键前置条件:
  1. hermes CLI 在 PATH 且版本正常
  2. 所有 scripts 能正常 import(不会 NameError / ImportError)
  3. lib_swarm.py 的关键函数签名可调用
  4. 当前 profile 列表可读,且 task JSON 中引用的 profile 都已注册
  5. workspace 目录可写

退出码:
  0 = 全部 OK,可以放心跑正式 task
  1 = 有问题,会列出具体哪条挂了

用法:
  python sanity_check.py                              # 默认检查 examples/task.simple.json
  python sanity_check.py --task /path/to/your.json    # 自定义 task JSON
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

_SKILL_DIR = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = _SKILL_DIR / "scripts"
DEFAULT_TASK = _SKILL_DIR / "examples" / "task.simple.json"


def _ok(msg: str) -> None:
    print(f"  [OK]   {msg}")


def _warn(msg: str) -> None:
    print(f"  [WARN] {msg}")


def _fail(msg: str) -> None:
    print(f"  [FAIL] {msg}")


def _step(num: int, title: str, total: int = 6) -> None:
    print(f"\n[{num}/{total}] {title}")
    print("-" * 60)


def check_hermes_cli() -> bool:
    """1. hermes CLI 是否可用。"""
    _step(1, "hermes CLI")
    if shutil.which("hermes") is None:
        _fail("hermes 不在 PATH 中,请先安装并 source 到 shell")
        return False
    try:
        result = subprocess.run(
            ["hermes", "--version"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if result.returncode != 0:
            _fail(f"`hermes --version` 退出码 {result.returncode}: {result.stderr[:200]}")
            return False
        _ok(f"hermes 可用 — {result.stdout.strip() or 'version detected'}")
        return True
    except subprocess.TimeoutExpired:
        _fail("hermes --version 超时")
        return False
    except Exception as exc:
        _fail(f"hermes 调用异常: {exc}")
        return False


def check_scripts_importable() -> bool:
    """2. 所有 scripts 能正常 import(无 NameError / ImportError)。"""
    _step(2, "scripts 可正常 import")
    all_ok = True
    for script in ("lib_swarm.py", "swarm_step.py", "swarm_drive.py"):
        path = SCRIPTS_DIR / script
        if not path.exists():
            _fail(f"{script} 文件不存在")
            all_ok = False
            continue
        # 用 subprocess 跑 import 测试(避免 exec 在 __file__ 等内置名上的副作用)
        try:
            result = subprocess.run(
                [sys.executable, "-c", f"import sys; sys.path.insert(0, r'{SCRIPTS_DIR}'); import {script[:-3]}"],
                capture_output=True,
                text=True,
                timeout=15,
            )
            if result.returncode != 0:
                _fail(f"{script} import 失败:\n    {result.stderr.strip().splitlines()[0] if result.stderr.strip() else result.stdout.strip()}")
                all_ok = False
            else:
                _ok(f"{script} import 成功")
        except subprocess.TimeoutExpired:
            _fail(f"{script} import 超时")
            all_ok = False
        except Exception as exc:
            _fail(f"{script} import 异常: {type(exc).__name__}: {exc}")
            all_ok = False
    return all_ok


def check_lib_swarm_api() -> bool:
    """3. lib_swarm 关键函数签名 + 默认 prompt 片段可访问。"""
    _step(3, "lib_swarm API")
    sys.path.insert(0, str(SCRIPTS_DIR))
    try:
        import lib_swarm as lib  # type: ignore

        # 必有的公共 API
        required = [
            "now_iso",
            "SwarmError",
            "StepBlocked",
            "StepGaveUp",
            "create_swarm",
            "show_task",
            "wait_for_step",
            "_format_progress",
            "DEFAULT_DEV_PROMPT_FRAGMENT",
            "DEFAULT_VERIFIER_PROMPT_FRAGMENT",
            "DEFAULT_SYNTHESIZER_PROMPT_FRAGMENT",
            "load_step_config",
            "load_task_config",
            "task_workspace",
            "save_task_state",
            "load_task_state",
            "default_workspace_root",
        ]
        missing = [n for n in required if not hasattr(lib, n)]
        if missing:
            _fail(f"lib_swarm 缺失 API: {missing}")
            return False
        _ok(f"全部 {len(required)} 个公共 API 存在")

        # 抽样调用 _format_progress
        sample = lib._format_progress(  # noqa: SLF001
            step_id="S1",
            step_title="test",
            statuses={"t_worker1": "done", "t_worker2": "running", "__verifier__": "ready", "__synth__": "todo"},
            elapsed_sec=120,
            max_runtime=1800,
            root_id="t_root123abc",
        )
        if "[S1]" not in sample or "02:00" not in sample:
            _fail(f"_format_progress 输出异常: {sample!r}")
            return False
        _ok(f"_format_progress 输出正常: {sample}")
        return True
    except Exception as exc:
        _fail(f"lib_swarm API 测试异常: {type(exc).__name__}: {exc}")
        return False
    finally:
        sys.path.pop(0)


def check_profiles(task_path: Path) -> bool:
    """4. 当前 profile 列表可读 + task JSON 引用的 profile 都已注册。"""
    _step(4, "profile 预检")
    try:
        result = subprocess.run(
            ["hermes", "profile", "list"],
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
        _warn(f"无法跑 `hermes profile list` ({exc}),跳过 profile 预检")
        return True  # 不算致命错误

    if result.returncode != 0:
        _warn(f"`hermes profile list` 退出码 {result.returncode},跳过预检")
        return True

    # 解析 profile 名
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
    _ok(f"本机已注册 profile: {sorted(known)}")

    # 读 task JSON
    try:
        task_def = json.loads(task_path.read_text(encoding="utf-8"))
    except Exception as exc:
        _fail(f"无法解析 task JSON {task_path}: {exc}")
        return False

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
        _fail(f"task JSON 引用了 {len(missing)} 个未注册的 profile: {sorted(missing)}")
        _fail("  → 这会导致 worker 静默卡在 ready")
        _fail("  → 修法:`hermes profile create <name>` 或编辑 task JSON 改成已存在的 profile")
        return False
    _ok(f"task JSON 引用的 {len(referenced)} 个 profile 都已注册: {sorted(referenced)}")
    return True


def check_workspace_writable() -> bool:
    """5. workspace 目录可写。"""
    _step(5, "workspace 可写")
    # 默认 workspace 根
    sys.path.insert(0, str(SCRIPTS_DIR))
    try:
        import lib_swarm as lib  # type: ignore

        ws_root = lib.default_workspace_root()
        _ok(f"workspace 根: {ws_root}")
        try:
            ws_root.mkdir(parents=True, exist_ok=True)
        except Exception as exc:
            _fail(f"workspace 根创建失败: {exc}")
            return False

        # 写个临时文件验证可写
        try:
            with tempfile.NamedTemporaryFile(dir=ws_root, prefix=".sanity_", delete=False, mode="w") as f:
                f.write("ok")
                tmp_path = Path(f.name)
            tmp_path.unlink()
            _ok("workspace 可写")
            return True
        except Exception as exc:
            _fail(f"workspace 写测试失败: {exc}")
            return False
    except Exception as exc:
        _fail(f"workspace 检查异常: {type(exc).__name__}: {exc}")
        return False
    finally:
        sys.path.pop(0)


def check_commands() -> tuple[bool | None, bool | None]:
    """
    6. 跑 swarm_drive list / status(用不存在的 task_id 测),确保 CLI 不崩。
    返回 (list_ok, status_ok);都 None 表示跳过。
    """
    _step(6, "list / status 命令能跑通")
    # list(应该正常返回)
    try:
        result = subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "swarm_drive.py"), "list"],
            capture_output=True,
            text=True,
            timeout=15,
        )
        # list 即使没 task 也应该 exit 0
        if result.returncode == 0:
            _ok(f"`swarm_drive.py list` exit 0,输出 {len(result.stdout)} 字符")
            list_ok = True
        else:
            _fail(f"`swarm_drive.py list` exit {result.returncode}: {result.stderr.strip()[:200]}")
            list_ok = False
    except subprocess.TimeoutExpired:
        _fail("`swarm_drive.py list` 超时")
        list_ok = False
    except Exception as exc:
        _fail(f"`swarm_drive.py list` 异常: {type(exc).__name__}: {exc}")
        list_ok = False

    # status(用明显不存在的 task_id,应该 exit 2)
    try:
        result = subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "swarm_drive.py"), "status", "T-sanity-nonexistent"],
            capture_output=True,
            text=True,
            timeout=15,
        )
        # status 不存在的 task 应该 exit 2,这是正常
        if result.returncode in (0, 2):
            _ok(f"`swarm_drive.py status <nonexistent>` exit {result.returncode}(符合预期)")
            status_ok = True
        else:
            _fail(f"`swarm_drive.py status` 意外 exit {result.returncode}: {result.stderr.strip()[:200]}")
            status_ok = False
    except subprocess.TimeoutExpired:
        _fail("`swarm_drive.py status` 超时")
        status_ok = False
    except Exception as exc:
        _fail(f"`swarm_drive.py status` 异常: {type(exc).__name__}: {exc}")
        status_ok = False

    return list_ok, status_ok


def main() -> int:
    print("=" * 70)
    print("  kanban-swarm-scheduler sanity check")
    print(f"  skill dir: {_SKILL_DIR}")
    print("=" * 70)

    parser = argparse.ArgumentParser(description="30 秒内验证 skill 可用性")
    parser.add_argument("--task", type=Path, default=DEFAULT_TASK, help="要预检的 task JSON")
    args = parser.parse_args()

    results = {
        "hermes CLI": check_hermes_cli(),
        "scripts importable": check_scripts_importable(),
        "lib_swarm API": check_lib_swarm_api(),
        "profile 预检": check_profiles(args.task),
        "workspace 可写": check_workspace_writable(),
    }

    # 第 6 步(可选):命令本身能跑
    list_ok, status_ok = check_commands()
    if list_ok is not None:  # None 表示跳过
        results["list / status 命令"] = bool(list_ok and status_ok)

    print("\n" + "=" * 70)
    print("  结果汇总")
    print("=" * 70)
    for name, ok in results.items():
        status = "✅ OK" if ok else "❌ FAIL"
        print(f"  {status}  {name}")

    all_ok = all(results.values())
    print("\n" + ("🎉 全部通过,可以放心跑正式 task。" if all_ok else "⚠️  有问题未通过,请按上面 FAIL 项修复。"))
    print(f"  建议下一步:`python scripts/swarm_drive.py run --task {args.task} --dry-run`")
    print("=" * 70)
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())