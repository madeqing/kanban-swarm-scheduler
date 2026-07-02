# Leader Discipline — 用本 skill 派 dev / tester 时不能犯的错

> 本文件记录从多次真实会话(2026-07-02 起)里学到的纪律。
> 当时 leader(本 skill 的调用者)反复滑到 dev 视角 —— 自己写代码、自己写测试、自己宣称"通过"。
> 用户明确说过的话(原文引用):
> - "**你不是 dev,你是 leader**"
> - "**我汇报任务id,不知道这个任务id的意义,不知道这个任务是在做什么,谁在做,做成什么样了,产出是什么**"
> - "**你的步骤汇报应该规范到skill中**"
> - "**作为leader你至少每分钟都得汇报进度**"
> - "**我并没有看到啊**(v1.6 streaming 显示不出)"
> 每条经验后都附了用户原话的引用,以及由此触发的 v1.x 修复。

---

## 一句话规则

> **Leader 拆任务 + 定 done 标准 + 真派 dev + 真派 tester,期间按规范每分钟给用户回报。三者产物不能混淆。**

---

## 用户原话(2026-07-02)— leader 必须记住的硬信号

### ①"为什么你不知道要用 progress 报告规范"

用户在等待 skill 真跑任务(35 分钟)过程中反复纠正 leader:
- "**为什么等40分钟那么久?**" —— leader 设了 2400s timeout,却没有告诉用户预计时长
- "**我并没有看到啊**(v1.6 streaming 显示不出)" —— leader 以为 v1.6 streaming 工作,但用户 chat session 根本看不到后台进程 stderr
- "**skill的过程反馈呢?我怎么看不到**" —— leader 没主动给用户报告
- "**我汇报任务id,不知道这个任务id的意义,不知道这个任务是在做什么,谁在做,做成什么样了,产出是什么**" —— leader 给技术 ID (t_xxx / status 码)毫无价值
- "**你的步骤汇报应该规范到skill中**" —— 直接要求**把报告格式写成 skill 规范**
- "**作为leader你至少每分钟都得汇报进度**" —— 直接要求**时间频率**

### ②"先修问题,然后再 tester,再继续"

用户对 leader 的发现路径要求:
- "**先把目前为止发现的问题都修了,修了之后交给tester审查没问题在继续s2**" —— leader 不能跳过修 bug 步骤

### ③"tester 的测试在哪里?有安排上吗?"

用户发现 leader 漏配了独立 tester:**这是被忽略的关键设计**:
- 任务 JSON 里的 `verifier` 是 dev-test 角色(在 worker 的 workspace 内审"代码好不好")
- 真正的"独立 tester"(到用户真实目录跑业务用例)需要 leader 另写一份 `task.tester-verify.json` 单独派
- **用户问"tester 在哪" = leader 漏了**

---

## 一、LEADER 视角的"进度汇报规范"(用户已要求规范化,写在这里)

### 何时必须报告

| 触发条件 | 必须多久报告一次 |
|---|---|
| 后台跑 swarm 真任务 | **每 60 秒一次**(用户原话"至少每分钟") |
| 前台跑(用户能看到 stream) | 等真变化再汇报 |
| 阶段切换(step / verifier / synth 切换)| **立刻报告,不等下一分钟** |
| 出现异常(blocked / 超时 / 真失败)| **立刻报告,带原因 + 是否要 leader 决策** |
| 真完成了某 step | **立刻报告带 artifact 证据**(文件路径、命令输出、测试结果) |

### 进度报告模板(8 段式,用户原话"不知道在做什么/谁在做/产出在哪"对应)

```
═══════════════════════════════════════════════════════════
📋 进度报告 — 任务 [一句话描述]
═══════════════════════════════════════════════════════════
1. 当前阶段       : <S1 / S2 / S3 / tester verify>
2. 这一步是什么   : <用大白话,谁做什么,产出什么,1-2 句话>
3. 谁在做         : <dev / tester / 哪个 profile,几个 worker>
4. 在做什么       : <worker 当前 status: thinking / writing / done / blocked>
5. 产出在哪       : <D:/project/path 下哪些文件 / 或 "还没落盘">
6. 距完成还多久   : <估计 N 分钟,基于过去 N 分钟节奏>
7. 卡没卡         : <正常 / 慢 / 已卡 N 分钟 / 已 blocked(原因:...)>
8. 下一步         : <leader 要做什么,用户要做什么>
═══════════════════════════════════════════════════════════
```

### ❌ 禁止的汇报格式(用户已多次反对)

- **禁止报技术 ID(因为用户看不懂)**:
  - ❌ `t_c8186911 的 verifier 状态变成 done`
  - ✅ **`S1 实现 finder 的 worker 现在完成,verifier 接管审查`**
- **禁止只说"在做"不说"产出"**:
  - ❌ `dev 还在跑`
  - ✅ `dev 已经写完 hermes_finder.py(670 行),tests/ 里的 test 还没运行`
- **禁止沉默**:leader 主动 poll + 主动 cat log 给用户(后台跑时用户看不到 stderr)
- **禁止让用户问"现在到哪了"**:leader 必须主动给,不要等用户问

### ✅ 好的汇报格式示例

```
📊 T+10 分钟报告
S1(写一个找 hermes 安装目录的小脚本):
| 项 | 状态 |
|---|---|
| 这一步是什么 | 2 个 dev profile 写 hermes_finder.py + 测试 |
| 谁在做 | dev profile 2 人 |
| 在做什么 | worker 1 done(代码写完),worker 2 running(写测试) |
| 产出在哪 | D:/HermesProject/hermes-config-tool/ 还空(代码在 workspace,没 sync 过去) |
| S1 verifier | todo 等 worker 2 完成 |
| 距 S1 完 | 估计 5-10 分钟 |
| 卡没卡 | 没卡,正常跑 |
```

---

## 二、三者责任矩阵

| 谁 | 该做的 | 不该做的 |
|---|---|---|
| **Leader** | 拆任务、写 task JSON skeleton、定义 done 标准、按规范每分钟报告、派 dev 真跑、**另写 task.tester-verify.json 派独立 tester**、按 tester 反馈决定是否继续下一步 | 写 `worker.body` 全文;自己跑 `swarm_drive run` 宣称"通过";只派 dev 不派 tester;静默等不报告 |
| **dev profile worker** | 接到 task 后**自己生成** worker.body;写实现 + 单元测试 | (worker 该做的事就是写代码) |
| **tester profile worker** | 跑 leader 给的 done 标准;看代码 + 跑真实业务路径;出 PASS/FAIL + evidence | 修代码;改 task JSON;替 dev 写 |

**底线**:leader **永远**不写 worker.body。这是 dev 的工作。

---

## 三、Leader 写 task JSON 的最小可用结构

✅ Leader 该写的字段(定义"做什么"):
- `task_id` / `title` / `description` / `tenant` / `created_by`
- `steps[].step_id` / `steps[].title` / `steps[].goal`(高层目标,1-3 句话)
- `steps[].workers[].profile` + `workers[].title`
- `steps[].verifier.profile` / `steps[].verifier.title`
- `steps[].synthesizer.profile` / `steps[].synthesizer.title`
- 顶层 `DONE_CRITERIA`(或 `SUCCESS_CRITERIA`):文件路径 / 命令 / 期望产出

❌ Leader 不该写(留给 dev):
- `steps[].workers[].body` —— 让 dev LLM 接到 task 后自己展开
- `steps[].workers[].skills`(通常 dev 也自己加)
- `steps[].goal` 不要写成"在 X 文件写 Y 函数实现 Z"(那是 dev 的活)

---

## 四、Leader 的工作流(本会话真实跑通过)

### 1. 探环境(必做,不跳过)
- `hermes profile list` —— 看本机有哪些 profile
- `which hermes` —— 看 hermes 装在哪
- `ls <用户指定的项目目录>` —— 看是否已存在

### 2. 拆任务 + 写 task JSON skeleton
- 见上文 "Leader 写 task JSON 的最小可用结构"
- 关键:不写 worker.body
- **另写一份 task.tester-verify.json**(见下文"独立 tester"节)

### 3. dry-run 验证(必做)
```bash
python scripts/swarm_drive.py run --task <你的 task.json> --dry-run
```
- 应该:无占位符 warning、profile 全部存在、计划展开

### 4. 真派 dev 真跑
```bash
python scripts/swarm_drive.py run --task <你的 task.json>
```
**Leader 自己不要"我跑一下确认 OK"**。

### 5. **每 60 秒报告**(用上面"汇报规范"模板)
后台跑时,leader 用 `process poll` + `tail log` 主动给用户报告。用户看不到后台进程的 stderr,leader 必须中转。

### 6. 等 verifier/synth 完成,把 dev 产物 sync 到 project_dir(本 skill v1.8 自动做)
- v1.8 自动 sync:drive run 末尾自动调 `_sync_step_artifacts_to_project_dir` 把 worker workspace 里的 .py/.md/.yaml 等 cp 到 `_LEADER_CONFIG.project_dir`
- leader 不需要手动 cp(之前会话手动 cp 是 v1.8 前的临时方案)

### 7. **另写 task.tester-verify.json 派独立 tester 真验收**(本会话用户显式问"tester 的测试在哪里"——这是关键步骤)
详见下文 §五。

### 8. tester 输出 PASS → 宣告"可交付"
FAIL → 让 dev 重跑(看 max_step_retries)+ leader 修任何 skill 自身问题,**不要 leader 自己改业务代码**(那是 dev 活)。

### 9. 验收通过才宣告"可交付"
"OK" 的最小条件:
- ✅ sanity_check 6/6
- ✅ regression_check 全过(本会话 v1.8 是 20 项)
- ✅ dev 真跑了 task,产物在 `_LEADER_CONFIG.project_dir` 下
- ✅ **独立 tester 真业务用例跑通**(不是 leader 自己跑通)
- ✅ 用户能看到进度("我看到 streaming 了"或"你的报告很清楚")

---

## 五、独立 tester 设计 — 用户问"tester 在哪"的答案

### 核心原则:**tester 是独立 task,不是 task JSON 里的 verifier**

- task JSON 里 `steps[].verifier` 是 **dev-test 角色**(在 worker 的 workspace 里审"代码好不好")
- 真正的"独立 tester"(到用户项目目录跑真实业务路径)需要 leader **另写一份** `task.tester-verify.json` 单独派

### task.tester-verify.json 模板(本会话用了)

```json
{
  "task_id": "T-tester-verify",
  "title": "tester 验收:验证 <任务> 真能用",
  "description": "由 tester profile 真去 <项目目录> 验证 dev 产出,反馈给 leader 决定是否可交付。",
  "tenant": "<任务>-verify",
  "created_by": "tester",
  "_LEADER_CONFIG": {
    "project_dir": "<dev 应该产出的真实目录>",
    "deliverables_expected": ["file1.py", "file2.py", "README.md"]
  },
  "steps": [{
    "step_id": "S-verify",
    "title": "tester 真验收 dev 产出",
    "goal": "独立到 <项目目录>,跑业务命令(import / class check / --check / pytest),出 PASS/FAIL。",
    "wait_max_runtime": 1800,
    "wait_poll_interval": 30,
    "workers": [
      { "profile": "tester", "title": "import + X 函数测试" },
      { "profile": "tester", "title": "class 完整性测试" },
      { "profile": "tester", "title": "X --check + README 检查" }
    ],
    "verifier":   { "profile": "tester", "title": "汇总 evidence,PASS/FAIL" },
    "synthesizer": { "profile": "default", "title": "tester 最终报告" }
  }]
}
```

**关键**:这里 worker body **不写**(留给 tester LLM 自己展开怎么验),跟 dev task 一样。

### ❌ 漏掉独立 tester 的代价

用户明确问"**tester 的测试在哪里?有安排上吗?**" —— 让我 leader 才发现:
- 我以为 verifier = tester
- 但 verifier 干的是"在 worker workspace 内部审"
- 用户期望"到用户项目目录真跑"

**所以 leader 拆 task 时必须有 2 份 JSON**:
1. task.<业务>.json —— 给 dev 真干活
2. task.tester-verify.json —— 给 tester 真验收集

---

## 六、Leader 派活时的常见并发陷阱(本会话踩过)

### 陷阱 A:attempts 重叠跑(token ×N 浪费)

**症状**:900s 超时 → drive 启动 attempt 2 → attempt 1 后续完成 → 报告说 attempt 1 done 但 drive 已在跑 attempt 2 → 出现 3 个 attempts 同时跑。

**根因**:`wait_for_step` 把 `archived` 视同 `done`(v1.7 修),但 900s 不够 verifier+synth 完成 → drive 看 wait 返回 5(timeout)→ 启新 attempt,但 attempt 1 后续仍在跑。

**v1.8 修复**(`_archive_previous_attempt_tasks`):启动新 attempt 前,先 archive 上一批板子任务,清掉 state.steps[step_id]。

### 陷阱 B:dev 写到 worker workspace,不写到用户目录

**症状**:dev worker 完成说 "done",但 `_LEADER_CONFIG.project_dir` 下没文件。S2 引用 `{{project_dir}}/hermes_finder.py` 找不到。

**根因**:hermes 给 dev 的 workspace 是 `kanban/workspaces/<task_id>/`,dev 默认写到那里,不写到用户给的路径。

**v1.8 修复**(`_sync_step_artifacts_to_project_dir`):drive run 末尾自动 cp worker workspace 里的文件到 `_LEADER_CONFIG.project_dir`。

**leader 之前必须手动 cp** 是 v1.8 前的做法,现在不需要了。

### 陷阱 C:`wait_max_runtime` 太小,verifier + synth 没时间跑

**症状**:900s 超时,但实际 worker 写代码 6 分钟 + verifier 审 5 分钟 + synth 整合 5 分钟 = 16 分钟。

**默认**:`swarm_drive.py` 默认 `wait_max_runtime=1800`(30 分钟),task.hermes-tool.json 之前我特意改 900 是不够的。

**v1.8 task.hermes-tool.json**: 3 个 step 都改 1800。

---

## 七、Leader 最容易犯的错(本会话真实发生)

| 错误 | 用户原话 / 触发 | 怎么改 |
|---|---|---|
| 自己写 `worker.body` | "**你不是 dev,你是 leader**" | 只写 `title`,body 留空让 dev 自己生成 |
| 自己跑 `swarm_drive run` 宣称"通过" | user 说该走真业务路径 | leader 派活,等 dev 真跑 |
| 自己改业务代码 | leader 自己改 D:/HermesProject/... 下的 .py 是反 leader | leader 只修 skill 自身代码(`scripts/*.py`) |
| 静默不报告 / 报技术 ID | "**我不知道任务 ID 的意义,不知道在做什么,产出在哪**" | 用本文件 §一 8 段式模板 |
| 没安排独立 tester | "**tester 在哪里?有安排上吗?**" | 另写 `task.tester-verify.json` |
| 等 40 分钟不告诉用户 | "**为什么要等那么久?**" | 跑前告知预计时长 + 走每分钟规范 |
| 给后台跑用户在 chat 看不到的 streaming | "**我并没有看到啊**" | leader 中转日志主动报告 |
| 跳过修 bug 直接跑下一步 | "**先把发现的问题修了再继续**" | 修 → tester PASS → 再下一步 |
| task JSON 详细到 dev 没法偷懒 | 你写细节 = 绑死实现 | `goal` 写"做什么",`DONE_CRITERIA` 写"做怎样",中间留给 dev |

---

## 八、引用

- skill 自身: `kanban-swarm-scheduler`(v1.8 含本会话所有 fix)
- 相关: `kanban-orchestrator`(orchestrator profile 视角) / `kanban-worker`(worker 视角)
- 同类替代: `multi-agent-scheduler`(SQLite 版 leader-dev-tester)
- 进度报告 8 段式也适用于其他 long-running skill(如 backup-vault / kanban-orchestration 跑真业务流程时)
