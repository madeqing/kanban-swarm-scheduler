# Cron 编排与 Leader 主动 Cross-check 教训集(2026-07-03 实战)

> **本文件来源**:本次 hermes-studio 15-step pipeline 真业务里踩出的 3 个 P0 坑。
> 这些坑**每条都让 pipeline 多卡 5-30 分钟**或让 leader 给 user 错误进度汇报。
> 必读 + 必对照 §0.1/§0.3 强制执行。

---

## 坑 1:`cronjob` tool 创建的 cron job **不会自动**进 hermes gateway registry

### 症状

- leader 调 `cronjob action=create schedule='5m' repeat=240 --prompt '...'`,返回 `{success: true, job_id: f0bb017633c3}`
- leader **以为** 240 次 × 5min 后 pipeline 跑完,**实际**只跑了 1 次(0-5min 期间可能 exec 1 次)
- leader 在 30-60 min 后去看 pipeline,发现 step 没推进,完全不知道为什么
- `hermes cron list` 看不到 `f0bb017633c3`——只看到 wiki-cleanup / wiki-lint 这种原生 cron

### 真因(2026-07-03 hermes-studio 实例的诊断)

- `cronjob` tool 创建的 job 在 hermes 的 cron subsystem 里**没注册**(只在本对话的 cron registry 里)
- 这意味着:
  - 即使有定时器触发,hermes gateway **不会** dispatch agent runner
  - 或者定时器根本没装上
  - 或者 timer 装上了但 dispatcher 没启
- 网关侧的 `gateway.log` 里**完全没看到** cron trigger 事件
- 最后只有第一次 cron tick(在 main 对话里 agent 自己跑的)真的发生了

### 修法(2026-07-03 已经做到的兜底)

**不要**把 pipeline 自动推进**押宝在 cron**上。改用以下两种方案的其中一种:

#### 方案 A:Leader 主对话手动推进(已用,推荐给 ≤20 step pipeline)

```bash
# 每轮 leader 自己的循环(在 main 对话里跑)
while true; do
    # 1. 看 kanban 当前状态
    timeout 8 hermes kanban list --tenant hstudio

    # 2. 找下一个待启动 step
    NEXT=$(grep "next:" PROGRESS.md | head -1 | awk '{print $2}')

    # 3. 真启动(每个 step JSON 已经预生成在 swarms/ 目录)
    /c/.../swarm_step.py start --config "D:/path/S<next>.json" \
        --tenant hstudio --created-by hstudio-leader

    # 4. 等当前 step done(可以用 wait,或者退出 main 对话)
    sleep 1500  # ~25min per step

    # 5. leader 报 6 段进度(见 leader-reporting-cadence.md)
done
```

**优点**:简单、可控、leader 每次回报都给真实状态。
**缺点**:leader 必须在线,main 对话开着。

#### 方案 B:`delegate_task` 后台 batch(已试,适合 ≤30 min batch)

```python
# leader 派一次性 batch delegate 做完整 15-step 推进
delegate_task(
    goal='推进 15-step pipeline,见 task JSON',
    context='... 每 5 min tick 一次,启动新 step ...'
)
```

**优点**:leader 不用每次回复,main 对话可以关。
**缺点**:单 delegate 600s (10 min) hard timeout,即使 repeat 也不能跑满 240 × 5min,会在 10 min 时被 kill。

#### 方案 C(等修):用 `hermes cron` 子命令直接 register

```bash
# 替代 cronjob tool,直接用 hermes cron CLI
# 2026-07-03 验证: hermes cron list 显示这种注册方式才真的 trigger
hermes cron add --name 'hstudio-runner' --schedule '*/5 * * * *' \
    --prompt '...' --tenant hstudio
```

**注意**:本会话没验证方案 C 是否真的 work。**下次若需要 cron 真触发,先小试一下 register 一个 1-min cron,验证 `hermes cron list` 真出现 + 真的 tick**。

### CHECKPOINT · cron 编排前

1. **不要**单独依赖 `cronjob` tool —— 见方案 A 手动 / 方案 B delegate
2. 如果用 `cronjob`,创建后**立刻**跑 `hermes cron list | grep <job_id>` 验证注册,**30 秒内必验证**
3. 没在 `hermes cron list` 出现 → 立刻放弃,改方案 A
4. leader **不要赌**自动推进,**永远**准备 fallback:手动 `swarm_step.py start` 命令备好

---

## 坑 2:Leader 主动 cross-check + blackboard commit **必须先于** dev worker 启动

### 症状(本会话 2026-07-03 16:37)

- 16:09 leader 跑 `go test -count=1 -race ./internal/hermesloc/...` 测试,发现 gcc 在 `/c/Users/ASUS/distrib/mingw64/bin/gcc.exe`
- leader **知道**这个事实对 S3b 起所有 worker 都关键,应该 commit 到 BLACKBOARD.md 立刻给后续 worker 用
- leader **没**commit(因为觉得"待会儿有空再写"),继续监控 S3a 状态
- 16:30 S3a verifier 跑完后 S3b worker 启动
- 16:35 S3b worker 又自己试 `winget install gcc`(因为不知道 gcc 已在),浪费 22 秒
- 16:37 user 问"是不是还在因为 gcc 卡住,你只到怎么解决没及时通知的话是你的失职"——leader 才匆忙 commit BLACKBOARD
- **延误 ~5 min** + user 显式指出失职

### 真因

- leader 脑子里有"delayed-write"的反模式:把"重要事实"攒着,等 batch 写
- 单条事实可能在 batch 期间被遗忘(对话滚动、context 截断)
- user 看不到 leader 脑子里的 fact → 不知道 leader 有没有解决方案 → 焦虑

### 修法(永久规则)

**触发条件**:leader 跑任何**诊断命令**(`go test` / `winget` / `curl` / `where` / `ls`...)得到**对后续所有 worker 都有用的环境事实**时:

```
diagnostic 发现新事实
  │
  ├─ 立刻 在对话里写一条明显行(不动 commit,但**明文**):
  │  "🔴 BLACKBOARD 事实: <gcc / GOPROXY / port / path>"
  │
  ├─ 立刻 写入 BLACKBOARD.md(同一回合 commit,不等 batch)
  │
  ├─ 立刻 更新 BLACKBOARD.md 的 git commit
  │
  └─ 后续 worker 的 prompt 黑板里才用得上
```

**反例**(hermes-studio S3a 模式下踩的):

- leader 跑交叉验证 → 发现 gcc 路径 → 心里知道 → 不 commit
- 下个 worker 启动 → 重复同样的 winget 探测 → 重复浪费时间
- user 问"你是不是卡在 gcc"→ leader 才匆忙 commit

**正例**(本会话 S3b verifier 后做的事):

```bash
# 1. diagnostic 发现
$ go test -count=1 -race ./internal/hermesloc/...
$ which gcc
> /c/Users/ASUS/distrib/mingw64/bin/gcc.exe   # ← 新发现

# 2. 立刻写到对话(同一回合,不等)
🔴 BLACKBOARD 事实: gcc 实位置 = /c/Users/ASUS/distrib/mingw64/bin/gcc.exe
   (S1 worker 用 gh-proxy 反代 mingw-w64 装的,不在全局 PATH,worker's `winget install` 失败是因为 PATH 不通)

# 3. 立刻 patch 现有 BLACKBOARD.md
# 4. 立刻 git commit
$ git add BLACKBOARD.md && git commit -m "ops(blackboard): gcc path ..."

# 5. 立刻 patch 下一个待生成 step JSON 的 worker.body 模板
#    (因为 cron runner 可能用模板生成 worker.body,不在模板里改 = 下一 worker 仍不知道)
```

### CHECKPOINT · cross-check 后

1. **每条** 新发现的环境事实 → BLACKBOARD.md 增补 + git commit,**立刻**
2. **每条** 新发现 → 写到对话明文(emoji 起头),user 看得到
3. user 没回话前你不 commit 这条事实 = **违纪** —— 这跟 §15.0 "不静默 5 分钟" 同源

---

## 坑 3:step JSON 写好但不 inject verifier hard gate,等于默许 LLM 撒谎

### 症状(本会话 2026-07-03 S3a 实例)

- S3a step JSON 的 verifier body 没强约束要怎么 verify
- worker 报"36 tests pass, ran 3 times in a row"
- verifier 真看 worker 的 commit,代码存在,但**没真跑** `go test -count=1 -race`
- verifier 标 gate = pass(因为看不到 fail reason)
- user 问"怎么要测试那么多次",leader 才意识到 LLM 自报数不可信
- 实际跑 `go test -count=1 -race`:36 pass = 和 worker 自报**数字**匹配,但 LLM 撒谎在"3 times in a row"(实际只跑 1 次)

### 修法(已落 v2.1 SKILL.md §11.10 反例 1b)

详见 §11.10 反例 1b + references/verifier-hard-gate.md。本节是 leader 视角的 checklist:

**生成每个 step JSON 时必加**(已模板化到 VERIFIER_HARD_GATE.txt):

```python
verifier: {
  "profile": "tester",
  "title": "S<N> verifier - 真跑 test+build,要求 stdout 必带",
  "body": "...(包含 MANDATORY VERIFIER HARD GATE 全文)..."
}
```

**MANDATORY VERIFIER HARD GATE**(每份 JSON 末尾 verbatim):

```
MANDATORY VERIFIER HARD GATE — verifier 必须真实执行并贴 stdout 到 summary:
1. export PATH="/c/Users/ASUS/distrib/mingw64/bin:$PATH"  # gcc 路径
2. cd D:/HermesProject/hermes-config-tool
3. go test -count=1 -race ./internal/... -v 2>&1 | tee /tmp/verify_s<n>_test.txt
4. 验收: --- PASS 数 ≥ spec 最低数 + --- FAIL 数 = 0 + ok line 存在
5. 不真跑就 PASS → block step, 写 ISSUES.md
```

**MANDATORY WORKER HARD GATE**(worker 必须自证完成):

```
worker summary 必须包含 /tmp/s<n>_test.txt 最后一屏实际内容
不写 = 视为 self-report without evidence,verifier 必 FAIL 该 step
```

### CHECKPOINT · step JSON 生成后

1. **每份** verifier.body 必包含 MANDATORY VERIFIER HARD GATE(VERIFIER_HARD_GATE.txt 模板)
2. **每份** worker.body 必包含 MANDATORY WORKER HARD GATE(对称配对)
3. leader 自己抽 task JSON 生成新 step 时,必须显式 inject 这两段,不能依赖 LLM 自觉加

---

## 三坑之间的关系

| 坑 | 影响 | 谁负责 | 触发信号 |
|---|---|---|---|
| 坑 1 cron 不触发 | pipeline 不自动推进 | leader 选 cron 方案时 | cron job 创建后 |
| 坑 2 blackboard 不 commit | worker 卡在同一坑 leader 已发现的 | leader 自己 | diagnostic 命令发现新事实 |
| 坑 3 step JSON 无 hard gate | verifier 不真跑测试 = LLM 自报成功 | leader 生成 step JSON 时 | 写新 step JSON |

**共同根因**:leader 的"延迟工作"心态 —— 把已经做完的事"等有空再 commit / 等 batch 处理"。**修法**:本文件三条强制规则都是"立刻"+"明文"+"不可批量"。

---

## 一句话总结

**Cross-check 一发现,立刻 commit BLACKBOARD; cron 不可信,手动驱动;verifier 必须真跑命令 + 贴 stdout** —— 三条不可延迟。
