"""
swarm_step.py — 单 step 包装器
==============================

把单个 step 的 JSON config 翻译为 `hermes kanban swarm` CLI 调用,
并提供 wait 能力。

用法:
  # 启动一个 step(swarm 创建后立即返回,返回 4 个 id)
  python3 swarm_step.py start --config step.json [--state-out state.json]

  # 等待 step 完成
  python3 swarm_step.py wait --root-id t_xxx [--max-runtime 1800] [--poll 30]

  # 提取本 step 的 synthesizer 产物,给下游 step 用
  python3 swarm_step.py extract --root-id t_xxx

退出码:
  0 = 成功(swarm 创建成功 / step 完成)
  2 = 配置错误
  3 = 步骤 blocked(等用户决策)
  4 = 步骤 gave_up(连续崩溃)
  5 = 超时
  其它 = 内部错误
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# 允许作为脚本直接运行: python3 scripts/swarm_step.py ...
sys.path.insert(0, str(Path(__file__).parent))

from lib_swarm import (  # noqa: E402
    DEFAULT_DEV_PROMPT_FRAGMENT,
    DEFAULT_SYNTHESIZER_PROMPT_FRAGMENT,
    DEFAULT_VERIFIER_PROMPT_FRAGMENT,
    RoleSpec,
    StepBlocked,
    StepConfig,
    StepGaveUp,
    SwarmError,
    SwarmTopology,
    WorkerSpec,
    WorkerSpec as _WS,  # 避免 pylint
    complete_task,
    create_swarm,
    die,
    eprint,
    get_root_blackboard,
    load_step_config,
    save_task_state,
    show_task,
    TaskState,
    wait_for_step,
)


def _build_role_body(spec: RoleSpec | WorkerSpec, fragment: str) -> str:
    """给 role body 附加默认契约片段。"""
    base = (spec.body or spec.title or "").strip()
    if not base:
        return fragment
    return f"{base}\n\n---\n\n{fragment}"


def cmd_start(args: argparse.Namespace) -> int:
    """启动一个 step(创建 swarm 并立即返回 4 个 id)。"""
    config_path = Path(args.config).resolve()
    if not config_path.exists():
        die(f"配置文件不存在: {config_path}", code=2)

    cfg = load_step_config(config_path)
    tenant = args.tenant or f"ks-{cfg.step_id.lower()}"
    created_by = args.created_by or "kanban-swarm-scheduler"

    # 给每个 worker/verifier/synthesizer 附加默认契约片段
    workers: list[WorkerSpec] = []
    for w in cfg.workers:
        body = _build_role_body(w, DEFAULT_DEV_PROMPT_FRAGMENT)
        workers.append(
            WorkerSpec(
                profile=w.profile,
                title=w.title,
                body=body,
                skills=w.skills,
                priority=w.priority,
                max_runtime_seconds=w.max_runtime_seconds,
            )
        )

    verifier_body = _build_role_body(cfg.verifier, DEFAULT_VERIFIER_PROMPT_FRAGMENT)
    verifier = RoleSpec(
        profile=cfg.verifier.profile,
        title=cfg.verifier.title,
        body=verifier_body,
        skills=cfg.verifier.skills or ["requesting-code-review"],
    )

    synth_body = _build_role_body(cfg.synthesizer, DEFAULT_SYNTHESIZER_PROMPT_FRAGMENT)
    synthesizer = RoleSpec(
        profile=cfg.synthesizer.profile,
        title=cfg.synthesizer.title,
        body=synth_body,
        skills=cfg.synthesizer.skills or ["humanizer"],
    )

    eprint(f"[swarm_step] 启动 step {cfg.step_id}: {cfg.title}")
    eprint(f"  workers: {len(workers)} | verifier: {verifier.profile} | synth: {synthesizer.profile}")

    topology = create_swarm(
        goal=f"[{cfg.step_id}] {cfg.title}\n\n{cfg.goal}",
        workers=workers,
        verifier=verifier,
        synthesizer=synthesizer,
        tenant=tenant,
        created_by=created_by,
    )

    eprint(f"  root:        {topology.root_id}")
    eprint(f"  workers:     {', '.join(topology.worker_ids)}")
    eprint(f"  verifier:    {topology.verifier_id}")
    eprint(f"  synthesizer: {topology.synthesizer_id}")

    output = {
        "step_id": cfg.step_id,
        "title": cfg.title,
        "topology": {
            "root_id": topology.root_id,
            "worker_ids": topology.worker_ids,
            "verifier_id": topology.verifier_id,
            "synthesizer_id": topology.synthesizer_id,
        },
        "config_path": str(config_path),
        "tenant": tenant,
    }
    print(json.dumps(output, ensure_ascii=False, indent=2))

    if args.state_out:
        state = TaskState(task_id=topology.root_id)
        state.steps[cfg.step_id] = topology
        save_task_state(state, Path(args.state_out).parent)
    return 0


def cmd_wait(args: argparse.Namespace) -> int:
    """等待 step 完成(轮询所有 worker/verifier/synthesizer 状态)。"""
    if not args.root_id:
        die("--root-id 必填", code=2)

    topology = SwarmTopology(
        root_id=args.root_id,
        worker_ids=args.worker_ids.split(",") if args.worker_ids else [],
        verifier_id=args.verifier_id or "",
        synthesizer_id=args.synthesizer_id or "",
    )
    if not topology.synthesizer_id:
        die("--synthesizer-id 必填(或从 --topology-json 读取)", code=2)

    step_id_str = getattr(topology, "step_id", "") or args.root_id[-8:]

    def on_progress(statuses: dict[str, str], elapsed_sec: float, compact: dict[str, str]) -> None:
        # 用 step_id + worker title 让进度更可读
        v_id = topology.verifier_id
        s_id = topology.synthesizer_id
        worker_strs = []
        for tid, st in statuses.items():
            if tid == v_id or tid == s_id:
                continue
            worker_strs.append(f"w_{tid[-4:]}={st}")
        line = (
            f"[swarm_step] {step_id_str} {elapsed_sec:05.0f}s | "
            + " ".join(worker_strs)
            + f" | v={statuses.get(v_id, '?')}"
            + f" | s={statuses.get(s_id, '?')}"
        )
        eprint(line)

    try:
        result = wait_for_step(
            topology,
            max_runtime=args.max_runtime,
            poll_interval=args.poll,
            on_progress=on_progress,
            step_title="(see root_id)",
            worker_titles=None,
        )
    except StepBlocked as exc:
        eprint(f"[swarm_step] BLOCKED on {exc.task_id}: {exc.reason}")
        print(json.dumps({
            "outcome": "blocked",
            "task_id": exc.task_id,
            "reason": exc.reason,
        }, ensure_ascii=False, indent=2))
        return 3
    except StepGaveUp as exc:
        eprint(f"[swarm_step] GAVE_UP on {exc.task_id}: {exc.last_error}")
        print(json.dumps({
            "outcome": "gave_up",
            "task_id": exc.task_id,
            "last_error": exc.last_error,
        }, ensure_ascii=False, indent=2))
        return 4
    except SwarmError as exc:
        eprint(f"[swarm_step] ERROR: {exc}")
        return 5

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def cmd_extract(args: argparse.Namespace) -> int:
    """
    提取本 step 的关键产物(synthesizer 摘要 + root blackboard),
    返回 JSON 供下游 step 引用。
    """
    info = show_task(args.root_id)
    if info.get("status") != "done":
        die(f"root {args.root_id} 未 done,当前 {info.get('status')}", code=2)

    blackboard = get_root_blackboard(args.root_id)
    synth_info = show_task(args.synthesizer_id)
    if synth_info.get("status") != "done":
        die(f"synthesizer {args.synthesizer_id} 未 done", code=2)

    print(json.dumps({
        "root_id": args.root_id,
        "synthesizer_id": args.synthesizer_id,
        "synthesizer_summary": synth_info.get("summary", ""),
        "blackboard": blackboard,
    }, ensure_ascii=False, indent=2))
    return 0


def cmd_complete(args: argparse.Namespace) -> int:
    """手动 complete 一个 task(给手动接管 / 测试用)。"""
    metadata = {}
    if args.metadata:
        metadata = json.loads(args.metadata)
    complete_task(args.task_id, summary=args.summary, metadata=metadata)
    print(f"Completed {args.task_id}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="kanban-swarm-scheduler 单 step 包装")
    sub = parser.add_subparsers(dest="command", required=True)

    # start
    p_start = sub.add_parser("start", help="创建 swarm 并返回拓扑")
    p_start.add_argument("--config", required=True, help="step config JSON 路径")
    p_start.add_argument("--tenant", default=None, help="覆盖 tenant")
    p_start.add_argument("--created-by", default=None, help="覆盖 created_by")
    p_start.add_argument("--state-out", default=None, help="可选:写出 task state 到此目录")
    p_start.set_defaults(func=cmd_start)

    # wait
    p_wait = sub.add_parser("wait", help="等待 step 完成")
    p_wait.add_argument("--root-id", required=True)
    p_wait.add_argument("--worker-ids", default="", help="逗号分隔")
    p_wait.add_argument("--verifier-id", default="")
    p_wait.add_argument("--synthesizer-id", default="")
    p_wait.add_argument("--topology-json", default=None, help="从 JSON 文件读取 4 个 id")
    p_wait.add_argument("--max-runtime", type=int, default=1800)
    p_wait.add_argument("--poll", type=int, default=30)
    p_wait.set_defaults(func=cmd_wait)

    # extract
    p_extract = sub.add_parser("extract", help="提取 step 产物")
    p_extract.add_argument("--root-id", required=True)
    p_extract.add_argument("--synthesizer-id", required=True)
    p_extract.set_defaults(func=cmd_extract)

    # complete
    p_complete = sub.add_parser("complete", help="手动 complete(测试用)")
    p_complete.add_argument("task_id")
    p_complete.add_argument("--summary", required=True)
    p_complete.add_argument("--metadata", default="{}")
    p_complete.set_defaults(func=cmd_complete)

    args = parser.parse_args()

    # 解析 topology-json(若提供)
    if args.command == "wait" and args.topology_json:
        data = json.loads(Path(args.topology_json).read_text(encoding="utf-8"))
        topo = data.get("topology", data)
        args.root_id = topo.get("root_id", args.root_id)
        args.worker_ids = ",".join(topo.get("worker_ids", []))
        args.verifier_id = topo.get("verifier_id", "")
        args.synthesizer_id = topo.get("synthesizer_id", "")

    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
