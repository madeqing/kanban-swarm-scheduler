# Kanban Swarm Scheduler — Leader 驾驶舱

> **「leader 派 5 个 LLM 子进程跑 15 step pipeline,你自己只盯表盘,每 step 落盘产物一眼可见。」**

**hermes 多 step 流水线的 leader 视角驱动器**。把多个 `hermes kanban swarm` 串成 step 链,每步自动 fan-out workers → verifier → synthesizer,步骤间自动注入上一步产物。配 1 分钟观测 SOP + 失败救援铁律,让 leader 不再翻车。

[![hermes skill](https://img.shields.io/badge/hermes-skill-blueviolet)](./SKILL.md)
[![version](https://img.shields.io/badge/version-v2.7-blue)](./CHANGELOG.md)
[![sanity](https://img.shields.io/badge/sanity-6%2F6-brightgreen)](./SKILL.md)
[![regression](https://img.shields.io/badge/regression-21%2F21-brightgreen)](./SKILL.md)
[![license](https://img.shields.io/badge/license-MIT-yellow)](./SKILL.md)

[快速开始](#快速开始) · [它解决什么问题](#它解决什么问题) · [触发方式](#触发方式) · [6 段报告样例](#6-段报告样例) · [它和同类有什么不同](#它和同类有什么不同) · [安全边界](#安全边界) · [已知坑](#已知坑) · [文件结构](#文件结构)

---

## 它解决什么问题

你用 hermes 写过 Wails/Go 项目,要让 5 个 dev profile 子进程接力写 12 个 view 吗?你让 tester 审 worker 写完的代码,但 worker 报"36 tests pass, ran 3 times in a row" — 实际只跑了 1 遍 — 你知道吗?

普通的 `hermes kanban swarm` 是**单层** fan-out:workers → verifier → synthesizer,跑完一次就结束。但真实业务天然有多 step、有数据依赖、有中途要介入救援的需求。**你需要的不是"派一次 swarm",是"派一个有仪表盘的流水线 + 一个知道什么时候停手问你的 leader"**。

本 skill 提供:

- **多 step 链式** — step N 自动拿到 step N-1 的 synthesizer 产物
- **状态持久化 + 中断恢复** — Ctrl+C 后从断点续跑,SIGKILL 后自动 sync
- **失败救援 SOP** — 退出码 3/4/5 各对应 blocked/gave_up/timeout,有 if-then 三段式修法
- **leader 1 分钟观测铁律** — 卡 `ready` 1 min 没动 = 进排查阶段,不派 LLM 覆盖
- **verifier hard gate** — 不接受 LLM 自报"X tests pass",必须真跑命令 + 贴 stdout

> **不做的事**:不替你写业务代码(那是 dev profile 的活)、不改 git 历史、不动 hermes gateway 配置、不跨 workspace 写文件。
---

## Dashboard 样例(真实运行产物)

跑 `python scripts/swarm_drive.py list` 看到的就是这个表(本机实测,2026-07-13 共 119 task · 2 本地 / 117 板子):

```
(另有 117 个 worker/verifier/synth 子任务未显示,用 `hermes kanban show <root_id>` 看)
TASK ID                  SOURCE   STATUS         STEPS  TITLE
──────────────────────────────────────────────────────────────────────────────────────────
T-demo                   local    🔄 running      1      最小可用样例:扫描指定目录的代码安全问题
T-tester-verify          local    🔄 running      1      tester 验收:验证 hermes-config-tool 真能用
t_0dd9c8b2               board    ✅ done         None   Swarm: [S1-discover] Step 1: 自动探测 hermes 安装位置
t_22674b65               board    ✅ done         None   Swarm: [S2-ui] Step 2: Tkinter 可视化界面
t_267ea262               board    📦 archived     None   Swarm: [S1-discover] Step 1: 自动探测 hermes 安装位置
t_4f1442bf               board    📦 archived     None   Swarm: [S1-audit] Step 1: 代码审查
t_6af3f347               board    ✅ done         None   Swarm: [S3-docs-and-check] Step 3: README + hermes
...
共 119 个 task(2 本地 / 117 板子)
```

**关键 emoji**(leader 必备视觉词典):
- ✅ `done` / 🔄 `running` / ⏳ `ready` — 正常,不介入
- 🚫 `blocked` / ❌ `failed` — **必介入**(§11.11.1)
- 📋 `todo` / 📦 `archived` — 正常(hermes 自动 archive)

**status 子命令看单个 task**:

```
$ python scripts/swarm_drive.py status T-demo

Task ID    : T-demo
Title      : 最小可用样例:扫描指定目录的代码安全问题
Status     : in_progress
Started    : 2026-07-13T...

Steps (1):
──────────────────────────────────────────────────────────────
STEP ID          STATUS         ATTEMPTS   ROOT               SYNTHESIZER
──────────────────────────────────────────────────────────────
S1-scan          🔄 running      1          t_<root_id>         t_<synth_id>
```

---

---

## 快速开始

```bash
cd "C:/Users/ASUS/AppData/Local/hermes/skills/devops/kanban-swarm-scheduler"

# 1. 30 秒 sanity 验证本机能跑(6 步检查)
python scripts/sanity_check.py

# 2. 9 秒全量回归,任何 v1.0 → v1.3 已修 bug 不会回归
python scripts/regression_check.py

# 3. dry-run 看 plan.json 里说啥(无副作用)
python scripts/swarm_drive.py run --task examples/<你想跑的场景>.json --dry-run

# 4. 真跑
python scripts/swarm_drive.py run --task examples/<你的 task>.json
```

**装完第一句话**:对 leader 说"我想跑一个 3 step 的真业务:第 1 步 dev 实现 markdown 拆分,第 2 步 tester 验证它能处理空文件,第 3 步 synth 汇总成 README"。leader 会自动走 §1.5 反问 → 拆步 → 闸门 → 派 dev 全流程。

---

## Leader 上手 5 件事

跑本 skill 前,leader(派 dev / tester 的智能体)**必须**把下面 5 件事刻在脑子里。漏任何一件,真业务里就会翻车:

| # | 事 | 为什么重要 | 违反后果 |
|---|---|---|---|
| 1 | **不写 `worker.body`** | body 留给 dev profile 接到 task 后自己展开 | leader 滑到 dev 视角,自己写业务代码 |
| 2 | **反问 → 拆步 → tester 审**(§1.5) | "SKILL.md 写一套 ≠ 实际跑一套"是真业务硬教训 | dev 跑了 30min 才返工,leader 失职 |
| 3 | **派完先观测,1min 没动进排查**(§15.5) | worker 卡 `ready` 38 min 不动的事真发生过 | 立刻派 LLM 覆盖 = 冲突 + 文件覆盖 |
| 4 | **每 60s 报 6 段**(§15.0) | user 看不到进度就以为卡死 | 静默 5min = leader 失职,user 会指出 |
| 5 | **verifier body 末尾必贴 HARD GATE** | LLM 自报 "36 tests pass" 实际只跑 1 遍的事发生过 | 测试通过数不可信,prod 出事 |

**反模式 vs 正例**:
- ❌ `swarm_step.py start` 直接派 worker → 38 min 不动(只创建 task record,不 spawn)
- ✅ `swarm_drive.py run --task <X>` 真 driver(自动 claim + wait + sync)
- ❌ 看到 `blocked` 立刻 `unblock` → 假阳性,根因没查清
- ✅ 先 `hermes kanban log <task_id>` 找根因,再决策

---

## 触发方式

**正常路径**(用户让你做这些事时加载):
- 「多 step 流水线」「swarm 链式」「step 串联」
- 「task.simple.json」「swarm_drive」
- 「tester 方案审查」「step-0 闸门」「想跑 swarm 真业务前先审方案」

**失败模式**(pipeline 跑出问题时更要加载,这些反模式本 skill 全有 SOP):
- 「pipeline 跑挂了」「task 卡 ready 不动」「worker 静默没产物」
- 「swarm_drive 退出码 3 / 4 / 5」
- 「leader 急躁想派 LLM 覆盖」「verifier 报 PASS 但产物没落盘」

**不要用于**:
- 单 step 任务 → 直接 `hermes kanban swarm`
- 无数据依赖的独立任务 → 直接 `decompose`

---

## 6 段报告样例

> 本节是 leader 跑 swarm 期间必须按 60 秒节奏给 user 的汇报模板(§15.0 铁律)。

```text
## 📊 [N 分钟报告] 任务:扫描 D:\HermesProject\hermes-config-tool 的安全问题

| 这一步是什么   | 2 个 dev 同时扫后端 + 前端安全问题                   |
| 谁在做         | dev profile 2 人                                     |
| 在做什么       | worker 1 扫完 (grep 命中 12 处),worker 2 还在跑     |
| 产出在哪       | D:\...\hermes-config-tool\ 还没文件 (LLM 在写)      |
| 卡没卡         | ✅ 没卡                                              |
| 下一步         | 等 worker 2 done,verifier 启动审查                  |
```

**❌ 反模式**(违反 = leader 失职):
- ❌ "t_ee5f4373 = done, attempt 1/3" ← user 看不到意义
- ❌ 静默 5 分钟不报
- ❌ 把多 step 进度攒到 5 分钟一次说
- ❌ worker 卡 ready 立刻派 LLM 覆盖

**✅ 必须**:每 60s 一报、不写技术 ID、用任务名 + 步骤名、说"bug 是什么 + 修在哪"。

---

## 它和同类有什么不同

| 维度 | `kanban-orchestrator` | `kanban-worker` | `kanban-commands-cheatsheet` | `multi-agent-scheduler` | **本 skill** |
|---|---|---|---|---|---|
| **职责** | 策略层(如何拆步)| 执行层(worker 生命周期)| CLI 速查(36 个子命令)| 持久化 SQLite 版流水线 | **驱动器**(真跑完整流水线)|
| **多 step 链式** | 思路提及 | 不涉及 | 模板里有 | ✅ | ✅ |
| **状态持久化** | 无 | 无 | 无 | SQLite | state.json + 中断续跑 |
| **救援 SOP** | 软提示 | 无 | 无 | 无 | 退出码 3/4/5 if-then 三段式 |
| **leader 汇报铁律** | 无 | 无 | 无 | 软建议 | **§15.0 每 60s 必报** |
| **verifier hard gate** | 无 | 无 | 无 | 无 | 强制贴 stdout 模板 |
| **真业务复盘** | 0 个 | 0 个 | 0 个 | 0 个 | **9 个 reference(S1-S9)** |

**本 skill 的护城河**:hermes 生态内**唯一走过 15-step 真业务复盘**的 multi-step 流水线驱动器 + **唯一带 leader 视角完整纪律**的 skill。

---

## 安全边界

本 skill **不会做**以下任何事:

- **不写业务代码** — 那是 dev profile 的活,leader 只派不写
- **不修 git 历史** — 改完代码走正常 `git add && git commit` 流程
- **不动 hermes gateway 配置** — 本 skill 是用户态 CLI,不碰 gateway daemon
- **不跨 workspace 写文件** — `state.json` 永远在 `workflow/<task_id>/` 下,产物 sync 到 `task.json::_LEADER_CONFIG.project_dir` 显式声明的目录
- **不信 cron 自动推进** — `cronjob` tool 创建的 cron **不会**进 hermes gateway,本 skill 强制 leader 立刻 `hermes cron list | grep <job_id>` 验证

**什么时候停下来问用户**:
- 改 driver 路径(改 `swarm_step.py start` → `swarm_drive.py run` 或派 LLM claim):**必问**
- 派这个 LLM 抢 ready task:**自主**
- 看到 `blocked` task:**必介入**(§11.11.1)

---

## 已知坑

5 个常见错 + 处理:

| 症状 | 根因 | 修法 |
|---|---|---|
| ❌ ERROR: profile `dev` 未注册 | task JSON 用了不存在的 profile 名 | `hermes profile list` 看本机有什么,把 task JSON 改成你有的 |
| ❌ dry-run 一直报"占位模板"警告 | task JSON 顶层字段值是 `/path/to/your/repo` 这种占位文字 | 改成实际值,再跑 dry-run 直到警告消失 |
| ❌ drive 跑 Ctrl+C 后 status 永远显示 running | 本地 state 卡 running 是预期的(SIGINT 仍保存了 state) | 再跑一次 `swarm_drive run <同一 task>`,自动 sync 板子状态 |
| ❌ worker 接到任务实际没跑 / 卡 todo 很久 | 可能是 `hermes gateway start` 没启 或 profile 没 key | `hermes doctor` 查;§15.5 1 min SOP |
| ❌ 想改 worker body 但不知道传什么 | worker body 用 `{{your_var}}`,在 task JSON 顶层加 `"your_var": "实际值"` | dry-run 会自动检测没替换的 `{{}}` |

**Windows 专属坑**:`C:\Users\<user>\AppData\Local\Microsoft\WindowsApps\python3.exe` 是 121B 坏 shim,跑 `swarm_drive.py` 必先修。详见 SKILL.md §11.2.1。

---

## 6 个 example 场景

| 文件 | 场景 | 适合你的需求是 |
|---|---|---|
| `task.simple.json` | 扫描代码安全问题(2 step:扫描→修复)| **第一次用就这个**,改 `target_dir` 就行 |
| `task.review.json` | 单 step 三视角审查同一份代码(扇出并行)| 想看 fan-out 效果,不想要 pipeline |
| `task.fix.json` | 单 step 修复(基于已有 issue 列表)| review 已经跑完,只想自动应用修复 |
| `task.valid.json` | 故意 30s 超时(测试中断恢复)| 想看 SIGINT/sync 行为 |
| `task.e2e.json` | 完整端到端 2-3 step 骨架 | 想看清楚完整流水线骨架 |
| `task.login.json` | 登录流程示例(领域参考)| 看你自己的领域怎么写 |
| **`task.hermes-tool.json`** ⭐ | **真实业务样板**:3 step 工具开发,dev 真去 D:/HermesProject/ 写代码,**leader 把产物 sync 到那里** | 当你想"用 skill 真开发一个工具"时参照这个 |

---

## 文件结构

```
kanban-swarm-scheduler/
├── SKILL.md              # 完整版(1281 行):命令参数 / 退出码 / 坑列表 / 配置文件 schema
├── README.md             # 本文件(5 分钟版):驾驶舱视角 + 6 段报告样例 + 安全边界
├── CHANGELOG.md          # 历次版本变更(v1.1 → v2.7)
├── examples/             # 6 个 task JSON 场景 + 1 个真业务样板
├── scripts/
│   ├── swarm_drive.py    # 主入口 · 全链驱动器(run / list / status)
│   ├── swarm_step.py     # 单步介入器(start / wait / extract)· 救援场景
│   ├── lib_swarm.py      # 共享库(内部 API,不要直接 import)
│   ├── sanity_check.py   # 30s 验证本机能跑(6 步)
│   └── regression_check.py  # 9s 全量回归(21 项)
├── references/           # 9 个真业务复盘(S1-S9,Wails/Go/hstudio 全栈)
├── test-prompts.json     # 3 个 dry-run 验证场景
├── results.tsv           # 历次评估分数(v1.8.5 → v2.7)
└── workflow/             # 运行时数据(state.json,别 commit)
```

---

## 验证与测试

```bash
# 1. 跑 sanity(本机能跑)
python scripts/sanity_check.py        # 期望 6/6 OK

# 2. 跑 regression(已修 bug 不会回归)
python scripts/regression_check.py    # 期望 21/21 通过,~14s

# 3. 跑 dry-run(plan 体检)
python scripts/swarm_drive.py run --task examples/task.simple.json --dry-run
# 期望:无占位符警告 + profile 全存在 + kanban tasks 预计 N 条
```

**鲁班评估基线**:v2.7 = 91.0/100(9 维评估,sanity 6/6 + regression 21/21)。详见 `results.tsv`。

---

## License

MIT — 详见 SKILL.md `license` 字段(本仓库 LICENSE 文件未单独建,SKILL.md 是 source of truth)。