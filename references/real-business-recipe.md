# 用真业务样板验证本 skill — recipes 与已知坑

> 本文件来自 2026-07-02 leader 真派 dev 真业务(task.hermes-tool.json → 开发 `hermes-config-tool`)后沉淀。
> 目的:让下一个想"用本 skill 真开发东西"或"想真验本 skill 是否可用"的 leader / agent 不用重头踩坑。

---

## 1. 为什么需要真业务样板(为什么 unit test 不够)

单元测试 / sanity_check / regression_check 都只验证**脚本层面**正确:
- Python import 通不通
- 占位符替换逻辑对不对
- 参数解析是否报错
- hermes 命令调用语法正不正确

它们**不验证**:
- dev profile worker 接到 task 后能不能真写出可运行代码
- verifier 角色真给"门禁 PASS"还是错判
- synth 真整合产物还是给拼接失败报告
- 产出的代码真去用户项目目录跑是否通过(150 tests 全过那种)
- 多 step 之间的依赖是不是真接通(引用上一步产物)

**只有真业务样板能发现**:`wait_for_step` 真的等到 synth done 吗?`stream_wait` 在 streaming + JSON 混合输出时 json.loads 会不会挂?attempts 重叠跑 token ×3 有没有发生?dev worker 写到 hermes workspace 还是真写到用户目录?这些**真业务跑才暴露**,regression 跑 100 遍都碰不到。

**结论**:任何"想确认本 skill 是否真能用"的会话,都需要跑一次真业务样板。`examples/task.hermes-tool.json` 就是这个样板。

---

## 2. 真业务样板的关键字段 — leader 写 task JSON 时该有的

`examples/task.hermes-tool.json`(leader discipline 版本,不要写 `worker.body`):

```json
{
  "task_id": "T-<项目>-<阶段>",
  "title": "<用户视角的项目名>: <一句话目标>",
  "description": "<真实业务背景,1-2 句话>",
  "tenant": "<短名,如 hermes-tool>",
  "created_by": "leader",
  "_LEADER_CONFIG": {
    "project_dir": "<绝对路径,例如 D:/HermesProject/hermes-config-tool>",
    "deliverables_expected": ["file1.py", "file2.py", "README.md"]
  },
  "max_step_retries": 2,
  "steps": [
    {
      "step_id": "S1-<动词>",
      "title": "Step 1: <做什么>",
      "goal": "<高层目标,1-3 句话,不要写实现细节>",
      "wait_max_runtime": 1800,
      "wait_poll_interval": 30,
      "DONE_CRITERIA": "<验收物:文件 + 命令 + 期望输出>",
      "workers": [
        { "profile": "dev", "title": "<具体做什么的 worker>" },
        { "profile": "dev", "title": "<另一个 worker,通常写测试或另一个 module>" }
      ],
      "verifier":   { "profile": "tester", "title": "..." },
      "synthesizer": { "profile": "default", "title": "..." }
    },
    ...S2, S3
  ]
}
```

**关键字段解释**(其他 example 都没全到位):
- `_LEADER_CONFIG.project_dir`(绝对路径)**必填** — v1.8 自动 sync 用,没填 dev 代码就到不了用户目录
- `_LEADER_CONFIG.deliverables_expected` — tester 验收时比对清单
- 每步 `DONE_CRITERIA` — leader 视角的"完成定义",dev / verifier / synth 都能读
- `wait_max_runtime: 1800`(不是 900)— verifier + synth 真要 15+ 分钟
- `wait_poll_interval: 30`(秒)— leader 主动 poll + 用户报告频率一致

---

## 3. 派真业务的 9 步流程(leader 视角)

```
1. 探环境       hermes profile list + ls <project_dir>
2. 写 task JSON  按上面 §2 模板(leader 不写 worker.body)
3. 写 tester JSON 另写一份 task.tester-verify.json(见 leader-discipline.md §五)
4. dry-run      python scripts/swarm_drive.py run --task <业务>.json --dry-run
                必须无占位符警告 + 无 profile 缺失警告
5. 跑前告知用户  预计时长(每个 step 大概 N 分钟)+ 跑中会按规范每分钟报告
6. 后台启动     python scripts/swarm_drive.py run --task <业务>.json 2>&1 | tee /tmp/log
7. 每分钟报告   按 leader-discipline.md §一 的 8 段式模板
                (不是技术 ID,是大白话:这一步是什么 / 谁在做 / 在做什么 / 产出在哪)
8. S2/S3 跨 step 依赖  drive 自动注入上一步 synth 产物到下一步 goal
9. S 全部完成后  派 task.tester-verify.json(独立 tester 真业务路径)
                PASS → 宣告可交付
                FAIL → 让 dev 重跑 / leader 修 skill 自身代码
```

---

## 4. 真业务跑中会暴露的本 skill 已知坑(v1.8.3 已全部修,记录给未来 leader 复查)

### 坑 A:900s 上限不够 verifier + synth 完成(陷阱 C)

**症状**:900s 超时报错,但 worker 写代码 6 分钟 + verifier 5 分钟 + synth 5 分钟 = 16 分钟。

**v1.8.3 已修**:task.hermes-tool.json 3 个 step 都改 1800。建议所有真业务 step 都用 1800。

### 坑 B:dev 写到 hermes workspace,不写到用户目录(陷阱 B)

**症状**:dev 报 "done",但 `_LEADER_CONFIG.project_dir` 下没文件。下一步引用 `{{project_dir}}/X.py` 找不到。

**v1.8 已修**:`_sync_step_artifacts_to_project_dir` 在 drive run 末尾自动 cp worker workspace 里的 .py/.md/.yaml 到 project_dir。

**leader 仍要做的**:跑完 drive 后**自己** `ls <project_dir>` 确认文件真到位,不要等 tester 报告失败才发现。

### 坑 C:attempts 重叠跑(token ×N 浪费)(陷阱 A)

**症状**:第一次 900s 超时 → drive 启动 attempt 2 → attempt 1 后续完成 → 3 个 attempts 同时跑。

**v1.8 已修**:`_archive_previous_attempt_tasks` 在 attempt += 1 前 archive 上一批任务。

### 坑 D:streaming wait + JSON 解析冲突

**症状**:S2 done 后 drive 报 `JSONDecodeError: Expecting value: line 1 column 2 (char 1)`。

**根因**:v1.6 streaming 把 `[swarm_step]` 进度行和末尾 JSON 输出混在 stdout,drive 直接 `json.loads(wait_result.stdout)` 失败。

**v1.8.2 已修**:drive 改成"从后往前找第一个以 `{` 开头的行作为 JSON 解析"。

### 坑 E:Windows GBK 解码异常

**症状**:`Exception in thread Thread-xxxx (_readerthread): UnicodeDecodeError: 'gbk' codec can't decode byte 0x86`。后台堆栈写满 log,主流程没影响。

**v1.8.1 已修**:所有 subprocess.run / Popen 加 `encoding="utf-8" errors="replace"`。

### 坑 F:synth blocked 卡死 wait

**症状**:synth 发完报告后被系统自动标 `blocked`(没真需要 leader 介入),v1.7 只处理 archived,wait 永远卡。

**v1.8.3 已修**:`synth_status in ("done", "archived", "blocked")` 全算完成。

---

## 5. 真业务跑通后的"可交付"判定标准

不要 leader 自己说"OK"。必须满足:

| 项 | 必须看到 | 不能只看 |
|---|---|---|
| sanity_check | 6/6 PASS | ❌ 只看 exit 0 |
| regression_check | 21/21 PASS(v1.8.3) | ❌ "大部分过" |
| 真业务 task 跑完 | dev 真写代码 + verifier PASS + synth 整合完成 | ❌ "看起来像跑了" |
| 产物在 project_dir | `ls <project_dir>` 真有 .py + README + tests | ❌ 看了 worker workspace 就以为齐了 |
| 独立 tester 验收 | task.tester-verify.json 跑完,PASS verdict | ❌ leader 自己跑通就宣称"OK" |
| 用户能看到进度 | "我看得到 streaming" 或 "你的报告很清楚" | ❌ "我已启动 drive" |
| 没新发现未修 bug | 跑中发现的 P0 都已 patch + 加回归测试 | ❌ "嗯先这样,后面再修" |

满足全部 7 项才能宣告"可交付"。

---

## 6. 跨 profile 注意

- `dev` / `tester` / `default` 是常见 profile 名,但**本机可能有别的**(如 `developer` / `qa` / `coordinator`)
- 真业务样板**必须先 `hermes profile list`** 确认存在的 profile 名
- task JSON 里 profile 名打错 → swarm 创建 task 后永远 ready,user 等 30 分钟才发现
- v1.1 起 dry-run 会预检 profile,这个 bug 已堵住入口
- 但**profile 是 dev 还是 worker**,有时**职能重叠**(都能写代码)。建议:写实现 → `dev`,写测试 / 跑业务 → `tester`,汇总整合 → `default` 或 `synth`

---

## 7. 真业务样板 vs 普通 example 的关键区别

| 维度 | 普通 example (task.simple.json 等) | 真业务样板 (task.hermes-tool.json) |
|---|---|---|
| worker body | 通常写满(因为 example 只想展示) | **留空,让 dev LLM 自己展开**(leader discipline) |
| `_LEADER_CONFIG.project_dir` | 不填 | **必填,绝对路径** |
| `wait_max_runtime` | 60 / 120(快) | 1800(真业务 15+ 分钟) |
| 跨 step 依赖 | 不依赖(每步独立) | step N 引用 step N-1 产物(动态注入) |
| 真 dev 真写代码 | 否(只验证脚本通路) | **是**(verifier 真报 PASS/FAIL) |
| 用户实际想要的文件 | 不会落盘 | 落到 project_dir,user 能用 |

下一个想"用本 skill 真开发东西"的 leader:复制 `examples/task.hermes-tool.json` → 改 `_LEADER_CONFIG.project_dir` 和 step goal → 按 §3 跑。

下一个想"测本 skill 是不是真稳"的 agent:**必须**派这个样板跑一次,只跑 sanity_check / regression_check 是验不出真坑的(见 §1)。

---

## 8. 引用

- skill 自身:`kanban-swarm-scheduler`(本文件所属)
- leader 纪律:`references/leader-discipline.md`(本文件配套,内容更聚焦 leader 视角)
- 实战样板:`examples/task.hermes-tool.json` + `examples/task.tester-verify.json`
- v1.8.3 changelog:见 SKILL.md 头部