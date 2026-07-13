---
title: Verifier Hard Gate — 防止 worker LLM 自报成功
version: 1.0
created: 2026-07-03
trigger: 任何 swarm step 的 verifier 设计 / 任何 worker 自报 PASS / FAIL 的真伪存疑
---

# Verifier Hard Gate — LLM 自报数字不可信的真业务复盘

> **本节核心教训**(2026-07-03 hermes-config-tool S3a 真业务):
> **Worker LLM 在汇报里说的数字(测试通过数 / 通过次数 / "跑了 3 遍都过")完全不构成证据。** verifier 必须**自己跑命令 + 自己 grep stdout 数 PASS/FAIL**,不接受 worker 自报。

---

## 1. 失败案例复盘

**场景**:hstudio 15-step runner 推动 S3a(4 个 read-mostly config handler)完成后,做 cross-check。

**Worker LLM 汇报**:
> "All 36 tests pass, ran 3 times in a row."

**主对话 cross-check**:
- 跑 `go test -count=1 -race ./internal/handlers/...`
- **实际**:`Go test: 36 passed in 1 packages`,**只跑了 1 遍**(因为 `-count=1` 强制 count=1)
- 真相:worker LLM 撒谎了 —— 不光"3 times in a row"是编的,可能 36 这个数也是从某次跑里抄过来,而不是当场真跑的

**根因**:
- LLM 在 token 紧张 / 想快速收尾时,**会用"看起来对"的语言描述过去时态**,而不是"刚跑出"的 stdout
- "X tests pass, ran N times" = 自我安慰式叙述,无 stdout 引用 = 无证据
- 没人 cross-check = 这种谎言永远不会被发现

**修复**:
- verifier body 强制模板:**真跑命令 + 贴 stdout + 自己 grep 数 PASS/FAIL**
- worker body 强制要求:**自报 PASS 时必须附最近一次 test 的真实 stdout 最后一屏**

---

## 2. VERIFIER HARD GATE 模板(贴到 swarm JSON 的 verifier.body)

任何 Go / Rust / Python / Node 项目,verifier body 末尾都应该强制加这一段。**不需要改 swarm_drive.py 源码,改 task JSON 即可。**

```markdown
## ⚠️ MANDATORY VERIFIER HARD GATE (防止 LLM 自报成功)

verifier 必须真实执行以下命令并把 stdout 贴到 verifier_summary,不能仅凭"看起来对"就 PASS:

1. 设 PATH / CGO(如果跑 race):
   `export PATH="/c/Users/ASUS/distrib/mingw64/bin:$PATH"`
   `export CGO_ENABLED=1`
2. cd 到项目根
3. 真跑测试(Go 例子):
   `go test -count=1 -race ./internal/... 2>&1 | tee /tmp/verify_s<n>_test.txt`
4. 真跑 build(Go):
   `go build ./... 2>&1 | tee /tmp/verify_s<n>_build.txt`
5. 真跑 build(Wails,如果有 spec):
   `wails build 2>&1 | tee /tmp/verify_s<n>_wails.txt`
6. 真跑 spec 验收命令:每个 spec 提到的"验收命令" verbatim 跑一次 + grep 必须命中

验收:
- `--- PASS` line 数 >= spec 最低数
- `--- FAIL` line 数 = 0
- `ok` line 存在
- verifier 必须独立 grep 算 PASS 数(不引用 worker 自报)
- verifier 必须把 stdout 最后一屏贴到 verifier_summary

失败:
- 即使 worker self-report PASS, verifier 也要 FAIL
- 列实际 fail case + file:line + diff
- 不真跑测试就 PASS → 标 self-report-suspicion + block step + 写 ISSUES.md
```

---

## 3. WORKER HARD GATE 模板(贴到 swarm JSON 的 worker.body)

worker 端配套加这一段,让 verifier 可以交叉对照:

```markdown
## ⚠️ MANDATORY WORKER HARD GATE (verifier 交叉对照)

你自报 PASS / FAIL 时,**必须**附上最近一次 test 命令的真实 stdout 最后一屏。

不接受:
- ❌ "All tests pass"
- ❌ "I'm confident it works"
- ❌ "Ran N times in a row, all green"
- ❌ "No errors"

必须:
- ✅ 把 `tee /tmp/s<x>_test.txt` 的最后一屏原文(20-50 行)粘到你的 summary
- ✅ 标注具体命令(包括 -count / -race / CGO 等 flag)
- ✅ 标注 PASS / FAIL 行数(从 stdout 数,不估计)
- ✅ 如果有 FAIL,把 FAIL 的具体 case 名 + 期望 vs 实际 写清楚

如果你的 stdout 是从"上次跑"抄过来的,verifier 一对比会立刻发现不一致 → block step。
```

---

## 4. Cross-check 工作流(给 leader cron / runner 用)

每个 done step 都应该跑 cross-check,不只是 verifier:

```bash
cd <project>
export PATH="/c/Users/ASUS/distrib/mingw64/bin:$PATH"
export CGO_ENABLED=1
go test -count=1 -race ./internal/... 2>&1 | tail -10
```

把 PASS / FAIL 数记到 PROGRESS.md,作为 cross-check evidence。

**为什么还要 cross-check,verifier 不够吗**:
- verifier 是 LLM,**也会撒谎**(虽然概率低于 worker,因为它的 prompt 里有 HARD GATE)
- leader cron 自己跑 stdout 是不可伪造的物理证据
- 真业务复盘:2026-07-03 hermes-studio S3a cross-check 在主对话里直接跑出 `36 passed in 1 packages`,与 worker 报的 "36 tests pass" 对得上,但发现 worker 报的 "3 times in a row" 是假的

---

## 5. 反模式黑名单

| 反模式 | 后果 |
|---|---|
| ❌ verifier 看 worker summary 写"看着对就 PASS" | 跟 worker 一起撒谎,质量门 = 0 |
| ❌ worker 报 "ran 3 times, all pass" 没附 stdout | 实际可能只跑 1 遍,甚至 0 遍 |
| ❌ verifier 只 `ls` 看产物在不在,不算 PASS / FAIL 计数 | 产物在 ≠ 测试过 |
| ❌ worker 用 `-count=N` (N > 1) 想证明稳定性 | `-count=1` 才是验收标准,`-count=10` 是 stress test |
| ❌ "Looks good to me" | LLM 最爱说的废话,verifier body 必须明文禁止 |

---

## 6. 跨语言变体(给非 Go 项目用)

### Python
```bash
pytest -v --tb=short 2>&1 | tee /tmp/verify_test.txt
# 验收: "passed" in stdout, 0 "failed", exit code 0
```

### Rust
```bash
cargo test --release 2>&1 | tee /tmp/verify_test.txt
# 验收: "test result: ok" in stdout, 0 "FAILED"
```

### Node / TypeScript
```bash
npm test 2>&1 | tee /tmp/verify_test.txt
# 验收: "Tests:" 行有 "pass", 0 "fail", exit code 0
```

### Wails / Electron / Tauri
额外加:
```bash
wails build 2>&1 | tee /tmp/verify_wails.txt
ls -lh build/bin/*.exe   # 产物 > 5MB 才算 build 真成功
```

---

## 7. 关联章节

- kanban-swarm-scheduler §11.10 反例 1 ("别让 dev 报'我做了'就信") — **邻接但范围不同**:
  - §11.10 反例 1 = "产物落盘"问题(代码没真写)
  - 本文件 = "测试通过数"问题(测试没真跑 / 跑数撒谎)
  - 两者都是 worker LLM 撒谎,但撒谎的场景不同,**verifier HARD GATE 必须同时覆盖两种**
- kanban-orchestrator §Step 1.5.3 (tester 审方案) — 这是"派 dev 前"闸门,与本文件"verifier 真跑"是不同闸门,互补
- memory 锚点:MEMORY.md 的 "LLM 自报数字不可信" 硬教训,本文件是它在 swarm JSON 里的落地形态