# Kanban Swarm Scheduler — 变更日志

> 本文件记录 kanban-swarm-scheduler 历次版本变更。SKILL.md 第 15 行起的 175 行 changelog 已于 2026-07-13 v2.7 鲁班打磨时搬到这里,SKILL.md 顶部只留 1 行指针。
>
> **维护纪律**(2026-07-13 立):以后每次版本升级,只在文件末尾追加新版本段,旧段保留不动。新读者从顶往下读 = 时间线从老到新。

---

> **v2.7 改进(2026-07-03):Windows Python shim 坑实测 + §11.2 stale 修正 + task_workspace 路径双倍坑**
> 1. ✅ **§11.2 重写 · 修正 stale 描述** —— SKILL.md 原写"v1.1 修复:用 `sys.executable` 自动适配",但 `swarm_drive.py` 至今仍硬编码 `"python3"` 调 `swarm_step.py` 子进程。本会话实测:首次跑直接 exit 9009。**新结论:Windows 上必须先给 `python3` 一个能用的解析**(三种方案,推荐 A)
> 2. ✅ **§11.2.1 新增 · WindowsApps python3.exe 是坏的 App Installer stub** —— `C:\Users\<user>\AppData\Local\Microsoft\WindowsApps\python3.exe` 是 121B 符号链接到 `AppInstallerPythonRedirector.exe`,运行 `python3 --version` 静默 exit 49 无输出。**这文件存在 ≠ python3 可用**。修法 = 在 mingw64/bin 加 symlink 指向 venv python.exe(本会话已实测 OK)
> 3. ✅ **§11.2.2 新增 `--workspace` 路径双倍坑** —— `task_workspace(task_id, root)` 内部拼成 `root/workflow/tasks/<task_id>`。所以 `--workspace ./workflow` 实际产生 `./workflow/workflow/tasks/T-xxx/state.json`,**不是** `./workflow/T-xxx/state.json`。leader 找 state.json 找不到会以为没创建。修法 = 用 `--workspace ./`(skill 根)然后看 `./workflow/tasks/T-xxx/state.json`
> 4. 📋 **触发场景** — v0.2.0 mcp-write 任务首次跑,exit 9009 = WindowsApps shim。修复后 swarm_drive 立刻 start 成功 + wait 进入 polling

> **v2.6 改进(2026-07-03):v0.1.0 SHIP 完整 15 step 复盘 + §十二 panic 频率表扩到 6 行 + 新 §十五 v0.1.0 SHIPPED 终态参考**
> 1. ✅ **`references/wails-build-fatal-and-worker-exit-code.md` §十二 panic 频率表从 3 行扩到 6 行** —— S8a (前端 SkillsView 漏写) / S8c (TS union type narrow 失败) / S9 (4 view 1024 行 + build 干净 + 只缺 commit) 3 行新增,反映 worker LLM panic 模式从"完全不动"演化到"全部完成只缺 commit"的可观察趋势,**6 次 panic 全部 leader 5-10 min 接手 commit**
> 2. ✅ **`references/wails-build-fatal-and-worker-exit-code.md` 新 §十五 v0.1.0 SHIPPED 终态参考值** —— 12 view / 40 wrapper / 138 PASS / 11.4MB / wails build 9-11s 等关键数字 + 12 view 文件大小对照表 + leader 接续 commit 标准脚本。**future hstudio 工作的"已知良好终态"参考**,不必再 discover
> 3. ✅ **`references/wails-build-fatal-and-worker-exit-code.md` §十五末尾 v0.2.0 planning 起点** —— `hermes mcp serve` 子命令已存在 + `github.com/modelcontextprotocol/go-sdk v1.4.0` 已装 + 40 wails wrapper 可直接 reshape 成 MCP tool。用户已选 A MCP server 但暂缓,等人工使用验证后再激活
> 4. 📋 **不动** v0.x/v1.x/v2.0-v2.5 决策规则,只在 reference file §十二 + §十五 新增
> 5. ⚠️ 本会话(2026-07-03 21:18)撞见 SKILL.md 真实状态(版本号停在 v2.3)和文档描述(stop at v2.5)漂移;已 patch frontmatter version 2.3 → 2.6

> **v2.5 改进(2026-07-03):S8a-S8c 真业务 4 坑 + 漏 dispatch verifier 模式 + user-driven resume 协议**
> 1. ✅ **`references/wails-build-fatal-and-worker-exit-code.md` 加 §13-16** —— S8a-S8c 实战 4 个新模式:
>    - **§13 TypeScript union type narrow bug**:`else` 必须改 `else if (page.status === 'ok')`,worker 写大 view 时 union 状态未 narrow → wails build 5 phases 全 fail exit status 2。S8c WikiView 707 行写完踩中,leader 修后 10.958s 干净
>    - **§14 `swarm_step.py start` 漏 dispatch verifier task 模式**:S8a/S8b/S8c 连续 3 step 都没自动创建 verifier task,verifier LLM 必须自己 `hermes kanban task add` 创建 verifier fallback task 然后 claim。这是 v2.3 漏判的 edge case
>    - **§15 worker 写完 700+ 行 view + wails build type fail 模式**:S8c WikiView 707 行写完但 union type narrow 错误,worker LLM 卡 wails build 重试不前进 11 min。leader 看 `wails build 2>&1 | tee /tmp/sX_wails.txt` → `grep "error TS"` → 直接 patch → 重 build
>    - **§16 user-driven resume 协议**:user 说"额度恢复了,继续" 立即恢复 pipeline,不等 cron tick。**与 cron-driven resume 区分**:cron 推进是周期性 fire,user-driven 是 user 主动说"go"。memory 已有这条 user pinned signal,本节让 SKILL.md 也承载协议
> 2. 📋 **本节 v2.5 是 v2.4 12 段 → 16 段的延续**(reference file §8-12 → §13-16),S8a-S8c 实战 4 坑直接落到 reference
> 3. ⚠️ **本节 v2.5 不动 §0.1-§0.3 决策规则**(那些 v1.9/v2.0 已定),只增加 reference 章节

> **v2.4 改进(2026-07-03):worker LLM panic 模式拓展(3 → 6) + wails bind 字段名错位 + export default 漏**
> 1. ✅ **`references/wails-build-fatal-and-worker-exit-code.md` 加 §8-12** —— S6-S7 真业务复盘 5 个新模式:
>    - **§8 wails bind 字段名错位**:Go struct tag 决定 TS 字段名(`json:"x"` → snake_case / `json:"-"` → PascalCase)。worker LLM 高频踩(snake_case 时习惯写 PascalCase),wails build 第一次就 TS 错
>    - **§9 wails view 必须 `export default`**:App.tsx 用 default-import,新写 view 习惯只 named-export → 编译报 `Module has no default export`
>    - **§10 leader 接手写 view 快速复制模板**:McpView 3 pattern(state machine / busy set / optimistic rollback)+ 5 步复制法
>    - **§11 S6 类型"写完缺 backup call" bug**:worker 写新 save handler 只写主逻辑,漏 `hermesloc.Backup` / `WriteAtomic` / `audit`。verifier hard gate 必带 backup 端到端测试
>    - **§12 worker LLM panic 频率统计表**:S4 / S6 / S7 三次 panic 模式对比 + 50 calls 预算经验值 + 救场时间
> 2. 📋 **响应 user 隐性信号** —— 本会话(2026-07-03 S6-S7)3 次 worker LLM panic 全是 leader `git status` 救场,但每次救场时**找的是相同文件**(profiles.go / CronView.tsx / PluginsView.tsx)。把"高频 panic 模式"和"高频救场 fix"沉淀到 reference,未来同类项目直接套
> 3. ⚠️ **本节 v2.4 是把 reference 7 段 → 12 段的延续**(file 7→12),SKILL.md §15.5 / §6.3.1 已涵盖前 3 panic 模式,本节把 5-12 段的实战 fix 落到 reference 等待下次 cherry-pick

> **v2.3 改进(2026-07-03):`swarm_step.py start` vs `swarm_drive.py run` 误用陷阱 + 1 分钟观测 SOP**
> 1. ✅ **新增 `references/swarm-step-vs-drive-misuse.md`** —— 真业务复盘:hermes-studio S3d(2026-07-03 18:18 → 18:50)leader 误用 `swarm_step.py start` 派 worker,**只创建 kanban.db 4 个 task record,不 spawn worker LLM**,38 min worker log 文件不存在。**真·driver 是 `swarm_drive.py run`**,它内部主动 claim + wait
> 2. ✅ **1 分钟观测 SOP** —— user 显式要求"1 分钟没动就排查":**Tick 0s 看状态 / Tick +60s 进排查阶段 / 排查后询问 user 改派路径 A/B/C**。决策表 + 诊断三件套(`kanban list` + `ls log` + `gateway.pid`)
> 3. ✅ **3 个 leader 急躁反模式** —— ① 派 LLM 覆盖(冲突 + 覆盖) ② 信 LLM 自报"3 遍" 0 证据力(本 skill §11.10 反例 1b 升级) ③ cross-check 后不 commit BLACKBOARD(本 skill §15.4.1)
> 4. ✅ **决策表 0-1 min 只观测 / 1-2 min 排查 / 2-3 min 询问 user / 3+ min 不擅自行动** —— 结构性选择(改 driver 路径)必须问 user,执行性小决策(派 vs 不派)可自主
> 5. 📋 **响应 user 真业务信号** —— 5 次 user 显式纠正("汇报进度" 3 次 / "不行,谁让你这样直接派的" / "B,1 分钟没动就排查")全部映射到 v2.3 三坑

> **v2.1 改进(2026-07-03):VERIFIER HARD GATE 模板沉淀**
> 1. ✅ **新增 `references/verifier-hard-gate.md`** —— 真业务复盘:hermes-config-tool S3a worker 报"36 tests pass, ran 3 times in a row",实际只跑 1 遍。LLM 自报数字零证据力。完整 VERIFIER HARD GATE + WORKER HARD GATE 模板 + 跨语言变体(Go/Python/Rust/Node/Wails)
> 2. ✅ **§11.10 反例 1b** —— 在原"产物落盘"反例旁补"测试通过数撒谎"反例,二者是 worker LLM 撒谎的不同场景,verifier 必须同时覆盖
> 3. ✅ **SKILL.md 指针** —— §11.10 反例 1 末尾加引用块,所有 swarm JSON 的 verifier.body 末尾都应该贴这个模板
> 4. 📋 **响应 user 真业务信号** —— hstudio 15-step runner cron 跑 S3a 时发现 v1 教训:verifier body 不强制贴 stdout = 默许 LLM 撒谎。这次落地

> **v2.2 改进(2026-07-03):补 cron 编排坑 + leader 主动 cross-check 铁律**
> 1. ✅ **新增 `references/cron-orchestration-pitfalls.md`** —— 真业务复盘:本会话 hermes-studio 15-step pipeline 踩 3 个 P0 坑:
>    - **坑 1**:`cronjob` tool 创建的 cron job **不会进 hermes gateway registry**(只在本对话 registry)→ pipeline 不自动推进
>    - **坑 2**:leader 主动 cross-check 后**应该**立刻 commit BLACKBOARD,但 leader 拖延 → 下个 worker 卡在同一坑重复浪费时间 + user 显式指出"失职"
>    - **坑 3**:step JSON 缺 verifier hard gate → verifier 默许 worker LLM 自报 PASS(实际撒谎"3 times in a row")
> 2. ✅ **§11.10 反例 5 新增** —— "别信 cron job 自动推进"。配套 if-then 三段式:验证 / 兜底 / 根因
> 3. ✅ **§15.4 新增** —— "主动 cross-check 永不延期"铁律,把坑 2 的修复沉淀成 leader 跨 15 步的纪律
> 4. ✅ **KNOWN-ISSUES-with-workarounds 段加**:每个坑的兜底方案 A/B/C
> 5. 📋 **响应 user 真业务信号** —— 本会话 2026-07-03 三次 user 吐槽("S3a 测试那么久" / "gcc 卡住没及时通知" / "汇报进度" )全部映射到 3 个 P0 坑

> **v2.0 改进(2026-07-03):补 §3.1 脚本决策树 + §15.0 汇报铁律**
> 1. ✅ **§3.1 脚本使用决策树** —— 6 个脚本角色分类表 + 7 步 if-then 决策树 + 5 条反模式 + 🔴 CHECKPOINT · leader 派发前必跑顺序(sanity → dry-run → step-0 闸门 → drive)。leader 最常问的"现在该跑哪个脚本"问题有明确答案
> 2. ✅ **§15.0 汇报触发条件与"每分钟必报"固定要求** —— 把 references/leader-reporting-cadence.md 里的软规则升到 SKILL.md 铁律:触发场景表(5 类必须 vs 1 类不需)+ 5 条硬规则(0 分钟/60s/完成立即/blocked 立即/用户提问立即)+ 5 条反模式 + 实现命令伪代码 + 🔴 CHECKPOINT · 启动 30 秒内必做 3 件事
> 3. ✅ **物理验证全过** —— sanity_check.py 6/6 ✅ + regression_check.py 21/21 ✅(12.1s),SKILL.md 1217 行 / 20 个 CHECKPOINT / 33 个小节,改动没破坏任何 v1.0→v1.3 已修回归项
> 4. 📋 **响应 user 新需求** —— "脚本在什么情况改如何使用这个得补充清楚,每分钟汇报进度时固定要求" — 文档对齐 leader 实际工作节奏

> **v1.9.1 改进(2026-07-03):新增 §0.2 step-0 强制方案审查闸门**
> 1. ✅ **§0.2 方案审查闸门** —— v1.9 §0.1 写的是"决策是否走本 skill",§1.5 是"step 内前 3 步";两者之间漏了"启动 swarm 流水线之前"的最后闸门。补独立 tester 子任务派发完整流程 + 实测 prompt 模板 + 修复优先级表 + 本会话 hermes-studio 真业务复盘
> 2. ✅ **🔴 CHECKPOINT**:派 swarm 真跑前必须有对话历史可见的 tester verdict(如 `[REVIEW arch-002: PASS]`)
> 3. ✅ **触发场景**:12+ 模块 / 重写 / GUI / 推倒重写(本会话 v1.9 §0.1 5 信号全命中)
> 4. ✅ **防 LLM 跳过 §0.1 默认** —— "SKILL.md 写一套 ≠ 实际跑一套"硬教训(MEMORY.md)的显式落地

> **v1.9 改进(2026-07-03):借鉴 grill-me skill 5 原则重写 §1.5.1**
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
> 7. ✅ **examples 改用本机真实 profile** — task.simple.json 现在引用 `dev`/`tester`/`default`,不再引用不存在的 `dev-security`/`tester-security`/`dev-frontend`