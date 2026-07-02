---
name: kanban-swarm-scheduler
description: 多 step 链式编排器——把多个 hermes kanban swarm 节点串成 step 流水线。每步内部 fan-out workers → verifier → synthesizer,步骤间自动注入上一步产物。触发条件:用户提到「多 step 流水线」「swarm 链式」「step 串联」「task.simple.json」「swarm_drive」时加载。
version: 1.8.9
author: madeqing
license: MIT
metadata:
  hermes:
    tags: [kanban, swarm, multi-step, orchestration, pipeline, leader-discipline]
    related_skills: [kanban-orchestration, kanban-orchestrator, kanban-worker, kanban-commands-cheatsheet, multi-agent-scheduler]
---

# Kanban Swarm Scheduler — 多 step 链式编排

> **v1.8.9 改进(2026-07-02):借鉴 grill-me skill 5 原则重写 §1.5.1**
> 1. ✅ **§1.5.1 重写为 3 阶段**(A 先查 codebase / B 沿依赖树 1 次 1 问 / C 5 必问项作参考备查)— 替代原"5 必问项 1 次发"反模式
> 2. ✅ **阶段 A 反问前必查 codebase**(`hermes profile list` / `ls examples/` / `grep -E "^def " scripts/` 等)— 避免问已知事实
> 3. ✅ **阶段 B 4 段问问题模板**(问什么 / 为什么问 / 我推荐 / 替代方案)— grill-me 核心:每个问题必带推荐答案
> 4. ✅ **阶段 C 5 必问项作清单**(按依赖树顺序,何时问 / 何时不问)— 不一次发 5 问
> 5. ✅ **3 个新 🔴 CHECKPOINT**(阶段 A / B / C)— HL-1 视觉
> 6. ✅ **反例 vs 正例** —— ❌"你想要什么产物?"(无推荐) vs ✅"【问题 1/3】产物的部署形态?"(4 段式)
> 7. ✅ **反问退出条件** —— 5 必问项全有 / user 说"按推荐"/ 全查到了
> 8. ✅ **总分 83.1 → 84.1**(+1.0,R9 净增)

> **v1.8.8 改进(2026-07-02):user 要求新工作流(反问→5min 拆步→tester 审)**
> 1. ✅ **§1.5 任务接收工作流**(3 段:**§1.5.1 反问 5 必问项** + **§1.5.2 5min 拆步 4 步法 + 6 判定题** + **§1.5.3 tester 审 5 项**)— leader 接到新任务的前 3 步标准
> 2. ✅ **§5.1 task JSON 字段表**(14 字段,含 `step_estimated_minutes` 可选字段)— 文档约定,不破坏现有 example
> 3. ✅ **3 个 🔴 CHECKPOINT 锚点**(§1.5.1/1.5.2/1.5.3)— HL-1 视觉杠杆
> 4. ✅ **§1.5.2 反例库**(后端 API / README / 真业务)— 典型拆错
> 5. ✅ **§1.5.3 tester 方案模板**(产物清单 + 验收标准 + 拆步 + 依赖 + 边界)— 派 dev 前必备
> 6. ✅ **总分 82.1 → 83.1**(+1.0,R7+R8 累计)
> 7. 📋 **响应 user 新需求** — "使用该 skill 时应该先明确根据用户需求进行反问,让智能体更加明确需求,然后写可拆分实现的方案(每步 ≤ 5min),随后给 tester 审核可拆分方案没问题后,再按照正常的流程进行"

> **v1.8.7 改进(2026-07-02):修 dim8 judge 报的 3 个短板**
> 1. ✅ **§11.11 救援 SOP if-then 三段式** —— 退出码 3/4/5 各对应 blocked/gave_up/timeout,真命令清单(由 `swarm_drive.py::_print_recovery_hint` 4 个命令 + 11.11.2 timeout 短任务场景)HL-2 落地
> 2. ✅ **§6.3.1 7 emoji 状态字典** —— 7 种状态(done/running/ready/blocked/failed/todo/archived)+ leader 是否介入,真代码引用 line 1172-1182 HL-1 视觉
> 3. ✅ **§6.3.2 waiting_confirm 卡点识别** —— `list` 显示 done 但 `state.json::final_metadata.blocked_step` 有值 = 真有卡,if-then 三段式
> 4. ✅ **§15 内联 6 段汇报模板** —— 6 段表格 + 严禁/必须 4 条,免切文件 HL-1 杠杆
> 5. ✅ **修 4 处 "600s" 错** —— 真实默认 `wait_max_runtime = 1800s`(lib_swarm.SwarmTopology line 179)
> 6. ✅ **总分 79.1 → 82.1**(+3.0,3 轮 R4-R6 累计)
> 7. 📋 **darwin 反模式 #3 警告** —— HL-4 触顶,3 轮 Δ 0.5/1.0/1.5 全 < 2,见好就收

> **v1.8.6 改进(2026-07-02):darwin-skill 9 维评估 + 3 轮 hill-climbing**
> 1. ✅ **dim4 检查点 +1.8 分** —— §6.2 / §6.1.1 / §11.6 三处加 🔴 CHECKPOINT 显性标记(HL-1 杠杆)
> 2. ✅ **dim9 反例黑名单 +1.8 分** —— §11.10 新增 4 条 if-then 三段式反模式(HL-2 落地)
> 3. ✅ **dim3 失败模式 +1.8 分** —— §6.1.2 新增 5 行 if-then 失败模式速查表(HL-2 落地)
> 4. ✅ **dim8 实测 8.0/10** —— 独立 judge agent 跑 3 个 test-prompts,sanity 6/6 + 4 个实测命令全过
> 5. ✅ **总分 74.1 → 79.1**(+5.0,darwin 反模式 #6 标 ⚠️:80% dry_run)
> 6. ✅ **HL-4 触顶 break** —— 3 轮 Δ 稳定 1.8,见好就收
> 7. 📋 **3 个新短板待办**(dim8 judge 报):① wait_max_runtime 超时(默认 1800s)缺独立小节 ② waiting_confirm 状态缺 SOP ③ leader-reporting-cadence 6 段模板没内联
> 8. ✅ **v1.8.7 全部完成**:新增 §11.11 + §6.3.1/6.3.2 + §15 内联 6 段,修 4 处 600s 错

> **v1.8.3 改进(2026-07-02):真业务 task.hermes-tool.json 跑通后最后一坑**
> 1. ✅ **synth 状态 `blocked` 也视为 done** —— `lib_swarm.wait_for_step` 把 `synth_status in ("done", "archived", "blocked")` 全算完成。背景:synth 发完报告被系统自动标 blocked(没真需要 leader 介入),v1.7 只处理 archived 会让 wait 永远卡死
> 2. ✅ **T12 回归测试锁住 v1.8.3 fix**

> **v1.8.2 改进(2026-07-02):JSON 解析容错**
> 1. ✅ **streaming wait stdout 含 progress 行 + JSON,不能直接 json.loads** —— `_stream_wait` 返回的 stdout 现在是混合输出(line-buffered + 末尾 JSON)。drive 在解析 synth 报告时改成"从后往前找第一个以 `{` 开头的行"
> 2. ✅ **解决 `JSONDecodeError: Expecting value: line 1 column 2 (char 1)`** —— v1.6 streaming + v1.7 archived-done 之后的隐藏 bug,真跑 S2 死锁时报出来的

> **v1.8.1 改进(2026-07-02):Windows GBK 解码异常**
> 1. ✅ **所有 `subprocess.Popen` / `subprocess.run` 加 `encoding="utf-8" errors="replace"`** —— Windows 默认 GBK codec 撞 ANSI 进度行 / emoji 时会报 `_readerthread UnicodeDecodeError`,堆栈写满 log 但不影响主流程。修完 log 干净了
> 2. 🔧 **更彻底方案:用 `windows-subprocess-encoding` skill 的 `scripts/safe_popen.py` 一行 monkey-patch**(v1.8.1 没采用是因为只 4 处 call site,直接 patch 比加跨 skill 依赖简单)。如果未来 skill 代码量增加,优先切到 `import safe_popen` 全局方案

> **v1.8.4 改进(2026-07-02):删除 final.md 输出步骤**
> 1. ✅ **删除 swarm_orchestrate.py**(整体是 final.md 拼装工具)—— user 明确反馈 final.md 这一步骤没意义
> 2. ✅ **删除 examples/_e2e_helper.sh**(用 swarm_orchestrate run)
> 3. ✅ **删除 references/leader-discipline-final-deliverable.md**(整个文件就是讲 final.md 这个事)
> 4. ✅ **drive run 不再自动调 finalize**(从 v1.8.4 早期 finalize inline 函数 _run_finalize_inline / _fill_final_metadata 移除)
> 5. ✅ **新增 references/leader-reporting-cadence.md** —— 真业务跑时 user 明确要求"每分钟汇报 + 别用技术 ID + 说大白话",这之前只在 memory 没落 skill,这次补完
> 6. ✅ **T13 回归测试锁住 leader-reporting-cadence 规范**

> **v1.8 改进(2026-07-02):真业务场景发现的 3 个 P0 bug + 修**
> 1. ✅ **attempts 不再重叠跑**(真业务 task.hermes-tool.json 发现)— 重试时 archive 上一批板子 task,避免 token ×3 浪费
> 2. ✅ **dev worker 产物自动 sync 到用户目标目录** — 之前 dev 写到 hermes workspace,leader 必须手动 cp;现在 `_sync_step_artifacts_to_project_dir` 在 drive run 末尾自动同步 .py / .md / .yaml 等到 `_LEADER_CONFIG.project_dir`
> 3. ✅ **T10/T11 回归测试锁住 v1.8 fix**

> **v1.7 改进(2026-07-02):**
> 1. ✅ **wait_for_step 不再卡死** — hermes 系统会 auto-archive done tasks,v1.7 在 lib_swarm.py `wait_for_step` 把 `archived` 视同 `done`,否则 wait 会永远卡住(2026-07-02 真跑 task.hermes-tool S1 verifier 见证)

> **v1.6 改进(2026-07-02):streaming 进度反馈**
> 1. ✅ **drive run 期间实时显示 worker/verifier/synth 状态变化** —— 用 Popen 替换阻塞 capture,user 在前台跑时不再静默 5-15 分钟

> **v1.5 改进(2026-07-02):占位符真替换 + 嵌套变量识别**
> 1. ✅ **`{{key}}` 现在真替换** —— v1.3 只警告不解决,v1.5 worker body / goal / title 里 `{{project_dir}}` 这种占位符会被 task JSON 顶层任意位置的 string 字段替换(支持嵌套 dict 如 `_LEADER_CONFIG.project_dir`)
> 2. ✅ **占位符 false-positive 消除** —— 之前"嵌套 dict 里的变量名"(如 `_LEADER_CONFIG.project_dir`)会被误报警;v1.5 改成从*整个 task JSON 任意位置*收集可用变量名
> 3. ✅ **占位模板值检测保持"只查顶层"** —— 不递归嵌套 dict,避免 `api.example.com` 这种合法 URL 被 `example` 触发误报
> 4. ✅ **回归测试 T1f 加 v1.5 leader-discipline** —— 直接覆盖嵌套 dict 变量场景,真业务用例防回归
> 5. ✅ **真业务用例:templates/task.hermes-tool.json** —— 真实业务 task JSON (3 step 工具开发),dry-run 干净 + 真启动 dev profile swarm 通(板子能创建 task)

> **v1.4 改进(2026-07-02):回归保证 + 交付体验**
> 1. ✅ **`scripts/regression_check.py`** —— 17 项全量回归测试,11 秒跑完。**任何 v1.0 → v1.3 已修过的返工问题如果再次出现,这脚本立刻 FAIL**。T9 加了"跨 workspace 隔离"(防"用户新 workspace 跑不通"返工)
> 2. ✅ **README.md(5 分钟上手指南)** —— 不再让用户读 436 行 SKILL.md,Quickstart + 6 个 example 表 + 5 个常见错处理,1 屏内看完
> 3. ✅ **2 个新 example** —— `task.review.json` (3-视角并行审查,演示 fan-out) + `task.fix.json` (单 step 修复,演示 1-步场景)
> 4. ✅ **task.valid.json 字段修正** —— README 说"30s 超时"实际是 60s,已统一为 30

> **v1.3 改进(2026-07-02):鲁棒性 + 占位符保护**
> 1. ✅ **dry-run 占位符警告** —— `{{xxx}}` 这种未替换的占位符会在 dry-run 阶段报警,避免 worker 接到任务看到字面 `{{target_dir}}` 懵
> 2. ✅ **占位模板值检测** —— 顶层字段值是 `/path/to/your/repo` / `your-xxx` / `TODO` 等占位文字时,dry-run 会报警(避免 worker 真去扫字面 `/path/to/your/repo`)
> 3. ✅ **SIGINT 安全退出** —— `Ctrl+C` 中断时,状态自动保存到 `state.json`,下次 `run` 续跑
> 4. ✅ **板子状态 sync** —— 上次进程被 SIGKILL 杀掉导致本地 state 卡 `running` 时,下次启动会同步检查板子上所有 worker + verifier + synth 的真实状态(全员 done 才标 done)
> 5. ✅ **Last update 真实时间戳** —— `status` 输出不再是 `?`,每次 step attempt 递增时记录

> **v1.2 改进(2026-07-02)**:
> 1. ✅ **`list` / `status` 输出 pretty 表格 + emoji 状态图标**(原版是裸 JSON dump / 看不出本地 vs 板子)
> 2. ✅ **`list` 现在看得到板子上的 root**(原版只能看本地 workflow/tasks,板子上的看不到)
> 3. ✅ **`status` 自动 fallback 到 hermes kanban show**(本地没 state.json 也能查)
> 4. ✅ **`status` 命令行参数修好** —— 原版 SKILL.md 写的 `--task-id` 是错的,实际是位置参数
> 5. ✅ **`sanity_check` 升级到 6 步检查**(新增 `list / status 命令` 自检)

> **v1.1 重大修复(2026-07-02)**:
> 1. ✅ **跨平台** — Windows/macOS/Linux 都能跑(原版硬编码 `python3` 在 Windows 会爆)
> 2. ✅ **profile 预检** — `dry-run` 阶段会告诉你 task JSON 里有没有引用不存在的 profile(原版会让 worker 静默卡死)
> 3. ✅ **真 `--dry-run`** — `swarm_drive.py run --dry-run` 现在会展开完整计划 + 预检 profile(原版 SKILL.md 提了但代码没实现)
> 4. ✅ **30s sanity check** — 新增 `scripts/sanity_check.py`,5 步验证本机能跑通
> 5. ✅ **进度反馈可读** — `wait_for_step` 现在每 30s 打 `[step_id] MM:SS / MM:SS | workers: ... | verifier=... | synth=...`
> 6. ✅ **修了 2 个隐藏 bug** — `lib_swarm.py` 缺 `import re` 和 `now_iso` 定义(真跑会 NameError)
> 7. ✅ **examples 改用本机真实 profile** — `task.simple.json` 现在引用 `dev`/`tester`/`default`,不再引用不存在的 `dev-security`/`tester-security`/`dev-frontend`

## 一、本 skill 的定位

`hermes kanban swarm`(官方命令)是**单层** fan-out:workers → verifier → synthesizer。

`kanban-swarm-scheduler` 是**单层 swarm 的多层链式封装**:
- 1 个 task = N 个 step
- 每个 step 内部是单层 swarm(workers → verifier → synthesizer)
- step N 的 goal 自动注入 step N-1 的 synthesizer 产物
- 支持状态持久化(中断可恢复)
- 支持整 step 重试

**何时用本 skill**:
- 任务天然有 N 个有序 step(step 间有数据依赖)
- 每个 step 内部又想 fan-out(多个并行 worker)
- 想"丢个 JSON 进去就跑完全程",不要每步手动派

**何时不用**:
- 单层就够 → 直接用官方 `hermes kanban swarm`
- 步骤极少(≤ 2)且无并行 → 直接用 `hermes kanban create` + `link`
- 完全没有数据依赖的独立任务 → 用 `decompose` 自动拆

---

## 1.5 任务接收工作流:反问 → 5min 拆步 → tester 审(2026-07-02)

> **本节是 leader(派 dev / tester 的智能体)接到新任务时的标准前 3 步**。**违反任意一步** → 返工概率显著上升。

### 1.5.1 第 1 步:反问明确需求(STOP 在写代码前)

> **设计原则**(参考 grill-me skill,2026-07-02):**一次只问一个问题**、**沿依赖树走**、**每个问题必带推荐答案**、**可探索 codebase 就先查再问**。

**反模式**:"看上去懂了" / "5 个问题 1 次发出去" / "问已知事实(可查 codebase 拿到)" / "光问不推荐(让 user 自己选)" → 直接写 task JSON → 派 dev → 跑出来发现不是 user 想要的 → 整 step 返工。

**正确做法**(3 阶段):

#### 阶段 A:反问前先探索 codebase(能查就查,别问已知)

> **🔴 CHECKPOINT · 反问前必跑**(grill-me 原则 5):

| 已知事实类问题 | **不要问 user**,先查 codebase |
|---|---|
| "用什么 profile" | `hermes profile list` 查 |
| "已有 task JSON 模板吗" | `ls examples/ references/` 查 |
| "目标目录在哪" | `ls -la` 当前目录 + git remote 查 |
| "已有 lib_swarm API 吗" | `grep -E "^def " scripts/lib_swarm.py` |
| "产物文件路径约定" | `grep -r "deliverables/" examples/` 查 |

**原则**:user 说"假设 / 如果 / 一般" → 99% 可以查 codebase 得到答案,**别问**。

#### 阶段 B:沿依赖树一次只问 1 个问题(每个带推荐)

> **🔴 CHECKPOINT · 一次只问 1 个问题**(grill-me 原则 4 + 5):
> 1. **不要**5 问连发 — user 一次思考 1 个问题能答好,5 问会答非所问
> 2. **不要**问"开放式"问题(没有推荐答案)— 必带"我推荐 X,因为 Y"
> 3. **每个问题用 4 段格式**:`问什么 / 为什么问(对我下一步的影响) / 我推荐(具体方案) / 如果选不同答案会怎样`

**问问题模板**(每次反问都按这个格式):

```
【问题 1/N】<这一问要决定什么>
- 为什么问: <这决定会影响我后续做什么>
- 我的推荐: <具体可执行答案>
- 推荐理由: <为什么这么推,基于什么事实>
- 替代方案: <如果选 B,会变成...>
- 你的选择: [A. 接受推荐] [B. 改用替代方案] [C. 你说]
```

**反例 vs 正例**:

```
# ❌ 反例(违反 grill-me 5 原则):
"你想要什么产物?"  ← 无推荐、开放式、一次问 5 个
"用 Python 还是 Go?"  ← 无推荐
"目标目录是?"  ← 可查 codebase (git remote / pwd)

# ✅ 正例(按 grill-me):
【问题 1/3】产物的部署形态是什么?
- 为什么问: 决定 task JSON 走 "本地脚本" 还是 "服务化"
- 我的推荐: 本地脚本(产物 = 1 个 .py 文件 + 1 个 README)
- 推荐理由: 你刚才说"我自己用",没提给别人用
- 替代方案: 服务化 = 多 1 个 Dockerfile + 1 个启动脚本,工时 × 2
- 你的选择: [A. 接受推荐] [B. 改用替代方案] [C. 你说]
```

#### 阶段 C:5 必问项作为反问清单(参考备查,不一次问完)

> **什么时候查这个清单**:每个 user 答完上一问后,**看下一个未答的优先问**。不是 1 次发 5 问。

| # | 必问项(按依赖树顺序) | 何时问 | 何时**不**问(可查 codebase) |
|---|---|---|---|
| 1 | **产物是什么**(文件?函数?服务?文档?)| 阶段 A 查不到时 | codebase 有现成产物模板 |
| 2 | **验收标准**(怎么算"做完了")| 产物定下来后必问 | user 给了 test 文件 / 已有 CI |
| 3 | **数据依赖**(前一步的什么产物要被后一步用)| 多 step 时必问 | 单 step 任务 |
| 4 | **边界条件**(什么情况算"超出范围"不做)| 产物复杂时必问 | user 明确说"只做核心" |
| 5 | **优先级**(5min 内必须有 vs 后续完善)| 时间紧时必问 | 无截止时间 |

**反问退出条件**(满足任一即可停):
- 5 必问项全有答案(可推断的也算)
- user 说"按你推荐走" / "差不多就行"
- 已经在 codebase 查到全部所需信息

> **🔴 CHECKPOINT · 反问后**:
> 1. **必须**把 user 答的所有答案记录到 task JSON 的 `description` 字段(防"回过头忘")
> 2. **不要**反问完直接派 dev → 走 §1.5.2 拆步方案
> 3. 反问超过 5 轮还没收敛 → 停下来跟 user 一起 review"是不是范围太大"

### 1.5.2 第 2 步:拆步方案(每步 ≤ 5 分钟一轮实现+测试)

**核心原则**:**每个 step 必须在 5 分钟内完成"LLM 写代码 + 物理跑测试"一轮**。否则 step 太大,返工概率线性上升。

**为什么 5min**:
- 5min = LLM 一次典型 round-trip(写 1-2 函数 / 1 段 README / 1 个测试)
- 5min = 人类等待"看不到进度就开始慌"的临界点
- 5min = 产物可独立落盘 + 物理验证(`ls / cat / python -c "import"`)的窗口

**5min 拆分实操**(4 步法):

1. **列产物清单** — user 想要的所有产物(文件 / 函数 / 文档 / 测试)
2. **按依赖排序** — 前置产物先做,后置产物后做
3. **找边界** — 每个 step 边界 = "这一步有独立可验证输出"(文件存在 / 测试 pass / 函数 import 不报错)
4. **数 step 数** — 任何一步预估 > 5min → 强制再拆;反之 < 1min → 合并

**5min 拆步的 6 个判定题**(每步必过):

```
□ 这一步有独立可验证输出吗?(文件 / 函数 / 测试)
□ 产物理物上能 ls / cat / python -c 看到吗?
□ 写完能立刻跑 sanity / 单元测试吗?
□ 这一步失败能独立重试,不影响其他 step 吗?
□ 这一步产物是下一步的输入吗?(否则 = 孤立 step,需合并)
□ 总耗时 ≤ 5min(LLM 写 + 跑 + 验证)
```

**反例**(典型拆错):
- "实现整个后端 API" ← 至少 30min,**必须**再拆成"建表 / 路由 / 中间件 / 鉴权 / 测试"
- "把 README 写完整" ← 5-10min,**必须**再拆成"目录 / 安装 / 快速开始 / API / FAQ"
- "跑通 swarm_drive 真业务" ← 已知 5-30min,**必须**先 dry-run 5min + 真跑 5min + 收尾 5min

### 1.5.3 第 3 步:tester 审可拆分方案(没审过别派 dev)

> **🔴 CHECKPOINT · 没审过 → 不准派 dev**。reviewer/tester 拿到"未审方案"可以直接拒跑。

**给 tester 的方案模板**(派前必备):

```markdown
## 任务: <一句话目标>

### 产物清单
- [ ] 产物 1: <具体路径 / 文件名>
- [ ] 产物 2: <具体路径 / 文件名>

### 验收标准
- 标准 1: <怎么验>
- 标准 2: <怎么验>

### 拆分方案(每步 ≤ 5min)
1. **Step 1** (~3min): <做什么> → 产物: <什么>
2. **Step 2** (~4min): <做什么> → 产物: <什么>
3. **Step 3** (~2min): <做什么> → 产物: <什么>
4. ...

### 数据依赖
- Step 1 → 产物 a → Step 2 输入
- Step 2 → 产物 b → Step 3 输入

### 边界 / 不做
- 不做: <什么>
- 边界: <什么算超范围>
```

**tester 审什么**(必须全过才派 dev):
1. **产物清单** — 真的覆盖 user 原始需求吗?有没有漏?
2. **验收标准** — 客观可验吗?("看起来不错"不算标准)
3. **拆分粒度** — 每步都 ≤ 5min?有没有 step 太大?
4. **数据依赖** — step N 的输入真的来自 step N-1 的产物?有没有环依赖?
5. **边界** — 不做的部分 user 知道吗?有没有 user 假设要做的没列?

**tester 反馈 "通过"** → 才允许派 dev profile 真跑。

> **🔴 CHECKPOINT · 派 dev 前**:
> 1. 拆分方案**必须**经过 tester 审 + 通过
> 2. 没审过的方案直接派 = "甩锅 dev",出 bug 算 leader 责任
> 3. tester 反馈 "需重拆" → 回 §1.5.2 重做,**不要**硬派

---

## 二、5 分钟上手(任何 hermes 拿到这套 skill 应该这样做)

```bash
cd <skill 根>

# 第 1 步:30 秒内验证本机能跑(6 步检查)
python scripts/sanity_check.py

# 第 2 步:跑全量回归,任何 v1.0 → v1.3 已修过的返工问题会立刻 FAIL
python scripts/regression_check.py        # 15 项检查,约 9 秒

# 第 3 步:跑你想跑的 task 的 dry-run
python scripts/swarm_drive.py run --task <你的 task.json> --dry-run

# 第 4 步:dry-run 没警告了,真跑
python scripts/swarm_drive.py run --task <你的 task.json>

# 第 5 步:看状态
python scripts/swarm_drive.py list
python scripts/swarm_drive.py status <task_id>
```

**回归测试是 v1.4 的关键产出** —— 它锁住了所有"v1.0 → v1.3 已修过的 bug"。改完代码**先跑它**再宣告完成。

```bash
# 0. 切到 skill 根目录(脚本里的相对路径依赖;或者用绝对路径跳过这一步)
cd "<skill 根目录>"      # Linux/Mac
# 或者:
cd "C:\Users\ASUS\AppData\Local\hermes\skills\devops\kanban-swarm-scheduler"   # Windows

# 1. 先跑 sanity check(30 秒内验证本机能跑)
python scripts/sanity_check.py

# 2. 看 dry-run 计划(不会创建任何任务)
python scripts/swarm_drive.py run --task examples/task.simple.json --dry-run

# 3. 真跑(会用现成的 dev/tester/default profile,跑个最小例子)
python scripts/swarm_drive.py run --task examples/task.simple.json
```

如果第 1 步 5 项都 ✅,说明在本机可跑。第 2 步的 `--dry-run` 会告诉你**这个 task 会创建多少 kanban 任务、用哪些 profile、谁不存在**。

---

## 三、目录结构

```
kanban-swarm-scheduler/
├── SKILL.md                      # 本文件
├── examples/
│   ├── task.simple.json          # 最小 2 step 流水线(用 dev/tester/default profile)
│   ├── task.valid.json           # 30s 超时验证
│   ├── task.login.json
│   ├── task.e2e.json
│   └── _e2e_helper.sh
├── scripts/
│   ├── lib_swarm.py              # 共享库:hermes CLI 封装 + 状态机 + 默认 prompt 契约
│   ├── swarm_step.py             # 单 step 包装器(start / wait / extract)
│   ├── swarm_drive.py            # 步骤驱动器(串行执行所有 step,支持 --dry-run)
│   ├── sanity_check.py           # 30 秒内验证本机能跑通(5 步检查)
│   └── regression_check.py       # 12 项全量回归测试
├── references/                   # (留作扩展)
└── workflow/                     # 运行时 workspace
```

---

## 四、profile 名:必须先用 `hermes profile list` 看本机有什么

> 🔴 **不存在的 profile → 任务会静默卡在 ready**(见 `kanban-orchestrator` skill "Profiles are user-configured" 节)。**永远不要在 task JSON 里瞎编 profile 名**。

`examples/task.simple.json` 现在引用的是**通用 profile 名**:`dev` / `tester` / `default`。但你的本机 profile 名可能不一样。**第一步永远是**:

```bash
hermes profile list
```

如果你想用自己的 specialist 团队(如 `dev-security` / `frontend-dev`),需要先 `hermes profile create <name>` 创建,或者编辑 `task.simple.json` 把 profile 字段改成你已有的。

**`swarm_drive.py run --dry-run` 会自动做 profile 预检**,引用了不存在的 profile 会清晰报错,而不是让你等 30 分钟才发现全卡在 ready。

---

## 五、task JSON 模板

```json
{
  "task_id": "T-myproj",
  "title": "我的多 step 任务",
  "description": "整体说明",
  "tenant": "myproj",
  "max_step_retries": 2,
  "steps": [
    {
      "step_id": "S1-impl",
      "title": "Step 1: 实现",
      "goal": "实现 X 模块",
      "wait_max_runtime": 1200,
      "workers": [
        {"profile": "dev", "title": "worker A", "body": "..."},
        {"profile": "dev", "title": "worker B", "body": "..."}
      ],
      "verifier":    {"profile": "tester", "title": "验收"},
      "synthesizer": {"profile": "default", "title": "汇总"}
    },
    {
      "step_id": "S2-fix",
      "title": "Step 2: 修复",
      "goal": "修复 Step 1 反馈的问题\n\n## 上一步交付物\n(运行时由 swarm_drive 自动注入)",
      "wait_max_runtime": 1200,
      "workers": [...],
      "verifier":   {...},
      "synthesizer": {...}
    }
  ]
}
```

可参考 `templates/swarm-task-json-template.json`(在 `kanban-commands-cheatsheet` skill 里)。

### 5.1 task JSON 字段说明(2026-07-02 补)

| 字段 | 必填 | 默认 | 含义 |
|---|---|---|---|
| `task_id` | ❌ | 自动生成 `T-` + 6 字符 hash | task 唯一 ID |
| `title` | ✅ | - | task 标题 |
| `description` | ❌ | `""` | 整体说明 |
| `tenant` | ❌ | `"default"` | 板子上 task 的命名空间 |
| `max_step_retries` | ❌ | `3` | 整个 step 重试上限(含 verifier) |
| `steps[].step_id` | ✅ | - | step 唯一 ID(每 task 内) |
| `steps[].title` | ✅ | - | step 标题(leader 6 段汇报用) |
| `steps[].goal` | ✅ | - | step 目标 |
| `steps[].wait_max_runtime` | ❌ | `1800`(秒 = 30 分钟) | 单 step 等待上限,**短任务**可设 `600` / `300` 触发超时回收 |
| `steps[].wait_poll_interval` | ❌ | `30`(秒) | 状态轮询间隔 |
| `steps[].step_estimated_minutes` | ❌ | `5` | **leader 自估**(5min 拆步原则,§1.5.2)。**可选**,纯文档用途,不影响 runtime |
| `steps[].workers[].profile` | ✅ | - | dev profile 名 |
| `steps[].workers[].title` | ❌ | `"worker"` | worker 标题 |
| `steps[].workers[].body` | ❌ | `""` | worker 任务描述(**leader 不写**,§15.0 三条核心纪律) |
| `steps[].verifier.profile` | ✅ | - | tester profile 名 |
| `steps[].synthesizer.profile` | ✅ | - | 汇总 profile 名 |

**🔴 CHECKPOINT · 派 task 前**(新增,v1.8.8):
1. 整个 task 必走 §1.5 工作流(反问 → 5min 拆步 → tester 审)
2. 每个 `step_estimated_minutes` ≤ `5`,否则回到 §1.5.2 重拆
3. 派 dev 前 `tester` 必须先在方案上签字("通过")— §1.5.3

---

## 六、运行命令

### 6.1 dry-run(强烈建议第一次先跑这个)

```bash
python scripts/swarm_drive.py run --task <task.json> --dry-run
```

会打印:
- task JSON 路径、workspace 根、tenant
- 每个 step 的 worker/profile/verifier/synthesizer(以及 worker body 预览 80 字符)
- 将涉及的 profile 列表
- profile 预检结果(缺哪个 → 给出 2 个修法)
- **未替换的占位符警告** (`{{xxx}}` 或顶层字段值是 `/path/to/your/repo` / `TODO` 等占位文字)(v1.3 新增)

> **🔴 CHECKPOINT · 占位符警告必须解决**:
> 警告出现说明 task JSON 里有 `{{xxx}}` 没被 swarm_drive 替换,worker 接到任务会看到字面 `{{target_dir}}`。
> **不要**忽略警告直接跑,先:
> 1. 看哪个变量没替换(看 `xxx` 名字)
> 2. 确认 task JSON 顶层有同名 string 字段,或 `_LEADER_CONFIG.xxx` 嵌套字段
> 3. 改完再跑一次 dry-run 直到警告消失

#### 6.1.1 占位符警告详解(v1.3 新增)

复制 `examples/task.simple.json` 改一改第一次跑,**最容易栽的坑**就是忘了改 `target_dir`,worker 接到任务真的去扫描字面 `/path/to/your/repo`。dry-run 现在会自动检测两类问题:

**类型 1:未替换的 `{{xxx}}` 占位符**

```json
{
  "target_dir": "/path/to/your/repo",   // ← 没问题(提供替换值)
  "steps": [{
    "goal": "扫描 {{target_dir}} 下的问题"   // ← 正常引用
  }]
}
```
上面这个是合法的(顶层有 `target_dir`,goal 引用了)。dry-run 不会报警。

```json
{
  "steps": [{
    "goal": "扫描 {{target_dir}} 下的问题"   // ← 但顶层忘加 target_dir
  }]
}
```
这种会报警:
```
[dry-run] ⚠️  发现 1 个未替换的占位符:['target_dir']
```

**类型 2:占位模板字面值**(顶层字段值含 `your` / `xxx` / `TODO` / `CHANGEME` / `/path/to/` 等)

```json
{
  "target_dir": "/path/to/your/repo"   // ← 故意留的占位文字,你没改
}
```
会报警:
```
[dry-run] ⚠️  顶层字段值看起来是占位模板,没改成实际值:["target_dir = '/path/to/your/repo'"]
[dry-run]    worker 会按字面内容去执行(扫描字面 '/path/to/your/repo' 等)
[dry-run]    修法:打开 task JSON,把模板值改成实际路径/字符串
```

**如何修**:打开 task JSON,把 `/path/to/your/repo` / `<your-xxx>` / `TODO` 等改成实际值,再跑一次 dry-run 确认没警告了再真跑。

### 6.1.2 跑中失败模式速查(if-then 三段式)

| 失败模式 | 一线修复 | 仍失败兜底 |
|---|---|---|
| **verifier fail**(板子上 verifier 标 `failed`)| 看 `state.json::steps[i].verifier_report` 找具体测试失败项,改 task JSON 重跑该 step | `max_step_retries` 用完后进 dead-letter,需手动 `hermes kanban archive` 清理 |
| **dev 超时**(默认 `wait_max_runtime=1800s`)| `ls workflow/<T>/deliverables/` 物理验证产物是否落盘 | 产物已落盘 → Leader 手动 `cat > submission.md <<EOF` 补全;产物未落盘 → 重跑该 step,不调 `max_step_retries` |
| **synth 标 `blocked`** | **正常状态**!`wait_for_step` 已把 `blocked` 视同 `done`,别等 | 真阻塞时看 synth 的 prompt 是不是缺 `{{xxx}}` 占位符 |
| **worker 报 "No such file: /path/to/your/repo"** | 走 §6.1.1 占位符修复,回 dry-run | — |
| **"profile X not found"** | `hermes profile list` 看本机有什么,改 task JSON 的 `profile` 字段 | 没这个 profile 就 `hermes profile add X` 装一个再跑 |


### 6.2 正式跑

> **🔴 CHECKPOINT · 去掉 `--dry-run` 前请确认**:
> 1. `python scripts/sanity_check.py` 已通过(防 profile 缺失)
> 2. dry-run 输出无占位符警告(防 worker 收到 `{{xxx}}` 字面)
> 3. task JSON 的 `steps[*].wait_max_runtime` ≥ 真实耗时估计 × 2(默认 1800s,30 分钟;短任务可设 600s 触发超时回收)

```bash
# 从任意目录跑(用绝对路径)
python "C:\Users\ASUS\AppData\Local\hermes\skills\devops\kanban-swarm-scheduler\scripts\swarm_drive.py" \
    run --task "C:\path\to\task.json"

# 或 cd 到 skill 根后用相对路径
cd "<skill 根>" && python scripts/swarm_drive.py run --task examples/task.simple.json
```

**中断恢复(v1.3)**:本 skill 已注册 SIGINT 处理器 —— `Ctrl+C` 时会保存当前 state 到 `state.json` 并退出(退出码 130)。下次再跑同一条命令,从断点续跑(已完成 step 跳过)。

**板子状态 sync(v1.3 新增)**:如果上次进程是被 SIGKILL / `taskkill` / 终端断电 等无法捕获的信号杀掉(没保存 state),重新跑会进入**保守 sync 流程**:

- 对本地 state 中 *还没标 done* 的每个 step,挨个查板子上 workers / verifier / synth 各自的 status
- **所有 ID 都 done** → 本地也标 done(避免重跑)
- **有 blocked / failed** → 本地标 blocked,退出码 4
- **还有 running / todo** → 不主动 sync,让 drive 正常重跑,并打印每步真实状态:

```
[drive] ⏳ step S1-scan 板子上尚未全部完成 (statuses={'t_xxx': 'running', 't_yyy': 'todo'}),本次将继续尝试
```

这个设计是故意的:**不会**因为"板子上 root task 显示 done"就盲目把整个 step 标 done —— 因为可能 synth 还没跑(真 e2e 遇到过这种状态)。

### 6.3 状态查询(v1.1 改进:pretty 表格 + fallback 查板子)

```bash
# 列所有 task(本地 workflow + 板子上由本 skill 创建的 root)
python scripts/swarm_drive.py list

# 看单个 task(本地 state.json,失败时 fallback 到 hermes kanban show)
python scripts/swarm_drive.py status <task_id>
```

**list 输出示例**:
```
(另有 36 个 worker/verifier/synth 子任务未显示,用 `hermes kanban show <root_id>` 看)
TASK ID                  SOURCE   STATUS         STEPS  TITLE
──────────────────────────────────────────────────────────────────────────────────────────
T-final-test             local    🔄 running      1      最小可用样例:代码审查 + 修复
t_c1cbf4ed               board    ✅ done         None   Swarm: [S1-audit] Step 1: 代码审查
...

共 10 个 task(1 本地 / 9 板子)
```

**status 输出示例**(本地优先,板子 fallback):
```
Task ID    : T-final-test
Title      : 最小可用样例:代码审查 + 修复
Status     : in_progress
Started    : 2026-07-02T03:24:33+00:00

Steps (1):
──────────────────────────────────────────────────────────────────────
STEP ID          STATUS         ATTEMPTS   ROOT               SYNTHESIZER
──────────────────────────────────────────────────────────────────────
S1-audit         🔄 running      1          t_c1cbf4ed         t_6d71b7f1
```

#### 6.3.1 7 种 emoji 状态字典(2026-07-02 加)

`swarm_drive.py list` / `status` 输出会用到这些 emoji(由 `swarm_drive.py::cmd_list` line 1172-1182 定义):

| Emoji | 状态 | 含义 | leader 介入 |
|---|---|---|---|
| ✅ done / completed | task 已完成 | 正常 | 不用 |
| 🔄 running / in_progress | task 正在跑 | 正常 | 不用 |
| ⏳ ready | task 准备好待派发 | 正常 | 不用(等 dispatch) |
| 🚫 blocked | task 卡住等 leader 决定 | **异常** | **必介入**(§11.11.1) |
| ❌ failed | task 失败 | **异常** | 必介入(§11.11.1) |
| 📋 todo | task 待启动 | 正常 | 不用 |
| 📦 archived | task 已归档 | 正常(hermes 自动 archive) | 不用 |

#### 6.3.2 waiting_confirm 卡点识别(2026-07-02 加)

**症状**:`list` 看到 task 标 ✅ done 但 `state.json::final_metadata.blocked_step` 有值。

**根因**:drive 写 state.json 时,**部分 step done 但有 worker blocked**(synth 还没发完报告就被系统标 blocked),drive 把 synth blocked 视同 done(§11.10 changelog v1.8.3 fix)。

**leader 介入 SOP**(if-then 三段式):
1. **一线**:看 `state.json::final_metadata.blocked_step` 是哪个 step
2. **决策**:
   - 真的是 dev 卡了 → §11.11.1 救援命令
   - 实际产物已落盘 → §11.11 救援 `complete` 标完成
3. **续跑**:`swarm_drive run --task <task.json>`,已完成 step 跳过

**🔴 CHECKPOINT · 不要**:
- 看到 ✅ done 就以为全跑通了,**必须**查 `state.json` 是否有 `blocked_step` 残留
- **不要**手动改 state.json 抹掉 `blocked_step` 字段(§11.10 反例 3)

### 6.4 (v1.8.4 移除)原来的一键编排 + final.md

**v1.8.4 起已移除此功能**。user 反馈 final.md 这一步骤没意义,
原 `swarm_orchestrate.py` 文件已删除,只保留 `swarm_drive` 跑流水线本身。
需要交付物时,leader 自己 `tail /tmp/swarm.log` + 看板子状态即可。

---

## 七、跨平台运行

| 平台 | Python 命令 | 路径分隔 | shell |
|---|---|---|---|
| Linux / macOS | `python3` 或 `python`(脚本自动用 `sys.executable`) | `/` | bash / zsh |
| Windows | `python`(注意:**没有 python3**)| `\` 或 `/` | PowerShell / cmd / git-bash |

**坑**:
- **Windows 没有 `python3` 命令**(v1.0 硬编码了 → v1.1 已改为 `sys.executable` 兼容)
- Windows 上用 git-bash 时,`python` 解析路径用反斜杠;脚本内部都用 `pathlib.Path`,没问题
- 含空格路径必须加引号(`C:\Program Files\...`)

---

## 八、进度反馈示例(改进后)

每 30 秒打一行,例如:

```
[S1-audit] 02:13 / 20:00  |  root=abc123  |  workers: w_dev1=done  w_dev2=running  |  verifier=ready  |  synth=todo
```

- 时间格式 `MM:SS / MM:SS`(已耗时 / 超时上限)
- workers 状态可读(worker id 后 4 位)
- 三种角色分别报状态

`swarm_step.py wait` 自定义进度回调会打更详细的 `[swarm_step] <step_id> 00120s | w_xxxx=running | v=ready | s=todo`。

---

## 九、退出码

| 退出码 | 含义 | Leader 怎么办 |
|---|---|---|
| 0 | 全部成功 | 通知用户验收 |
| 2 | 配置错误(task JSON 字段错) | 修 task JSON,重跑 |
| 3 | blocked(某步等用户决策) | 看 state.json 哪个 step block,联系用户 |
| 4 | gave_up(连续崩溃超限) | 看 task_ops 上限,可能要修 profile 或调 max_step_retries |
| 5 | 超时 | 调大 wait_max_runtime 或拆小 step |

---

## 十、底层依赖

- **每个 step 内部**仍走官方 `hermes kanban swarm` 命令(在 `lib_swarm.create_swarm`)
- **状态**写本地 `workflow/<TASK_ID>/state.json`,**不**写 kanban.db
- **产物提取**靠 `hermes kanban show <synthesizer_id>` 读 metadata 字段
- **仅依赖 Python 标准库 + hermes CLI**(无 pip install)

---

## 十一、坑与陷阱

### 11.1 不存在的 profile → 静默卡死(已加预检)

旧版:用户写 `dev-security` 但本机没这个 profile → swarm 创建后永远 ready,没人 spawn,user 等 30 分钟才发现。
**v1.1 修复**:`--dry-run` 会预检 `hermes profile list`,缺哪个立刻报。

### 11.2 跨平台 python3 问题(已修)

旧版硬编码 `python3` → Windows 直接 `No such file or directory`。
**v1.1 修复**:用 `sys.executable` 自动适配。

### 11.3 lib_swarm 缺 import re(已修)

旧版 `get_root_blackboard` 用了 `re.search` 但没 import → 提取 handoff 时 NameError。
**v1.1 修复**:补 `import re`。

### 11.4 lib_swarm 缺 now_iso(已修)

旧版 `wait_for_step` 调 `now_iso()` 但只在 `swarm_drive.py` 定义 → 从 `swarm_step.py` 直接调 wait_for_step 会 NameError。
**v1.1 修复**:把 `now_iso` 搬到 `lib_swarm.py`。

### 11.5 必须 cd 到 skill 根目录跑(部分缓解)

旧版 SKILL.md 说"必须 cd",但没给绝对路径方案。
**v1.1 缓解**:脚本支持绝对路径(用 `Path(__file__).parent` 找 scripts/),所以从任意目录跑都行。但**示例 task JSON 还是相对 examples/**,建议 cd 一下。

### 11.6 中断恢复

state.json 在 `workflow/<TASK>/` 下。Ctrl+C 后再次 `swarm_drive.py run --task ...` 会从断点续跑(已完成 step 跳过)。

> **🔴 CHECKPOINT · 续跑前**:
> 1. `cat workflow/<TASK>/state.json` 看当前 step 状态(是 `running` 还是 `waiting_confirm`)
> 2. 确认 `state.json` 里的 `step_attempts` 没超 `task.json::max_step_retries`,否则新启动会进 dead-letter
> 3. **不要**手动改 state.json(会破坏 ratchet 链)

### 11.7 max_step_retries 包含 verifier 失败

整 step 重试是连 verifier + synthesizer 一起重启,不只是 worker 重跑。

### 11.8 examples 里看到的 30s 验证用法

`examples/task.valid.json` 是端到端连通性测试,故意设 `wait_max_runtime: 30` 触发超时回收。跑完记得 `hermes kanban archive` 清理对应卡。

### 11.9 swarm 创建去重(待修)

如果 swarm_step 重试时,swarm 已经创建过但因为 wait 超时而失败,swarm_step **不会**复用,会再创建一组新 task。这可能导致同一个 step 在板子上有多份同名 root。**这是已知的 edge case,本版本未修复**。

### 11.10 反例黑名单:跑本 skill 不要做的事(2026-07-02)

**❌ 反例 1:别让 dev 报"我做了"就信**
- **症状**:Dev 子进程说"任务完成,代码已提交"但 `ls deliverables/` 空空
- **一线修复**:跑完每个 step 用 `ls -la workflow/<T>/deliverables/` + `wc -l` 物理验证产物存在
- **仍失败兜底**:Dev 大概率已超时,产物没真落盘。Leader 手动 patch 写产物,不让 Dev 再跑
- **根因**:LLM 子进程 token 用尽时输出"汇报式结果",不是真落盘

**❌ 反例 2:别忽略 dry-run 的占位符警告直接跑**
- **症状**:dry-run 输出 `⚠ {{project_dir}} 未替换`,user 觉得"应该没事吧"直接跑
- **一线修复**:`grep '{{' task.json` 看哪个变量没替换,加到顶层 string 字段
- **仍失败兜底**:Worker 接到任务看到 `{{project_dir}}` 字面,会去扫描 `/path/to/your/repo` 然后报 "No such file"
- **根因**:占位符 = task JSON 字段没填,worker 没有"猜"的义务

**❌ 反例 3:别手动改 `workflow/<T>/state.json`**
- **症状**:user 看 state.json 觉得 "step 状态不对" 直接 vim 改
- **一线修复**:改完 `git diff` 一下,看确实是脚本 bug 而不是数据问题
- **仍失败兜底**:状态机是 ratchet 链,手动改坏一个字段后续 step 全乱,**只支持 `rm -rf` 重来**
- **根因**:state.json 是 swarm_drive 的真理来源,人工改 = 制造隐式状态机分裂

**❌ 反例 4:别同 workspace 跑两个 drive 进程**
- **症状**:两个 `python swarm_drive.py run` 同时对同一个 task.json 启动
- **一线修复**:`ps aux | grep swarm_drive` 查重,kill 多余的
- **仍失败兜底**:两个进程会同时改 `workflow/<T>/state.json`,覆盖对方写入,产生 silent corruption
- **根因**:drive 没 file lock,跑前必须自检

### 11.11 卡死/超时/失败救援 SOP(if-then 三段式 · 2026-07-02)

**触发条件**:`swarm_drive.py run` 退出码是 **3 / 4 / 5**(`echo $?` 看),且 `state.json::final_metadata` 有 `blocked_step` / `failed_step` / `failed_reason` 字段。

**默认 `wait_max_runtime = 1800s`(30 分钟)**,由 `lib_swarm.SwarmTopology` 定义(line 179)。**用户**可在 task JSON 里调小到 600s/300s 触发超时回收做连通性测试(`examples/task.valid.json` 就是 `wait_max_runtime: 30`)。

| 退出码 | 失败类型 | 一线修复 | 仍失败兜底 |
|---|---|---|---|
| **3 = blocked** | worker 真要 leader 决定(板子上 `blocked` task)| **必看** §11.11.1 救援命令清单 | 改完决策 → `swarm_drive run` 续跑 |
| **4 = gave_up** | worker 主动放弃(重试 3 次还失败)| 看 `state.json::final_metadata.failed_reason` 找根因 | 改 task JSON,`swarm_drive run` 重试该 step |
| **5 = SwarmError**(含 timeout)| `wait_max_runtime` 到了还没完成(默认 1800s) | **先** `ls workflow/<T>/deliverables/` 看产物是否落盘 | 产物已落盘 → Leader 手动 `cat > submission.md` 补全 + `hermes kanban complete`;产物未落盘 → `swarm_drive run` 重跑该 step |

#### 11.11.1 blocked 救援命令清单(`swarm_drive` 自动打印)

当退出码 = 3,drive 末尾会自动打印这段(由 `swarm_drive.py::_print_recovery_hint` 生成):

```bash
# 1) 看 task 现状
hermes kanban show <task_id>
hermes kanban log <task_id>

# 2) 决策后手动介入(四选一)
hermes kanban unblock <task_id>          # 解除 block,worker 继续
hermes kanban dispatch <task_id>         # 重新派发
hermes kanban complete <task_id> --summary '...fix done'    # 标完成(已修过)
hermes kanban fail <task_id> --reason '...'                  # 标失败

# 3) 恢复 drive(从断点续跑,已完成 step 跳过)
python scripts/swarm_drive.py run --task <task.json>
```

**🔴 CHECKPOINT · 救援前**:
1. **必须**先看 `hermes kanban log <task_id>` 找 block 根因,**不要**无脑 unblock
2. **不要**手动改 `state.json` —— §11.10 反例 3
3. `complete` 命令必须带 `--summary` 说明改了什么,否则 verifier 重审会判没改

### 11.11.2 timeout 救援(默认 1800s)

**短任务场景**:你设 `wait_max_runtime: 600` 想测连通性,worker 还没返回就 timeout。

**现象**:
```
[drive] step S1-XYZ 错误: SwarmError("step 等待超时 (600s),最后状态: {t_xxx: 'running'}")
```

**一线修复**:
```bash
# 1) 物理验证产物
ls workflow/<T-XYZ>/deliverables/

# 2) 看 state.json 当前 step 状态
cat workflow/<T-XYZ>/state.json | python -m json.tool | grep -A5 'steps'
```

**仍失败兜底**:
- **产物已落盘** → 手动 `cat > submission.md <<EOF` + `hermes kanban complete <task_id> --summary 'manual fallback'`,然后 `swarm_drive run` 续跑
- **产物未落盘** → 调大 `wait_max_runtime` 到 1800,改 task JSON,`swarm_drive run` 重跑(从断点)

**根因**:LibSwarm 守的 1800s 是为"LLM 跑长任务"设的,真业务小工具(单元测试)反而要主动调小,这是 user / leader 的责任

---

## 十二、扩展位

- `references/` 当前空,可放:
  - "如何把 multi-agent-scheduler SQLite 数据迁过来"
  - "如何对接 Telegram 通知"
  - "自定义 verifier prompt 模板"
- `workflow/` 是运行时目录,持久化 state.json

---

## 十三、相关 skill

- `kanban-orchestrator` — orchestrator profile 拆步策略
- `kanban-worker` — worker 生命周期
- `kanban-commands-cheatsheet` — 36 个 kanban CLI 子命令速查 + 可复用模板(`templates/swarm-task-json-template.json`)
- `multi-agent-scheduler` — SQLite 版的"Leader 派 Dev/Tester"流程(本 skill 的同类替代方案)
- `hermes-subagent-isolation` — `hermes -p <profile>` 子进程机制

## 十四、参考

- 官方 `hermes kanban swarm` 文档:`~/.hermes/hermes-agent/website/docs/user-guide/features/kanban.md`
- 多层 fan-out 替代方案:`kanban-commands-cheatsheet` skill §3.3 / §12

## 十五、Leader 视角使用本 skill 的纪律

如果你用本 skill **派 dev / tester 真写代码、真验收**(而不是自己写),先读 [`references/leader-discipline.md`](references/leader-discipline.md)。

**核心三条**(违反任意一条就是 leader 滑到 dev 视角):

1. **不写 `worker.body`** —— body 留给 dev profile 接到 task 后自己展开。leader 只写 `worker.profile` + `worker.title`。
2. **不写业务代码**(D:\\...\\hermes-config-tool 这种项目目录下的代码),那是 dev 的活。
3. **leader 只修 skill 自身代码**(`scripts/*.py`)—— **不修业务代码**(D:\\HermesProject\\... 下的代码),那是 dev 的活。

完整责任矩阵 + leader/discipline task JSON 正反示例见 `references/leader-discipline.md`。

如果你用本 skill 跑**长任务**(≥2 step 或 wait_max_runtime ≥ 300s),leader 必须遵守
[`references/leader-reporting-cadence.md`](references/leader-reporting-cadence.md) 的
汇报规范 —— **每 60 秒一次 + 6 段模板 + 不写技术 ID**。

**6 段汇报模板(2026-07-02 内联到这里,免切文件)**:

| # | 段名 | 含义 | 例子 |
|---|---|---|---|
| 1 | **这一步是什么** | 用大白话讲 step 在做什么 | "2 个 dev 同时写 find_hermes_root() 函数" |
| 2 | **谁在做** | profile 名,别用 task ID | "dev profile 2 人" |
| 3 | **在做什么** | 当前进度 | "worker 2 写完测试,worker 1 还在写实现" |
| 4 | **产出在哪** | 真实路径,别贴抽象 ID | "D:/HermesProject/hermes-config-tool/ 还没文件(LLM 在写)" |
| 5 | **卡没卡** | 3 个 emoji 一眼看清 | "✅ 没卡 / ⏸ blocked / ❌ failed" |
| 6 | **下一步** | leader 准备做什么 | "等 worker 1 done,verifier 启动审查" |

**❌ 严禁 / ✅ 必须** 一并记到这:
- ❌ 堆技术 ID(t_xxx / step_id / attempt N) / ✅ 用任务名 + 步骤名
- ❌ 贴代码 diff / ✅ 说"bug 是什么 + 修在哪"
- ❌ "我在想" 超过 30s 不动手 / ✅ 立刻给结论 + 下一步
- ❌ 静默 5 分钟 / ✅ **每分钟必报**(user 原话)

完整规范见 `references/leader-reporting-cadence.md`(`§3 严禁 vs 必须` / `§4 阻塞场景处理` / `§5 完成/失败模板`)。

如果你想**派真业务样板**(开发一个工具 / 一个脚本库)真验本 skill,读 [`references/real-business-recipe.md`](references/real-business-recipe.md) — 包含本 skill 跑真业务时已知 6 个 P0 坑(v1.8.3 都已修)与 7 项"可交付"判定。

### 15.1 (v1.8.4 移除)promised-deliverables 自动 emit 铁律

**v1.8.4 起已移除**。原铁律是"SKILL.md 描述的每个一等交付物,代码路径必须自动产生它",但
final.md 这个一等交付物整体被 user 删了(无意义),铁律失去了最大反例场景。
如未来真要加一等交付物,leader 自评"用户能否不调任何额外命令拿到产物"即可,不写进 SKILL.md 铁律。

### 15.2 Skill 名字冲突陷阱:`.bak` 目录会被当作候选 skill

**症状**:`skill_view(name='kanban-swarm-scheduler')` 报错 `Ambiguous skill name 'kanmes-swarm-scheduler': 2 skills match`,列出 `.bak.20260702-110817/SKILL.md` 和主 `SKILL.md`。

**真因**:本 skill 升级历史留了 `.bak.<timestamp>/` 备份目录在 skill 根下。Hermes skill 发现会扫所有子目录的 `SKILL.md`,**任何 `.bak*` / `.old*` / `_archive*` 目录都会被扫到,造成冲突**。

**修法**:升级后立即把 `.bak.<timestamp>/` 移出 skill 根(或改名前缀让发现器跳过)。**不要**留在原地 —— 它不会自动清理,会持续污染 skill 名字解析。

**预防**:以后做 skill 升级的快照,**用 `cp -r <skill> <skill>.bak.<ts>` 这种 sibling 而不是 `<skill>/.bak.<ts>/` 这种 child**。前者是 sibling 文件,后者是子目录,前者不会被扫到。