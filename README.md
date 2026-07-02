# Kanban Swarm Scheduler — 5 分钟上手

> 把多个 `hermes kanban swarm` 串成一个**链式 step 流水线**。每步内部 fan-out workers → verifier → synthesizer,步骤间自动注入上一步产物。

详细文档见 [SKILL.md](./SKILL.md)。本文是**快速上手**。

---

## Quickstart(从全新环境开始)

```bash
cd "C:/Users/ASUS/AppData/Local/hermes/skills/devops/kanban-swarm-scheduler"

# 1. 30 秒验证本机能跑(6 步检查)
python scripts/sanity_check.py

# 2. 9 秒跑回归(15 项已修 bug 不会回归)
python scripts/regression_check.py

# 3. dry-run 看看 plan.json 里说啥(无副作用)
python scripts/swarm_drive.py run --task examples/<你想跑的场景>.json --dry-run

# 4. 真跑
python scripts/swarm_drive.py run --task examples/<你的 task>.json
```

---

## 6 个 example 场景(挑一个改)

| 文件 | 场景 | 适合你的需求是 |
|---|---|---|
| `task.simple.json` | 扫描代码安全问题(2 step:扫描→修复) | **第一次用就这个**,改 `target_dir` 就行 |
| `task.review.json` | 单 step 三视角审查同一份代码(扇出并行) | 想看 fan-out 效果,不想要 pipeline |
| `task.fix.json` | 单 step 修复(基于已有 issue 列表) | review 已经跑完,只想自动应用修复 |
| `task.valid.json` | 故意 30s 超时(测试中断恢复) | 想看 SIGINT/sync 行为 |
| `task.e2e.json` | 完整端到端 2-3 step 骨架 | 想看清楚完整流水线骨架 |
| `task.login.json` | 登录流程示例(领域参考) | 看你自己的领域怎么写 |
| **`task.hermes-tool.json`** ⭐ | **真实业务样板**:3 step 工具开发,dev 真去 D:/HermesProject/ 写代码,**leader 把产物 sync 到那里** | 当你想"用 skill 真开发一个工具"时参照这个 |

---

## 5 个常见错 + 处理

### ❌ ERROR: profile `dev` 未注册
```
hermes profile list         # 看本机有什么
# 把 task JSON 里的 profile 名改成你有的(比如 default/dev/tester)
```

### ❌ dry-run 一直报"占位模板"警告
task JSON 里 `target_dir = "/path/to/your/repo"` 这种是占位文字,**改成实际值**。

### ❌ drive 跑 Ctrl+C 后,status 永远显示 running
本来就该这样(本地 state 卡 running)。再跑一次 `swarm_drive.py run <同一 task>`,自动 sync 板子状态。

### ❌ worker 接到任务实际没跑 / 卡 todo 很久
- 检查 `hermes gateway start` 启了吗
- 检查 profile 对应的 backend 模型有 key 吗: `hermes doctor`

### ❌ 想改 worker body 但不知道传什么
worker body 里可以用 `{{your_var}}`,在 task JSON **顶层**加 `"your_var": "实际值"` 即可。dry-run 会自动检测没替换的 `{{}}`。

---

## 跟 SKILL.md 的关系

README 是 5 分钟版。SKILL.md 是完整版(命令参数 / 退出码 / 坑列表 / 配置文件 schema)。

**别花时间读 SKILL.md**,除非你遇到了 README 没覆盖的问题。
