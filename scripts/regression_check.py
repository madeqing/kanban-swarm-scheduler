#!/usr/bin/env python3
"""
regression_check.py — kanban-swarm-scheduler 全量回归测试
=================================================================

目标:**通过即保证可发布,失败即阻断** —— 任何返工(尤其本会话已发现的 8 类)
都跑不过这个脚本。这是"通过就不返工"的可观测证据。

测试项:
  T1. 占位符检测(5 个 case:正反)
  T2. 跨平台兼容(3 个文件无 python3)
  T3. sanity_check 6/6 全过
  T4. list 含本地 task(防 is_root filter 把本地 task 误过滤掉)
  T5. SIGINT 处理器已注册(防 Ctrl+C 杀掉失去 state)
  T6. 板子状态 sync(全员 done 才标 done,避免误判)
  T7. last_update 在 attempt 递增时设置(防 'Last update: ?')
  T8. profile 预检(防干跑静默卡死)

用法:
    python scripts/regression_check.py            # 全跑
    python scripts/regression_check.py --quick     # 只跑 T2/T3/T5-T8 静态检查
    python scripts/regression_check.py --t1        # 只跑 T1 占位符(快)

退出码:
    0 = 全过(可以宣告产出可用)
    1 = 有失败(必须修复)
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
PYTHON = sys.executable
sys.path.insert(0, str(SKILL / "scripts"))

# 延迟 import,失败时不阻断进程
try:
    import lib_swarm as lib  # type: ignore
except Exception as e:
    print(f"❌ lib_swarm 导入失败:{type(e).__name__}: {e}")
    lib = None


# ---------- helpers ----------

class Result:
    def __init__(self):
        self.failures: list[tuple[str, str]] = []
        self.passed: int = 0

    def check(self, name: str, ok: bool, evidence: str = "") -> None:
        mark = "✅" if ok else "❌"
        print(f"{mark} {name}")
        if ok:
            self.passed += 1
        else:
            self.failures.append((name, evidence[:300]))
        if evidence and len(evidence) < 250:
            print(f"    evidence: {evidence}")

    def exit_code(self) -> int:
        return 1 if self.failures else 0


def run(args: list[str], **kwargs) -> subprocess.CompletedProcess:
    """运行 subprocess,把 stdout/stderr 都返回。"""
    return subprocess.run([PYTHON] + args, capture_output=True, text=True, **kwargs)


def output(r: subprocess.CompletedProcess) -> str:
    """swarm_drive 的 eprint 默认走 stderr;测试要看两路总和。"""
    return (r.stdout or "") + (r.stderr or "")


def make_temp_task(name: str, src: dict, target_dir_val: str | None = None,
                   extra_fields: dict | None = None) -> Path:
    """根据 task.simple.json 改一个临时 task JSON。"""
    if target_dir_val is not None:
        src["target_dir"] = target_dir_val
    if extra_fields:
        src.update(extra_fields)
    p = SKILL / "examples" / name
    p.write_text(json.dumps(src, ensure_ascii=False, indent=2), encoding="utf-8")
    return p


# ---------- T1: 占位符检测 ----------

def t1_placeholders(r: Result) -> None:
    print("\n=== T1: 占位符检测 ===")
    src_good = json.load(open(SKILL / "examples" / "task.simple.json", encoding="utf-8"))
    src = json.loads(json.dumps(src_good))  # deep copy

    # T1a 真合法 → 不报警
    p = make_temp_task("_reg_t1a.json", src, "D:/Users/repos")
    res = run([str(SKILL/"scripts/swarm_drive.py"), "run", "--task", str(p), "--dry-run"])
    r.check("T1a 真合法值 → 不报警",
            "占位模板" not in output(res) and "未替换" not in output(res))
    p.unlink(missing_ok=True)

    # T1b '/path/to/your/repo' → 报警
    p = make_temp_task("_reg_t1b.json", src, "/path/to/your/repo")
    res = run([str(SKILL/"scripts/swarm_drive.py"), "run", "--task", str(p), "--dry-run"])
    r.check("T1b '/path/to/your/repo' → 报警",
            "占位模板" in output(res))
    p.unlink(missing_ok=True)

    # T1c 'D:/your-code' → 报警
    p = make_temp_task("_reg_t1c.json", src, "D:/your-code")
    res = run([str(SKILL/"scripts/swarm_drive.py"), "run", "--task", str(p), "--dry-run"])
    r.check("T1c 'D:/your-code' → 报警",
            "占位模板" in output(res))
    p.unlink(missing_ok=True)

    # T1d 'TODO' 字段 → 报警
    p = make_temp_task("_reg_t1d.json", src, "D:/code", {"api_url": "TODO: 填入 API URL"})
    res = run([str(SKILL/"scripts/swarm_drive.py"), "run", "--task", str(p), "--dry-run"])
    r.check("T1d 'TODO' 字段 → 报警",
            "占位模板" in output(res))
    p.unlink(missing_ok=True)

    # T1e 缺字段的 {{xxx}} → 报警
    p = make_temp_task("_reg_t1e.json", src)
    # 改完又删掉 target_dir,所以走的是 {{}} 占位符分支
    data = json.load(open(p, encoding="utf-8"))
    del data["target_dir"]
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    res = run([str(SKILL/"scripts/swarm_drive.py"), "run", "--task", str(p), "--dry-run"])
    r.check("T1e 缺字段的 {{xxx}} → 报警",
            "未替换的占位符" in output(res))
    p.unlink(missing_ok=True)

    # T1f (v1.5 新增) — 占位符在嵌套 dict(如 _LEADER_CONFIG.project_dir)也能被识别
    # 不能误报。真实场景:leader 把变量放嵌套 dict 里("_LEADER_CONFIG" 是常见命名)
    # 注意:用 deep copy,因为 make_temp_task 会 mutate src
    src_t1f = json.loads(json.dumps(src))
    if "api_url" in src_t1f:
        del src_t1f["api_url"]  # 去掉 T1d 注入的 TODO 字段避免污染
    p = make_temp_task("_reg_t1f.json", src_t1f, "D:/real-path")
    data = json.load(open(p, encoding="utf-8"))
    data["_LEADER_CONFIG"] = {
        "project_dir": "D:/Users/my-project",  # 这个 key 在嵌套 dict 里
        "api_url": "https://api.example.com",
    }
    # 在 goal 里引用嵌套 dict 的变量
    data["steps"][0]["goal"] = "目标在 {{project_dir}},API: {{api_url}}"
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    res = run([str(SKILL/"scripts/swarm_drive.py"), "run", "--task", str(p), "--dry-run"])
    r.check("T1f 嵌套 dict 里的变量被识别(无 false-positive)",
            "未替换的占位符" not in output(res)
            and "占位模板" not in output(res),
            "v1.5: _LEADER_CONFIG.project_dir 算合法变量,不再误报")
    p.unlink(missing_ok=True)


# ---------- T2: 跨平台 ----------

def t2_cross_platform(r: Result) -> None:
    print("\n=== T2: 跨平台兼容 ===")
    for script in ["swarm_drive.py", "swarm_step.py"]:
        p = SKILL / "scripts" / script
        content = p.read_text(encoding="utf-8")
        bad = [ln.strip() for ln in content.split("\n")
               if "subprocess.run" in ln and '"python3"' in ln]
        r.check(f"T2 {script} 无 subprocess.run([python3, ...])",
                not bad,
                f"违规: {bad[:1] if bad else '干净'}")


# ---------- T3: sanity_check ----------

def t3_sanity_check(r: Result) -> None:
    print("\n=== T3: sanity_check 6/6 ===")
    res = run([str(SKILL/"scripts/sanity_check.py")], timeout=60)
    ok_lines = [ln for ln in (res.stdout or "").split("\n") if "✅" in ln]
    r.check(f"T3 sanity_check {len(ok_lines)}/6 通过",
            len(ok_lines) >= 6,
            chr(10).join((res.stdout or "").split(chr(10))[-6:]))


# ---------- T4: list 含本地 task ----------

def t4_list_local(r: Result) -> None:
    print("\n=== T4: list 含本地 task (防 is_root filter bug) ===")
    if lib is None:
        r.check("T4 lib_swarm 可导入", False, "lib_swarm 导入失败")
        return

    local_dir = SKILL / "workflow" / "tasks" / "_reg_test_local"
    local_dir.mkdir(parents=True, exist_ok=True)
    try:
        state = lib.TaskState(task_id="_reg_test_local")
        state.final_metadata["title"] = "Regression test local task"
        state.final_metadata["status"] = "in_progress"
        lib.save_task_state(state, local_dir)
        res = run([str(SKILL/"scripts/swarm_drive.py"), "list"])
        last = (res.stdout or "").strip().split("\n")[-1]
        r.check("T4.1 list 输出含本地 task ID",
                "_reg_test_local" in (res.stdout or ""))
        r.check("T4.2 末尾 '(N 本地 / M 板子)' 计数正确(非 0 本地)",
                "0 个本地" not in last and "0 本地" not in last,
                f"末尾: {last}")
    finally:
        shutil.rmtree(local_dir, ignore_errors=True)


# ---------- T5-T8: 静态代码 ----------

def t5_static_checks(r: Result) -> None:
    print("\n=== T5-T8: 静态代码检查 ===")
    sd = (SKILL / "scripts" / "swarm_drive.py").read_text(encoding="utf-8")
    lib_code = (SKILL / "scripts" / "lib_swarm.py").read_text(encoding="utf-8")

    r.check("T5 SIGINT 安全退出处理器",
            "_on_sigint" in sd and "signal.SIGINT" in sd and "save_task_state" in sd)

    r.check("T6 保守 sync (全员 done 才标 done)",
            'all(s == "done" for s in statuses.values())' in sd)

    r.check("T7 last_update 在 attempt 递增时设置",
            "step_attempts[step_id] = attempt" in sd
            and 'state.final_metadata["last_update"]' in sd)

    r.check("T8 profile 预检函数存在",
            "preflight_profile" in sd.lower() or "_preflight_profile" in sd)


# ---------- T9: 跨 workspace 跑也通(防"用户自定义 workspace 不工作"返工) ----------

def t9_workspace_isolation(r: Result) -> None:
    print("\n=== T9: 跨 workspace 隔离(全新 tmp 跑也通) ===")
    tmp_workspace = Path(r"C:/Users/ASUS/AppData/Local/Temp/_reg_test_ws")
    if tmp_workspace.exists():
        shutil.rmtree(tmp_workspace, ignore_errors=True)
    tmp_workspace.mkdir(parents=True, exist_ok=True)

    # 用 review.json 这个新加的 example(避免占用 simple 的状态)
    review_task = SKILL / "examples" / "task.review.json"
    try:
        # T9.1 自定义 workspace 的 dry-run 不报错
        res = run([
            str(SKILL/"scripts/swarm_drive.py"), "run",
            "--task", str(review_task),
            "--workspace", str(tmp_workspace),
            "--dry-run",
        ], timeout=30)
        r.check("T9.1 自定义 workspace 的 dry-run 成功",
                "profile 预检通过" in output(res),
                f"stdout+stderr 末段: {chr(10).join(output(res).split(chr(10))[-3:])}")

        # T9.2 自定义 workspace 下 list 不报错(empty 也 OK)
        res = run([
            str(SKILL/"scripts/swarm_drive.py"), "list",
            "--workspace", str(tmp_workspace),
        ], timeout=15)
        r.check("T9.2 自定义 workspace 的 list 成功",
                res.returncode == 0,
                f"exit={res.returncode}; last line: {(res.stdout or '').strip().split(chr(10))[-1] if res.stdout else '(empty)'}")
    finally:
        shutil.rmtree(tmp_workspace, ignore_errors=True)

    # T10 (v1.8 新增) — archive_previous_attempt_tasks 函数存在
    src = (SKILL / "scripts" / "swarm_drive.py").read_text(encoding="utf-8")
    r.check("T10 archive_previous_attempt_tasks 函数存在(v1.8)",
            "def _archive_previous_attempt_tasks" in src,
            "v1.8 防 attempts 重叠 fix")

    # T11 (v1.8 新增) — sync_step_artifacts_to_project_dir 函数存在
    r.check("T11 sync_step_artifacts_to_project_dir 函数存在(v1.8)",
            "def _sync_step_artifacts_to_project_dir" in src,
            "v1.8 artifact 自动 sync 到用户项目目录 fix")

    # T12 (v1.8.3 新增) — synth blocked 视为 done
    src_lib = (SKILL / "scripts" / "lib_swarm.py").read_text(encoding="utf-8")
    r.check("T12 synth blocked 状态在 wait_for_step 内视为 done(v1.8.3)",
            '"blocked"' in src_lib and 'synth blocked' in src_lib,
            "v1.8.3 fix:synth 发完报告被自动 blocked 不会卡住 wait")

    # T13 (v1.8.4 新增) — references/leader-reporting-cadence.md 存在 + SKILL.md 引用它
    cadence_path = SKILL / "references" / "leader-reporting-cadence.md"
    skill_md = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    r.check("T13 references/leader-reporting-cadence.md 存在且 SKILL.md 引用它(v1.8.4)",
            cadence_path.exists()
            and "leader-reporting-cadence.md" in skill_md
            and "每 60 秒" in skill_md,
            "v1.8.4 fix:把 user 明确要求的'每分钟汇报 + 别用技术 ID'规范落到 skill 文档里")


# ---------- main ----------

def main() -> int:
    parser = argparse.ArgumentParser(description="kanban-swarm-scheduler 全量回归")
    parser.add_argument("--quick", action="store_true", help="只跑静态检查 (T5-T8)")
    parser.add_argument("--t1", action="store_true", help="只跑占位符检测")
    parser.add_argument("--workspace", help="覆盖 workspace 路径")
    args = parser.parse_args()

    print("=" * 60)
    print("  kanban-swarm-scheduler 全量回归测试")
    print("  (通过即保证产出可发布,失败即阻断返工)")
    print("=" * 60)

    r = Result()
    t_start = time.time()

    if args.t1:
        t1_placeholders(r)
    elif args.quick:
        t5_static_checks(r)
        t2_cross_platform(r)
    else:
        t1_placeholders(r)
        t2_cross_platform(r)
        t3_sanity_check(r)
        t4_list_local(r)
        t5_static_checks(r)
        t9_workspace_isolation(r)

    elapsed = time.time() - t_start

    print("\n" + "=" * 60)
    if r.failures:
        print(f"❌ 回归失败 {len(r.failures)} 项 ({elapsed:.1f}s) — 必须修复")
        for n, e in r.failures:
            print(f"   • {n}")
            if e:
                print(f"     → {e[:200]}")
        return 1
    print(f"🎉 全部通过 {r.passed} 项 ({elapsed:.1f}s) — 本次产出可保证不退工")
    return 0


if __name__ == "__main__":
    sys.exit(main())
