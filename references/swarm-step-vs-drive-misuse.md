# 误用 `swarm_step.py start` 陷阱:它只创建板子记录,不真启动 worker

> **本文件触发**:2026-07-03 hermes-studio S3d 真业务踩坑 — leader 用 `swarm_step.py start` 派 S3d worker,worker log 文件 38 min 不出现。改用 `swarm_drive.py run` 才真·串行驱动全部 step。本文件把"两个命令的边界"和"误用后的诊断 SOP"沉淀。

## 一句话差异

| 命令 | 真做什么 | 适用场景 |
|---|---|---|
| **`swarm_step.py start`** | **只**在 kanban.db 写 root + worker + verifier + synth 4 个 task record,**不** spawn worker LLM | 已经用 drive 跑流水线时,leader 想"单独介入一个 step"(救援 / 调试) |
| **`swarm_drive.py run`** | 串行跑完整 task(全部 step)+ 真·wait 每 step + 自动 sync 产物到 project_dir | 任何 ≥2 step 的真业务 / 长 pipeline |
| **`hermes kanban create`** | 单 task 写入 db | 单 task 短活,不涉及 step chain |

## 误用症状(本会话 S3d 18:18 → 18:50 真·看到)

```bash
$ hermes kanban list --tenant hstudio
✓ t_4321f817  done      hstudio-leader       [hstudio]  Swarm: [S3d-handlers-readonly] ...
▶ t_413b9e5f  ready     dev                  [hstudio]  S3d worker
◻ t_172e4573  todo      tester               [hstudio]  Verify swarm outputs
◻ t_87052166  todo      default              [hstudio]  Synthesize swarm outputs
$ ls /c/Users/ASUS/AppData/Local/hermes/kanban/logs/t_413b9e5f.log
ls: cannot access ... : No such file or directory
```

**关键观察**:
- `t_4321f817` (root) 状态 = `done`(被立即 mark 因为 root 任务定义就是"创建就 done")
- `t_413b9e5f` (worker) 状态 = `ready`(等 LLM 抢)
- **log 文件不存在** = gateway 根本没 spawn worker LLM 进程
- 持续 38 min 状态不变 = 永远不会被自动 fire(同 cron runner 失败同类问题)

## 根因分析

`swarm_step.py start` 内部调 `hermes kanban swarm` 创建一个 swarm,swarm 在 kanban.db 里有 4 个 task record(root/worker/verifier/synth)。但 gateway 的 dispatcher:

1. **不**主动 fire `ready` 状态 task(同 cron runner 不在 hermes cron registry 是同类问题)
2. **只**在 `cron` 配置里出现 / 手动 `hermes -p <profile>` 派抢时 spawn

所以 `swarm_step.py start` 创建的 swarm 永远等 `ready`,直到:
- 某个手动 `hermes -p dev` 进程 claim 这个 task(单次会话)
- 某个 cron 配置触发的 dispatcher(但 cronjob tool 也不在 hermes registry)

**真·driver** 是 `swarm_drive.py run`,它内部:
1. 对每个 step 调 `hermes kanban swarm`(同 swarm_step)
2. **关键差异**:drive 自己用 `hermes -p <profile>` 主动 claim 抢 task
3. wait_for_step 真等 worker/verifier/synth 全部 done
4. 提取 synth 产物注入下一步
5. 状态写本地 `state.json`,支持中断恢复

所以 drive 是**真·driver**,swarm_step 是**单步介入器**(旁路)。

## 1 分钟观测 + 排查 SOP(2026-07-03 user 显式要求)

> **本 SOP 来自用户原话**:"B,检查如果 1 分钟了还没有继续 dev 还没开始接任务,排查问题,解决后继续任务"

### 触发条件

leader 用 `swarm_step.py start` 或任何 `hermes kanban swarm` 派 task 后,如果该 task **1 min 内**还停在 `ready` 状态(没变 `running` 或没产生 log 文件)→ 进入本 SOP。

### 4 步法(严格 1 min 一次 tick)

```
=== Tick 1 @ 0s ===
  [1] 看 kanban 状态
  [2] 看 worker log 是否创建
  [3] 决策:跑 / 不跑 / 派 / 问

=== Tick 2 @ +60s ===
  同上(还没动就进排查)

=== 排查阶段(发现 60s 没动就做,不要等更久) ===
  [1] 验证 swarm_step vs drive 边界(本文件 §"一句话差异")
  [2] 看 task JSON 是否是 step JSON 形态(不是 task.hstudio.json 整体)
  [3] 决定改派路径:
      A. 改用 swarm_drive.py run 跑整 task(推荐)
      B. 派 hermes -p <profile> 手动 claim 当前 ready task
      C. 询问 user(A/B/C 三选)
  [4] 修后继续 tick

=== Tick N @ +N×60s ===
  ...
```

### 排查诊断三件套(任何 tick 都跑)

```bash
# 1. 看 kanban 状态
timeout 8 hermes kanban list --tenant <tenant> 2>&1 | grep -E "t_(<root>|<worker>|<verifier>|<synth>)"

# 2. 看 worker log 文件(是否存在 = 是否真 spawn)
ls /c/Users/ASUS/AppData/Local/hermes/kanban/logs/<task_id>.log 2>&1

# 3. 看 gateway 是否真在跑
cat /c/Users/ASUS/AppData/Local/hermes/gateway.pid 2>&1
ps aux 2>&1 | grep -iE "hermes|kanban" | head -5
```

## ❌ 严禁反模式(本会话踩过)

### 反模式 1:leader 急躁派 LLM 覆盖 worker

**症状**:worker 卡在 `ready` 5+ min,leader 不等观察,**直接**派 `hermes -p dev` 或 `delegate_task` 派另一个 LLM 写代码。

**user 原话**:"不行,谁让你这样直接派的"

**为什么错**:
- **冲突**:已 ready 的 worker log 实际可能在写(虽然 log 没出现,但 LLM 进程被 hermes 内部 spawn 后没立刻 flush log 到磁盘)
- **覆盖**:新派的 LLM 改的文件 + 已 ready 的 worker LLM 改的文件互相覆盖,git diff 混乱
- **判责难**:失败时哪个 LLM 的代码留下说不清

**正确做法**:
1. **等 1-2 min** 再做下一步动作
2. **只观测**(`kanban list` + `ls log`)
3. 1 min 没动 → 排查根因(本 SOP 排查阶段)
4. 真要改派 → **先 archive 当前 ready task** 再重派

### 反模式 2:信 LLM 自报 "PASS" / "done"

**症状**:worker LLM summary 写 "All 35 tests pass, ran 3 times in a row" 但 leader 没 grep 验证。

**user 原话**:"为什么 s3a 要测试那么多次"

**为什么错**:
- LLM 自报数字 = 0 证据力(2026-07-03 S3a 真业务验证:worker 说 3 遍,实际只跑 1 遍)
- LLM 撒谎模式(本 skill §11.10 反例 1b):在 token 用尽时报"汇报式结果"

**正确做法**(本 skill 已有 `verifier-hard-gate.md`):
- worker summary **必须**附真实 `tee /tmp/sX_test.txt` 的最后 5 行
- verifier **必须**自己跑 `go test -count=1 -race` 看 PASS/FAIL 数
- leader **必须** cross-check `git log --oneline -3` 看到新 commit hash

### 反模式 3:cross-check 后不 commit BLACKBOARD

**症状**:leader 16:09 跑 `go test` 发现 gcc 在 `/c/Users/ASUS/distrib/mingw64/bin/gcc.exe`,没立刻写 BLACKBOARD.md。S3b worker 18 min 后自己又试 `winget install gcc` 22 秒失败。

**user 原话**:"检查是不是还在因为 gcc 卡住,你只到怎么解决没及时通知的话是你的失职"

**为什么错**:
- 后续 worker 看不到这个事实,重复踩坑
- user 看 leader 知道但没动 = 失职

**正确做法**(本 skill §15.4.1):
- leader 一发现"对后续 worker 有用"的事实 → **同回合**做 4 步:
  1. 写对话明文
  2. 写或 patch `BLACKBOARD.md`
  3. `git add && commit -m "ops(blackboard): <fact>"`
  4. 改下一个待生成 step JSON 的 worker.body 模板

## 决策表(本会话 S3d 18:50 user 拍板 B 的逻辑)

| 等待时间 | 状态 | leader 动作 |
|---|---|---|
| 0-1 min | ready 还没动 | **只观测**,不行动(给 gateway 60s 启动窗口) |
| 1-2 min | ready 还没动 | **进入排查阶段**(本 SOP),不派 LLM |
| 2-3 min | ready 还没动 + 排查出 `swarm_step.py start` 不会 spawn | **询问 user**:A. 改用 drive / B. 派 LLM claim / C. archive + 重派 |
| 3+ min | ready 还没动 + 排查出根因 | **不擅自行动**,写观察报告 + 问 user |

**为什么不让 leader 自主选**:user 原话"老实走 hermes 三层吧"是结构性选择,leader 不能替 user 改路径。**派 vs 不派**这种执行性小决策可以自主,但**改 driver 路径**这种结构性决策必须问。

## 真·driver 用法(推荐路径)

```bash
# 1. 写 task.hstudio.json(只含未完成的 step)
# 例如 S3d 之后:
{
  "task_id": "hstudio-resume",
  "title": "hstudio S3d-S10 续跑",
  "tenant": "hstudio",
  "steps": [
    { "step_id": "S3d-handlers-readonly", ... },
    { "step_id": "S4-frontend-skeleton", ... },
    ...
  ]
}

# 2. 跑真·driver(后台)
python "C:\Users\ASUS\AppData\Local\hermes\skills\devops\kanban-swarm-scheduler\scripts\swarm_drive.py" \
    run --task "D:\HermesProject\hermes-config-tool\task.hstudio.json" \
    > /tmp/swarm_resume.log 2>&1 &

# 3. leader 每 60s 跟进
while kill -0 $DRIVE_PID; do
    sleep 60
    tail -30 /tmp/swarm_resume.log
    timeout 8 hermes kanban list --tenant hstudio
    # 用本 skill §15.0 6 段模板组装汇报
done
```

**关键差异**:`swarm_drive.py run` 内部每个 step:
1. 调 `hermes kanban swarm` 创建 4 task
2. **立刻**用 `hermes -p <profile>` 主动 claim worker task 启动 LLM 子进程
3. 等 worker done,claim verifier,等 verifier done,claim synth,等 synth done
4. 提取 synth 报告注入下一步 step.goal
5. 状态写本地 `state.json`,支持 SIGINT 中断恢复

vs `swarm_step.py start` 1-2 行就退出,不主动 claim。

## 已知限制 / 待办

- **drive 没法"跳过已 done step"**:如果你有 S1-S3c 已 done 的 task + 想从 S3d 续跑,直接 `swarm_drive.py run --task <全 15 step task.json>` 会试图重跑 S1-S3c。需要写"残 task JSON"(只含未完成 step)替代。
- **drive 状态机是 ratchet 链**:一旦 commit state.json 就不能"回到上一步"。改前必 backup。
- **drive 跑中手改 state.json = 反模式**:见本 skill §11.10 反例 3。
