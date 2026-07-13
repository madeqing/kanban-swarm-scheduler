# Swarm Runtime Inspection — 看正在跑的 swarm step 在干什么

> **本文件触发**:2026-07-03 hermes-studio S1 启动后,leader 需要在对话窗内观察 worker 子进程实时状态,但 `hermes kanban show <task_id>` 在 worker running 时会因 SQLite lock 30s+ 超时(实测)。这是 leader 跑长任务必备的检查工具箱。

---

## §六 Windows Python 环境速查(2026-07-03 v2.7 补)

> **本节触发**:本会话 `T-v0.2.0-mcp-write` 首次跑 `swarm_drive.py run` 立即 exit 9009(subprocess not found),排查后确认 WindowsApps `python3.exe` 是坏的 App Installer stub。本节集中所有"Windows 上跑 swarm_drive"的环境速查。

### 症状(任一命中 → 进本节)

- `swarm_drive.py run` 退出码 = 9009(subprocess "command not found" Windows 表达)
- log 末尾 `step X attempt 1 错误: swarm_step start 失败 (exit=9009)` + `stdout: ` + `stderr: ` 双空
- `python3 --version` 返回 exit 49 + 无输出
- `python3` 显示 `/c/Users/<user>/AppData/Local/Microsoft/WindowsApps/python3`(坏 shim)

### 根因(一句话)

`swarm_drive.py` 至今硬编码 `"python3"` 调 `swarm_step.py` 子进程;Windows 没有原生 `python3` 命令,系统装的是 App Installer 的占位 shim,121B 符号链接 → `AppInstallerPythonRedirector.exe`,运行静默失败。

### 修法 A(mingw64/bin 加 symlink · 本会话已用 · 推荐)

```bash
ln -sf /c/Users/ASUS/AppData/Local/hermes/hermes-agent/venv/Scripts/python.exe \
       /c/Users/ASUS/distrib/mingw64/bin/python3.exe
python3 --version   # 期望 Python 3.11.x
```

**前提**:mingw64/bin 已在 PATH 里(本机默认有)。symlink = 1 行,永久生效,跨 shell 复用。

### 修法 B(wrapper script)

```bash
mkdir -p /c/Users/ASUS/bin
cat > /c/Users/ASUS/bin/python3 <<'EOF'
#!/bin/bash
exec "/c/Users/ASUS/AppData/Local/hermes/hermes-agent/venv/Scripts/python.exe" "$@"
EOF
chmod +x /c/Users/ASUS/bin/python3
export PATH="/c/Users/ASUS/bin:$PATH"
```

**适用**:不想放 symlink 到 mingw64/bin 的场景。3 行搞定。

### 修法 C(改源码 · 不推荐)

把 `swarm_drive.py` 两处 `"python3"` 换成 `sys.executable`,加 `import sys`。需要跑 `regression_check.py` 锁住。

### 何时不需要修

- Linux / macOS → 原生 `python3` 命令可用,直接跑
- GitHub Actions / Docker → 镜像里通常带 `python3` 符号链接
- WSL → 同 Linux

### 验证清单(Windows 跑 swarm_drive 前必跑)

```bash
# 1. python3 真能解析
python3 --version
# 期望:Python 3.x.x,exit 0

# 2. python3 真在 venv 里(避免无意中用系统 Python)
python3 -c "import sys; print(sys.executable)"
# 期望:C:\Users\<user>\AppData\Local\hermes\hermes-agent\venv\Scripts\python.exe

# 3. swarm_step.py 真能 import
python3 -c "import sys; sys.path.insert(0, 'scripts'); import swarm_step; print('OK')"
# 期望:OK
```

### 与本 skill 其他章关系

- §11.2 / §11.2.1 是 SKILL.md 主入口
- 本节是 reference 详细版 + 三种修法命令
- 与 §15.2(.bak 目录 skill 名冲突)+ §11.2.2(workspace 路径双倍)都是 Windows 跑 swarm_drive 的环境侧坑,常一起出现

### 真业务复盘(本会话 T-v0.2.0-mcp-write · 2026-07-03)

```
13:46 — swarm_drive.py run 启动 → exit 9009
13:46 — python3 --version 静默 exit 49
13:47 — ln -sf 修 mingw64/bin/python3.exe → venv python
13:47 — python3 --version 输出 Python 3.11.15
13:47 — swarm_drive.py run 重启 → start 成功 + wait 进入 polling
```

**总耗时**:从 exit 9009 到 wait 进入 polling ≈ 60 秒。**没有这 60 秒 patch** = 整个 v0.2.0 mcp-write pipeline 起不来。

---

## 1. Hermes dispatcher 跑在哪 — 别再 `hermes kanban daemon`

**实测事实(2026-07-03)**:`hermes kanban daemon` 命令已 **DEPRECATED**。打印明确说:

```
hermes kanban daemon: DEPRECATED — the dispatcher now runs
inside the gateway. To use kanban:

    hermes gateway start       # starts the gateway + embedded dispatcher

Ready tasks will be picked up on the next dispatcher tick
(default: every 60 seconds). Configure via config.yaml:

  kanban:
    dispatch_in_gateway: true      # default
    dispatch_interval_seconds: 60
```

**含义**:
- **不要**尝试 `hermes kanban daemon --interval 5 --verbose` — 它会立刻退出(exit 0)
- **不要** `--force` 拉起旧的 standalone daemon — 与 gateway 内部 dispatcher 会**抢同一份 kanban.db** 导致 race
- 默认 gateway 已 running(每台 Hermes 通常都有),dispatcher tick 在 `~/.hermes/logs/gateway.log` 输出:
  ```
  2026-07-03 14:52:42,099 INFO gateway.run: kanban dispatcher [default]: spawned=1 reclaimed=0 crashed=0 timed_out=0 promoted=0 auto_blocked=0
  ```
  这个 `spawned=1` 就是 dispatcher 把 ready task 派发到 worker 的证据
- **调短调度间隔**:`config.yaml::kanban.dispatch_interval_seconds` 改小(默认 60)。但 1.0s 仍可能 race,leader 不必改。

---

## 2. 看正在跑的 step — 4 个固定路径

> **根因**:`hermes kanban show <task_id>` 在 worker running 期间,因为 SQLite write lock + subprocess stdout 读取,可能 30-180 秒无响应(实测 2026-07-03 S1)。**绕开 CLI,直接看 disk artifacts**。

### 2.1 Worker 子进程日志(`stdout + stderr 实时`)

```
$CWD/kanban/logs/<WORKER_TASK_ID>.log
```

Windows 实测路径:
```
C:/Users/ASUS/AppData/Local/hermes/kanban/logs/t_<task_id>.log
```

例:`C:/Users/ASUS/AppData/Local/hermes/kanban/logs/t_ca144fd3.log`

**内容格式**(Hermes agent TUI):
```
Query: work kanban task t_ca144fd3
Initializing agent...
────────────────────────────────────────
  ┊ 📋 preparing kanban_show…
  ┊ ⚡ kanban_sh   0.0s
  ┊ 📋 preparing todo…
  ┊ 📋 plan      6 task(s)  0.0s

╭─ ⚕ Hermes ────────────────────────────────────────────────────╮
    I'll handle this kanban task. ...
╰───────────────────────────────────────────────────────────────╯
  ┊ 💻 preparing terminal…
  ┊ 💻 $         wails version + 4 commands  1.8s
  ┊ 💻 preparing terminal…
  ┊ 💻 $         where gcc + 6 commands  1.2s
```

**怎么读**:
- `⚕ Hermes` 行 = LLM thinking output(可以理解 worker 的判断)
- `💻 $ <command>` 行 = worker LLM 跑的实际命令
- `⚙️ proc` 行 = background subprocess(worker 在等其结束)
- 看 LLM 在挣扎什么 — 如果一直 `winget / curl / aliyun mirror` 反复 retry,说明卡在环境问题

**🚨 注意 worker LLM 可观察做的真实事情**:
- 它会读 ARCH.md / task JSON / 自己的 prompt body(通读后做决策)
- 跑多个 tool call 找环境(常见: `which gcc` / `where` / `curl` / 各种 PATH)
- 装依赖(winget install / npm install / go install)
- 真正产出代码(`wails init` / `wails build` / `git commit`)
- 偶尔它在挣扎:wails build fail(因 cgo gcc 缺失)→ 它会自己找 aliyun mirror 试 mingw,这是**真·LLM agent**,不是 stub

### 2.2 Workspace(worker 写的产物)

```
$CWD/kanban/workspaces/t_<TASK_ID>/
```

Windows: `C:/Users/ASUS/AppData/Local/hermes/kanban/workspaces/t_<task_id>/`

**含义**:
- **空 ≠ 没在跑** — worker 可能还没产物落盘(早期)
- **有文件** — 真产物已落 Herme 私有 workspace,**但**通常 `_sync_step_artifacts_to_project_dir`(v1.8 自动)会同步到 `_LEADER_CONFIG.project_dir`
- leader 仍要 `ls <project_dir>` 物理看用户目录有没有产物

### 2.3 Kanban DB 状态(最低开销查法)

```bash
hermes kanban list --tenant <TENANT> 2>&1 | head -20
```

实测 60s 内返回(不会锁):
```
✓ t_fb46da4a  done      hstudio-leader       [hstudio]  Swarm: [S1-wails-init] ...
● t_ca144fd3  running   dev                  [hstudio]  S1 wails init worker
◻ t_3445907e  todo      tester               [hstudio]  Verify swarm outputs
◻ t_c5ab419b  todo      default              [hstudio]  Synthesize swarm outputs
```

**emoji 一眼读懂**:
- `✓ done` — task 已完成
- `● running` — task 正在跑(worker LLM 在执行 prompt)
- `◻ todo` — task 等前置任务完成
- `▶ ready` — task 准备好待派发

### 2.4 Gateway dispatcher 日志(全局)

```
C:/Users/ASUS/AppData/Local/hermes/logs/gateway.log
```

**关键 grep**:
```bash
grep "kanban dispatcher" gateway.log | tail -20
```

每 60s / tick 一行:
```
2026-07-03 14:52:42,099 INFO gateway.run: kanban dispatcher [default]: spawned=1 reclaimed=0 crashed=0 timed_out=0 promoted=0 auto_blocked=0
```

含义:本 tick 派了 1 个 worker。如果全是 `spawned=0`,可能 dispatcher 没排到任务。

---

## 3. Worker 卡死判断 4 步法

> **场景**:leader 等了 5 分钟,worker 仍是 `running`,没有 done 消息。判断 worker 是真在跑 vs 卡死。

```bash
# Step 1: 看 worker 日志的最后 30 行(它在想什么 / 在跑什么)
tail -30 "C:/Users/ASUS/AppData/Local/hermes/kanban/logs/<worker_task_id>.log"

# Step 2: 看 workspace 有没有真产物
ls -la "C:/Users/ASUS/AppData/Local/hermes/kanban/workspaces/<worker_task_id>/"

# Step 3: 看进程清单(worker LLM 是 Python 子进程)
ps -ef | grep python  # 可能也看不到(进程名是 py.exe / python.exe)
# 或 Windows:
tasklist | grep -i "py"  # 在 msys bash 里 grep 中文版 tasklist 会出乱码,改用:
```

```bash
# Step 4: 查 worker 创建时间(多久没动 = 卡了多久)
stat "C:/Users/ASUS/AppData/Local/hermes/kanban/logs/<worker_task_id>.log"
# 修改时间 = LLM 最后输出时间。如果改时间 10 分钟前 = 可能卡死
```

**判定矩阵**:

| 日志末尾状态 | workspace 状态 | leader 动作 |
|---|---|---|
| 持续输出 thinking + tool call | 空(或部分产物) | 正常,继续等 |
| 30s+ 无新输出 | 空 + 文件长时间未动 | **可能卡死** — §11.11 救援 |
| 报 `crashed` / `timed_out` | 无 | worker 退出 → dispatcher 自动 reclaim 重试 |
| 报 `[REVIEW: PASS]` 等终态标记 | 有完整产物 | 正常完成 |

---

## 4. 单 step 真启动与 daemon 替代品

### 4.1 用 `swarm_step.py start` 启动单 step

```bash
# 1) 把 task JSON 拆出单 step config
#    (单 step 格式: {step_id, title, goal, workers, verifier, synthesizer, max_step_retries, wait_max_runtime})

# 2) start(只创建 kanban tasks,不启动 daemon)
python "$SCRIPT" start --config swarms/S1.json --tenant hstudio --created-by hstudio-leader

# 输出 JSON:
{
  "step_id": "S1-wails-init",
  "topology": {
    "root_id": "t_fb46da4a",
    "worker_ids": ["t_ca144fd3"],
    "verifier_id": "t_3445907e",
    "synthesizer_id": "t_c5ab419b"
  }
}

# 3) gateway dispatcher 自动 tick 拿到 ready,派 dev 子进程
```

**🔑 关键事实**:`start` 只创建 kanban tasks,**不启动 daemon**。dispatcher 由 gateway 内置。

### 4.2 不要这样做

```bash
# ❌ Wrong: 启独立 daemon 与 gateway 抢 kanban.db
hermes kanban daemon --interval 5 --verbose

# ❌ Wrong: 尝试 `--force` 拉起 deprecated daemon
hermes kanban daemon --force --interval 5 --verbose
```

实测 `--force` 即使可用也会与 gateway dispatcher race(同一份 kanban.db 同时两进程写)。

### 4.3 Long-Running Runner 替代品:cron job > delegate_task(2026-07-03 hermes-studio 实测)

> 本节触发:本会话跑 15 step pipeline 想用 `delegate_task` 长跑 subagent 持续监控 + 自动推进下一 step。实测 `delegate_task` 600s timeout,**只撑 10 分钟就 timeout** — 想覆盖 5+ 步 pipeline 完全不够。

**❌ 反模式:用 `delegate_task` 做长跑 monitor**
- 600s (10 min) 默认 timeout,`background` mode 也是同 timeout(2026-07-03 hermes-studio 实测)
- 用户回话结束 → 子 agent 自动终止
- 想覆盖 5+ 步 pipeline → 反复重派,产生大量会话碎片

**✅ 推荐:`cronjob` action='create' 派 persistent runner**

```bash
cronjob action=create \
  name=hstudio-15step-runner \
  schedule=5m \
  repeat=240 \
  deliver=local \
  prompt='持续监控 kanban.db 推进 15 step ... (完整 prompt)'
```

参数三件套:
| 参数 | 值 | 含义 |
|---|---|---|
| `schedule` | `5m` | 每 5 分钟触发一次 |
| `repeat` | `240`(足够大)| 重复次数。15 step × 30 min 平均 ≈ 7.5h,240 × 5min = 20h 留 buffer |
| `deliver` | `local` | 仅落地不推送给当前 chat(monitor silent watchdog)|

**关键 cron prompt 必含要素**:
1. `hermes kanban list --tenant <X>` 看当前进度
2. 找下一个待启动 step 的 S<n>-*.json,不存在则从 task JSON 抽出来
3. 启动: `swarm_step.py start --config <X> --tenant <X> --created-by leader`
4. 更新 `PROGRESS.md` + 必要时写 `ISSUES.md`(FAIL / worker 卡死 50+ min)
5. **不写代码,不改 task JSON,不 archive done task**(硬边界)

**monitor runner 退出条件**:
- 全部 step 都 done → 输出 final report
- 任何 step verifier FAIL → 写 ISSUES.md 停手
- worker 卡死 > 50 min(同一 running 状态)→ 写 ISSUES.md 停手

**🔴 CHECKPOINT · 选 runner 工具**:
- ≤ 10 min 任务 → `delegate_task` 够
- 10 min - 1 hour → `delegate_task` 配 timeout + 自循环 poll
- ≥ 1 hour pipeline → **必须**用 `cronjob` action='create'

**为什么 deliver='local'**(2026-07-03 实测):
- default delivery 模式会每 tick 推送到当前 chat 通道
- monitor runner 是 silent watchdog,不应每 5 min 报一次 → 用户被淹没
- `deliver=local` + 用户主动 `cronjob action='list' / log` 看 = 最干净"开机自启"

---

## 5. SIGINT 后怎么续

如果 leader 在对话退出前 worker 还在跑:

1. **state.json 已自动存**(swarm_drive.py 1.3 起注册 SIGINT 处理器)
2. 下次回话:`python swarm_drive.py run --task <task.json>` 续跑
3. 但**当前我们手动调 `swarm_step.py start`,没经过 swarm_drive**,所以**没有 state.json**
4. 续跑时:**`hermes kanban show <task_id>` 看 worker status**
   - running → 等
   - done → 找 verifier/synth 是否也 done
   - failed/blocked → `hermes kanban unblock` 或手动 `hermes kanban complete`

---

## 6. 跨 profile isolation 提醒

worker 子进程是 `hermes -p <profile>` 启的(`hermes` CLI 起新进程)。**worker 看到的 workspace = `~/.hermes/kanban/workspaces/<task_id>/`**(Hermes 的私有 workspace),不是 leader 当前 cwd。

worker 通过 `_LEADER_CONFIG.project_dir` 知道目标目录,但 worker **不会自动 cd 到那里**。它在自己的 workspace 里跑 cd / git commit 等。

`_sync_step_artifacts_to_project_dir`(swarm_drive 1.8 自动)在 drive run 末尾会同步 worker workspace 的 `.py / .md / .yaml` 到 `project_dir`。**但手动 `swarm_step.py start` 没经过 drive,无自动同步**。

→ leader **必须**在 verifier PASS 之后手动 `cp -r` 从 worker workspace 到 project_dir,或自己跑 `wails init` 同步。

---

## 7. 引用

- skill 自身:`kanban-swarm-scheduler` v2.7 §0.1/§0.2/§0.3/§11.2
- 实战样板:`examples/task.hermes-tool.json`(swarm_drive 自动 sync 的版本)
- 单 step 包装器:`scripts/swarm_step.py` 实际调用 `hermes kanban swarm` 拆 4 个 task