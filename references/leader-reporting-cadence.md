# Leader 汇报规范(Reporting Cadence)

> **何时生效**:你用本 skill 派 dev/tester 真跑长任务(`wait_max_runtime >= 300s` 或 ≥2 个 step)
> 时,leader 必须按此规范向 user 汇报,**否则 user 看不到进度,以为卡死**。
>
> **来源**:2026-07-02 真跑 task.hermes-tool.json 时,user 明确指定的标准
> —— "至少每分钟", "不要技术 ID", "说大白话"。

---

## 1. 汇报节奏

| 阶段 | 频率 |
|---|---|
| drive 启动后 | 第 0 分钟:骨架汇报(下面 §3) |
| 跑期间 | **每 60 秒一次**(user 原话:"至少每分钟") |
| 完成 / 失败 / 阻塞 | 立即汇报(不等 60s) |
| 收到 user 提问 | 立即汇报 |

**实现方式**:
- 后台跑 `python scripts/swarm_drive.py run --task ... > /tmp/swarm.log 2>&1` (用 `tee` 同
  时输出到 log)
- 每 60s leader 用 `tail /tmp/swarm.log` + `hermes kanban list --json` 拉状态
- 用规范模板组装 §3 的汇报

---

## 2. 汇报模板(规范 6 段)

leader 每次汇报按这个模板,**不写技术 ID**(user 原话),**说大白话**:

```
## 📊 [N 分钟报告] 任务:[任务名]

| 这一步是什么 | … |
| 谁在做 | dev profile / tester profile / … |
| 在做什么 | … |
| 产出在哪 | … |
| 卡没卡 | ✅ 没卡 / ⏸️ blocked / ❌ failed |
| 下一步 | … |
```

**举例**(好的):
```
## 📊 1 分钟报告 — S1 写 hermes_finder.py

| 这一步是什么 | 2 个 dev 同时写 find_hermes_root() 函数 |
| 谁在做 | dev profile 2 人 |
| 在做什么 | worker 2 写完测试,worker 1 还在写实现 |
| 产出在哪 | D:/HermesProject/hermes-config-tool/ 还没文件(LLM 在写) |
| 卡没卡 | ✅ 没卡 |
| 下一步 | 等 worker 1 done,verifier 启动审查 |
```

**反例**(坏的):
- "t_ee5f4373 = done, s = todo, attempt 1/3" ← user 看不到意义
- "JSONDecodeError raised at line 335" ← 技术细节不是 user 想要的
- 只贴 log tail 不解读 ← user 看不懂

---

## 3. 严禁 vs 必须

| ❌ 严禁 | ✅ 必须 |
|---|---|
| 堆技术 ID(t_xxx、step_id、attempt N) | 用任务名 + 步骤名 |
| 贴代码 diff / patch | 说"这个 bug 是什么 + 修在哪 |
| 说"我在想 / 让我看看" 超过 30s 不动手 | 立刻给结论 + 下一步动作 |
| 用 "?" 占位(如 "attempt ?, status ?") | 查 hermes kanban list 拿真实值 |
| 静默 5 分钟以上不汇报 | **每分钟必报**(user 原话) |
| 把工作留给 user 去做 | leader 自己先动手(代码可改,任务派下去) |

---

## 4. 阻塞场景的处理

| 阻塞类型 | leader 怎么做 |
|---|---|
| `worker blocked`(dev 真要 leader 决定) | 立即上报 user + 列出板子上 BLOCKED task ID + 给出恢复指令(`hermes kanban unblock/dispatch/complete`) |
| `token 套餐耗尽`(本轮真发生) | user 自己确认(leader **不要**去诊断根因),直接清 stale tasks 后重启 |
| `attempt 超时`(wait_max_runtime 内未完成) | leader 看 synth 实际是否 done,真 done 就手动接受(用 `_fill_final_metadata` 标 completed 跑 finalize) |
| `dev 代码不写到用户目标目录` | v1.8 已自动 sync;若是旧版,leader 自己 `cp worker_workspace/*.py project_dir/` |

---

## 5. 完成 / 失败的汇报

**全部 done** 时,leader 必须给一份**总报告**(8 段):
```
## 🏁 [任务名] 完成

### 1. 任务是什么
### 2. 跑了多久 / 几步
### 3. 真交付了什么(D:/ 目录下文件清单)
### 4. 真验过什么(test pass / hermes doctor)
### 5. standing goal(找 skill bug)找到了几个
### 6. skill 修了几版(regression / sanity 锁住)
### 7. 下一步给真用户怎么用
### 8. 看 state.json 路径(项目 workspace 下)
```

**失败** 时:
```
## ⚠️ [任务名] 失败

### 失败 step
### 失败原因(技术 + 大白话)
### 残留 task(需 archive)
### 怎么恢复(命令清单)
```

---

## 6. 与 leader-discipline.md 的关系

- `leader-discipline.md`:约束 **写什么** task JSON(不写 worker.body / 不修业务代码)
- `leader-reporting-cadence.md`(**本文**):约束 **怎么向 user 汇报**(每分钟 + 模板)

两者互补:一个管 task 设计,一个管沟通节奏。