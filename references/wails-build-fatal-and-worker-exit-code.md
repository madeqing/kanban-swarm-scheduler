# wails build 已知坑 + worker LLM 误判 + step JSON blackboard head 维护

> **本文件触发**:2026-07-03 hermes-studio 跑 S4-S5 pipeline 时发现 3 类实战坑,本文件承载给未来 wails + go 项目的 leader 用。

## 一、wails v2.10.1 cleanup FATAL bug(已知,exe 不受影响)

**症状**:`wails build` 在最后 cleanup 步骤报:
```
FATAL   remove D:\...\hermes-studio-res.syso: The system cannot find the file specified.
```

**真相**:
- 前面 5 个 phase 全部 `Done`(Generating bindings / Installing deps / Compiling frontend / Generating app assets / Compiling application)
- `build/bin/<name>.exe` **真的生成了**(10-11 MB)
- cleanup 步骤尝试删一个**本来就**没生成的 `*.syso` 文件 — wails 2.10.1 known bug
- 退出码非零但 exe 完好

**Leader 处置 SOP**(if-then):

1. **先** `ls -la build/bin/<name>.exe` 看产物真存在
2. **真存在** → 直接进下一步(`git add -A && commit`)
3. **不存在** → 大概率真有 build 失败,看 stderr 找其它线索
4. **报告**给 user 时**明确**说 "FATAL 是 wails 2.10.1 bug,exe 完整,可继续"

**反模式**(S4 worker LLM 踩过):看到 FATAL 就认定 build 失败,停在 `git add` 之前,既不 commit 也不 complete。**Leader 必须主动 `git status` 救场**,看是不是 staged 但没 commit。

## 二、worker LLM 看到非零退出码就慌(必看产物存在性)

**症状**:worker LLM 子进程跑 `wails build` → 看到 FATAL 退出码非零 →**不写 git commit 也不 hermes kanban complete** → 任务永远卡 `running` 或 `ready`。

**训练数据解释**:LLM 被训练成"exit code != 0 = 失败模式要汇报"但没训练成"看产物存在性再判断"。

**Leader 救场 SOP**(if-then 三段式):

1. **一线**:`ls build/bin/<name>.exe` + `git status`(看是否有 staged changes)
2. **决策**:
   - **exe 存在 + 已有 staged changes** → **替 worker commit + complete**:
     ```bash
     git commit -m 'feat(s<N>): <spec what worker did>'
     timeout 10 hermes kanban complete <worker_task_id> --metadata '{"worker":"done","commit":"<hash>","build":"<MB>"}'
     ```
   - **exe 不存在 + 真失败** → 派下一个 worker LLM 用 minimal spec 重试
   - **exe 存在 + 没 staged changes** → 替 worker 写产物 path 验证 + commit + complete
3. **续跑**:派 verifier 真跑 wails build reproduce — 验证 FATAL 是否再现(本会话 S5 没再现,S4 偶发,**flake 概率**)。

**预防**(写 step JSON 时的 hard gate):
```json
"verifier": {
  "body": "...wails build 2>&1 | tee /tmp/verify_s<n>_wails.txt\n...验收...: FATAL on `remove ...res.syso` 是 wails 2.10.1 known bug,忽略即可,看 exe 大小..."
}
```

## 三、delegate_task 派 LLM 抢 ready task 的实战有效写法

**症状**:`swarm_step.py start` 创建 task 后,gateway **不**自动 spawn worker LLM(实测 38 min 仍 ready,见 `swarm-step-vs-drive-misuse.md`)。Cron job 也**不**进 hermes cron list,双重失效。

**有效 fallback**:用 `delegate_task` **直接派** 一个 LLM,**显式告诉它**:"用 `hermes kanban claim <task_id>` 抢这个 task,然后按下面 worker body 跑完整流程"。

**实测有效**(S3d / S4 / S5 / S6 全部成功):

```python
delegate_task(
    goal=f'Claim and run kanban task {task_id} (status=ready, tenant=hstudio). <step 任务描述> ...',
    context='...详细 step body + HARD GATE...'
)
```

**关键要素**(写到 context 里):
1. `hermes kanban claim <task_id>` — 第一行命令
2. env export PATH / cd 到项目根
3. 写 BLACKBOARD.md 提示(避免 worker 再踩已知坑)
4. complete 时 `hermes kanban complete <task_id> --metadata '<json>'`
5. comment 时用 `hermes kanban comment <task_id> '...'`(注意:CLI 用 positional text,**不是** `--text` flag)

**与 §15.5 §6.3.1 决策表关系**:
- §15.5 / 决策表 C 选项 = "派 LLM claim" — 本文给出**完整可复制的 goal/context 模板**,把决策表 C 从"概念"升级到"可执行"
- 决策表 D 选项 = "手动 complete(产物已存在)" — 见本文 §二

## 四、step JSON blackboard head 维护(必备 pipeline 实践)

**症状**:生成了 15 份 `swarms/S<n>-*.json`,每份都有 `git HEAD = <commit_hash> + "<commit msg>"` 字段。但跑完每个 step 后,**没人更新**剩下 JSON 的 head 注 — S5 完了,S6-S10 的 head 还指向 S3c 的 `b80db0f`。

**后果**:未来 worker LLM 接到 S6-S10 task 时,看到 BLACKBOARD head 是 4 步前的 commit,会以为 codebase 还停在 106 tests/105 tests 状态,实际上已经是 121 tests + wails 11MB exe。**LLM 不会自己 git log 校对**(默认信 task JSON 里的 BLACKBOARD)。

**Leader fix SOP**(每个 step synth done 后,下一 step dispatch 前必跑):

```bash
cd <project>
# 1) 当前 head
HEAD=$(git log --oneline -1)

# 2) python 批量替换
python -c "
import json, glob
new_head = f'$HEAD (S1-S<current> fully done; <PASS count> PASS / 0 FAIL with -count=1 -race)'
for f in glob.glob('swarms/S*.json'):
    d = json.load(open(f, encoding='utf-8'))
    body = d['workers'][0].get('body', '')
    body = body.replace(
        'git HEAD = \`<old commit>\` (S3c complete; 106 PASS / 0 FAIL with -count=1 -race)',
        f'git HEAD = \`$HEAD\` (clean tree; <all step 状态>)'
    )
    d['workers'][0]['body'] = body
    json.dump(d, open(f, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
"

# 3) commit
git add -A && git commit -m "ops(kanban): refresh step JSON blackboard heads (<old> → $HEAD)"
```

**配套 doc**:在 `PROGRESS.md` 也加一句"step JSON 自动维护黑板 head(每次 synth done 后跑)",省得以后忘。

## 五、worker LLM 工具预算 panic 后的产物恢复 — 报告 vs 真实状态分裂(S6 真业务)

> **本节触发**:2026-07-03 hermes-studio S6 worker LLM(deleg_46358be9)工具预算用尽后 panic,产出一份"自我报告":
>
> ```
> ⚠️ File-mutation verifier: 2 file(s) were NOT modified this turn despite any wording above
>   • app.go — Failed to read file: `D:\d\HermesProject\hermes-config-tool\app.go`
>     (MSYS 路径格式错误 `/d/...`)
>   • ProfilesView.tsx — old_string and new_string are identical
> ```
>
> 我作为 leader **差点**就信了 + 派 LLM 重做。但实际上:所有文件都在 tree,git status 显示 staged,worker 这一轮实际已经把 S6 写完。
>
> 跟 §11.10 反例 1b("测试 PASS 零证据")+ §一("worker FATAL panic")并列的**第三个 panic 模式**:**worker LLM 在 tool-budget 用尽时报"patch 失败"+ 真实代码 in-tree 之间的分裂**。

### 诊断 3 件套(不信 LLM 自报,只看 git/tree 真实状态)

```bash
# 1. 看 git 实际状态(commit? staged? modified? untracked?)
git status
git log --oneline -3

# 2. 看 worker 报告里说"失败"的文件实际大小/行数
ls -la <file>
wc -l <file>

# 3. 看 worker 报告里声称"成功"的功能是否真存在
grep <signature> <file>
```

### 反模式 vs 真相

| LLM panic 报的内容 | Leader 第一反应 ❌ | Leader 看 git 后 ✅ |
|---|---|---|
| "Failed to read file: `D:\d\...`" | "worker 没写,派 LLM 重做" | 文件大 + 实际在 tree + git staged = worker 已写,只是 panic 时 patch 工具的 path 报错了 |
| "old_string and new_string are identical" | "worker 没改" | `wc -l` 显示 181→427 行 = 大改;report 是 panic 时刻的二次校验产物 |
| "executing tools fail" | "整个 task 重派" | `git diff HEAD~1` 看 staged changes 决定 commit + complete |

### Leader 救场 SOP(if-then 三段式)

```
worker LLM 报告 panic / 工具失败 / 报错
    │
    ├─ [1] 看 git status + wc -l 修改文件
    │     ├─ git tree 有真实改动 + 内容已扩 → worker panic 但代码落了
    │     ├─ git tree 干净 + git log -1 没新 commit → worker 真没动
    │     └─ 只 staged 不 commit → worker 写到一半 timeout(同 §一 S4 case)
    │
    ├─ [2] 决策(看 [1] 哪条)
    │     ├─ 真没动 → 派 LLM 重做(用更小 spec)
    │     ├─ 已 staged 未 commit → 替 worker commit,然后 manual complete
    │     └─ 已 commit + git tree 干净 → LLM 报告 panic 但真实成功 → manual complete 即可
    │
    └─ [3] 收尾
          ├─ `hermes kanban complete <task_id> --metadata '{...}'` (manual complete)
          ├─ `hermes kanban comment <task_id> "<解释 LLM panic + leader 接手 commit>"`
          └─ 看是否需要 reset --soft 重做 commit 成正确格式的 feat(s<N>) commit
```

### reset --soft 拆分 commit 实战

如果 worker 的 commit message 不对(比如 panic 时合到 leader 的"PAUSE" commit 里),用 reset --soft 分裂:

```bash
cd <project>
# 1) 找到 worker 应该基于的 commit(通常是上个 step done 的 HEAD)
git log --oneline -5
# 你会看到类似:
#   1e61488 ops(kanban): PAUSE — ...   ← worker 代码被合到这里
#   d3cae69 feat(s5): wails-bind ...    ← 真基准

# 2) soft reset 到 S5 基准(代码仍 staged,只撤销 commit)
git reset --soft d3cae69

# 3) 看 staged 内容
git status
# 你会看到 worker 的所有改动 + leader 的修复合在一起

# 4) 重新 commit 成正确格式
git commit -m "feat(s6): profiles view with config.yaml + SOUL.md editor + audit

(详细 commit message + bullet 列表)"
```

**关键**:`--soft`(不是 `--hard`)保留工作树改动,只重置 HEAD 引用。

### 跟 §11.10 反例 1b + §一的关系

| 反模式 | 表现形式 | 救场 |
|---|---|---|
| **§11.10 反例 1b** | "X tests pass, ran N times in a row" 但实际只跑 1 遍 / 抄 stdout | 看真实 `tee /tmp/...` 数 --- PASS 真实 count |
| **§一 wails cleanup FATAL** | `FATAL remove ...res.syso` 但 exe 在 | 看 `ls -la build/bin/*.exe` |
| **§五 panic 报告 vs 真实** | "Failed to read file" / "old_string == new_string" 但文件 in tree | 看 `git status` + `wc -l` |

**共同教训**:**LLM 在 token 用尽时是 polling report 不可信**(可能 panic 前产物已落盘),leader 必须 git status 救场。

---

## 六、user 主动 pause/resume 协议(本会话首次明确)

> **本节触发**:2026-07-03 用户原话 `"暂停任务,token套餐即将耗尽,8点后自动继续"`。leader 必须处理的 *3 类信号*:
> 1. user 主动 pause(背景运行别再 dispatch)
> 2. user 主动 resume("额度恢复了,继续")
> 3. user 主动改约束("额度只剩 N 分钟,缩小范围")
>
> 跟 cronrunner / worker panic / step done 都不同,**user pause 是 highest priority halt signal**,honor 之后才能继续。

### pause 协议(leader 收到"暂停"立刻做)

```bash
# 1. 立刻停手:不再 dispatch 新 delegate_task / swarm_step
#    ⚠ 不要 sleep 60s 等下个 tick, 直接停

# 2. 锁状态到 PROGRESS.md(防止 resume 时遗忘)
cat >> PROGRESS.md <<EOF

## PAUSE NOTE (<date> <time>)

User: "<user 原话>"

Action taken:
- Stop all delegation / dispatching
- Lock state below
- Do NOT dispatch S<X> verifier/synth or S<Y>-S<Z>
- Resume: main conversation at <预计时间> picks up
   step S<X> worker LLM (if still running) and continues chain

## Step status (lock here)

| Step | State | Commit | Notes |
| ...(从 git log --oneline 拿最新表)|
EOF

git add -A && git commit -m "ops(kanban): PAUSE — <reason>, resume <time>. Lock state in PROGRESS.md"

# 3. 不动 in-flight task:
#    - worker LLM delegate 如果还在跑(background:true),让它继续
#    - 不要 archive / 不要 hermes kanban dispatch 强改
#    - 完毕
```

### resume 协议(leader 收到"继续")

```bash
# 1. 读 PROGRESS.md 锁定段(知道哪步 in-flight)
cat PROGRESS.md | head -80  # PAUSE NOTE + Step status table

# 2. 真测当前 task 状态(用诊断 3 件套)
git status
git log --oneline -5
timeout 8 hermes kanban list --tenant <tenant>

# 3] 决策(in-flight task 怎么算)
#    - worker 已 commit 完 + done → 接 verifier
#    - worker panic 报告但 tree 有真实改动 → leader 接手(§五 SOP)
#    - worker 卡 ready(没启动) → 派 delegate_task claim + 跑 spec

# 4. 链式继续(synth done → 派 verifier / dispatch next step)
```

### 反模式(本会话第一轮 pause 没做好)

- ❌ "pause 了但没 commit PROGRESS" → resume 时不知道哪步 in-flight,瞎找
- ❌ "pause 了但 worker LLM 还在 background 跑" → resume 时跟 background 结果打架
- ❌ "pause 后又 dispatch 新 step" → user pause 是 halt,不是 defer
- ❌ "resume 时不读 PROGRESS" → 重复第一步工作

---

## 七、cherry-pick 进 v2.4 的建议(已落地 · 2026-07-03 S6-S7)

下次 `kanban-swarm-scheduler` 升级时,本文件 7 段都进 SKILL.md:
- § 15.5.1 决策表加 D 选项 "exe exists → leader commit + complete 救场"(覆盖反模式 1)
- § 6.3.3 加 "wails build cleanup FATAL" 已知 bug + exe 验证 SOP
- § 15.5.2 (新加) "worker LLM panic 报告 vs 真实状态分裂" — §11.10 反例 1b + §一并列第 3 个 panic 模式
- § 15.6 (新加) "step JSON blackboard head 维护" + dispatcher Python one-liner
- § 15.7 (新加) "user 主动 pause/resume 协议" — PROGRESS.md lock template + 诊断 3 件套 + 链式继续
- `references/wails-build-fatal-and-worker-exit-code.md` 5→7 段

短期:**先用本 reference 文件**,SKILL.md 等下个会话 cherry-pick。

## 八、wails bind 字段名错位 (snake_case vs PascalCase) — worker LLM 高频踩

> **本节触发**:S7 worker LLM (deleg_a91340b9) 写 CronView.tsx 时,误把 `CronJob.ID/Schedule/Prompt/Enabled` 写成 PascalCase;但 wails 实际生成的是 `id/schedule/command/enabled`(snake_case,来自 Go 的 `json:"..."` tag)。**wails build 第一次跑就报类型错**(编译前 TS 检查),leader 接手改完。

### 规则(wails v2 + Go struct tag 决定 TS 字段名)

| Go struct tag | TypeScript 字段名 | 例 |
|---|---|---|
| `json:"foo_bar"` | `foo_bar`(snake_case) | `CronJob.id/schedule/command/enabled` |
| `json:"-"` | **PascalCase 保留**原字段名 | `Plugin.Name/Enabled/HasManifest` |
| 无 tag | PascalCase 保留 | `Plugin.Manifest/Version/Description` |
| `yaml:"-"` | PascalCase 保留 | 同上 |

**怎么看实际生成**:直接 `cat frontend/wailsjs/go/models.ts | grep -A 20 "class CronJob"`,**wails 生成的字段名 = 真字段名**,**不要猜**。

### Worker 写 view 前的必查 3 步(避免 TS 编译失败)

```bash
# 1. 查 wails 真生成的字段名
grep -B 1 -A 15 "class <StructName>" frontend/wailsjs/go/models.ts

# 2. 查 Go struct 的 tag 推断
grep -B 1 -A 20 "type <StructName> struct" internal/handlers/<file>.go

# 3. 把生成的字段名(不要从 Go struct 字段名)写到 view 里
```

### 反模式(本会话 S7 worker 踩过 2 次)

- ❌ **直接按 Go struct 字段名写** → TS 编译报 `Property 'X' does not exist on type 'Y'`
- ❌ **按习惯(PascalCase)写** → 同上,Go struct 没 tag 时 PascalCase 是对的,但有 `json:"x"` tag 时是 snake_case
- ✅ **写 view 前 `cat models.ts` 一次**,5 秒避免 5 分钟 debug

### Leader 救场 SOP(wails build 报 TS 错)

```bash
# 1. 看完整错(不只 first error,有时 cascade)
wails build 2>&1 | tee /tmp/wails_err.txt | tail -20

# 2. 几乎一定是字段名错位
grep "error TS" /tmp/wails_err.txt | head -5

# 3. 直接 grep models.ts 看真字段
grep -A 15 "class <StructName>" frontend/wailsjs/go/models.ts

# 4. 在 view 里 sed 替换
sed -i 's/\.ID\b/.id/g; s/\.Schedule\b/.schedule/g; s/\.Command\b/.command/g; s/\.Enabled\b/.enabled/g' frontend/src/views/<View>.tsx

# 5. wails build 复跑,应该过
wails build 2>&1 | tail -5
```

## 九、wails view 必须 `export default` — App.tsx 是 default-import

> **本节触发**:S7 我 (leader) 接手写的 CronView + PluginsView 第一次 wails build 报 `Module has no default export`,根因 = wails-react-ts 模板的 App.tsx 用 `import CronView from './views/CronView'`(default import),但新 view 习惯用 `export function CronView()`(named export only)。**worker LLM 写的 McpView 加了 `export default McpView` 所以没踩**,我接续时漏了这个。

### 规则

```tsx
// ✅ 模板要求
export function McpView() { ... }
export default McpView;  // ← 必须有,App.tsx 这么 import
//                      import McpView from './views/McpView';

// ❌ 漏 default
export function McpView() { ... }
// App.tsx 报: Module '"./views/McpView"' has no default export
```

### Worker 写 view 的 SOP(加 default export)

```bash
# 写完 view 后,grep 验:
grep -nE '^export' frontend/src/views/<View>.tsx
# 应该看到 2 行:
#   export function <View>() { ... }
#   export default <View>;
```

### Leader 救场

```bash
# 给漏 default 的 view 一次性补
for f in frontend/src/views/*.tsx; do
  if grep -q "^export function " "$f" && ! grep -q "^export default " "$f"; then
    funcname=$(grep -oP "(?<=^export function )\w+" "$f" | head -1)
    echo "" >> "$f"
    echo "export default $funcname;" >> "$f"
    echo "fixed: $f"
  fi
done
```

## 十、Leader 接手写 view 的快速复制模板 — McpView 是 reference impl

> **本节触发**:S7 worker LLM 写完 McpView + 8 个 app.go wrapper 后工具预算 panic,剩 CronView + PluginsView 没写。leader 接手时沿用 McpView 模板最快。

### McpView 3 个核心 pattern(可复制)

1. **state machine**:`type ListState = { status: 'idle' | 'loading' | 'err' | 'ok', ... }` — 区分 idle/loading/err/ok 4 态,避免 null check
2. **busy set**:`type BusySet = Record<string, boolean>` — 防 race condition 的 in-flight 锁
3. **optimistic UI + rollback**:toggle 时先 flip 本地 row → 调 binding → 失败时 roll back

### 写新 view 的 5 步

1. `cp frontend/src/views/McpView.tsx frontend/src/views/<NewView>.tsx`
2. 改 import(LIST/SAVE/DELETE binding 替换)
3. 改 type(从 `McpServer` 改到 `<NewType>`)
4. 改 list/toggle 逻辑为对应操作
5. 加 `export default`

### 反模式

- ❌ **从 0 写 view** → 30+ min,**复制 McpView 改 5 min 完成**
- ❌ **不读 McpView 直接照 spec 写** → 漏 default export / 漏 busy set / 漏 optimistic rollback

## 十一、S6 类型的"写完缺 backup call"型 bug — verifier 必抓的硬约束

> **本节触发**:S6 worker LLM (deleg_46358be9) 写完 `SaveProfileSOUL` 主体逻辑,但**没**调 `hermesloc.Backup(soulPath)` — verifier 必抓的硬约束("ls ~/.hermes/backups/profiles/SOUL.md.*.bak 必须非空")。leader 接手修。

### 这类 bug 的 pattern

worker LLM 写一个新 save handler 时,**只写主要逻辑**(写文件 + audit log),**漏**配套的:
- 备份 (`hermesloc.Backup(path)`)
- 原子写(`writeBytesAtomic` / `hermesloc.WriteAtomic` / `WriteJSONAtomic`)
- audit log(`audit("module", "action", "target")`)

**根因**:LLM 习惯"功能性写完就完",**不查 SPEC 里的硬约束清单**。

### 写 step JSON 时 spec 必带的"硬约束清单"

```json
{
  "verifier": {
    "body": "VERIFIER HARD GATE:\n1. grep '<backup func call>' internal/handlers/<file>.go\n2. **端到端测试**: 写 isolated HERMES_HOME tmpdir, 调 save 2 次, 验证 .bak 文件数 = 2\n3. tail ~/.hermes/studio.log 含 module=.../action=...\n4. 失败 → block needs_input"
  }
}
```

### Leader 接手修这类 bug 的快速验证脚本

```bash
# 1. 找该 save handler
grep -A 20 "func Save<Name>" internal/handlers/<file>.go

# 2. 看 backup 是否被调
grep "hermesloc.Backup" <handler>.go

# 3. 没调 → 手动加在 writeAtomic 之前
#    if _, berr := hermesloc.Backup(path); berr != nil { log.Printf("backup %s: %v", path, berr) }

# 4. isolated test(tmpdir)
cat > /tmp/verify.go <<'EOF'
//go:build ignore
package main
// ... write body
EOF
go run /tmp/verify.go
# 应该看到 2 个 .bak 文件
```

## 十二、worker LLM panic 频率(2026-07-03 hermes-studio 实测,v0.1.0 完整 15 step 后)

| Step | panic 模式 | 救场方式 | 时间 |
|---|---|---|---|
| S4 | 工具预算停在 `git add`,不 commit | leader `git status` + 帮 commit | 5 min |
| S6 | panic 报"patch fail"+"old==new",实际全 in tree | leader `git log` 看 + 修真 bug(SaveProfileSOUL 漏 `hermesloc.Backup` call)+ `git reset --soft` 重做干净 feat(s6) commit | 8 min |
| S7 | panic 停在 CronView 之前(50 calls 用完) | leader 接手写 Cron + Plugins + 修真字段名(snake_case vs PascalCase)+ 加 `export default` + commit | 10 min |
| S8a | worker 写完 `UpdateSkillFrontmatter` handler + 4 test,但 SkillsView 完整前端没动 | leader 沿用 McpView 模板写 SkillsView(frontmatter form + body tab + 60s Ctrl+Z 撤销)+ commit | 6 min |
| S8c | worker 写完 WikiView 707 行 + 3 wrapper,但 wails build 因 TS union type narrow fail | leader 修 `else` → `else if (page.status === 'ok')` + wails build 干净 + commit | 4 min |
| S9 | worker 写完 4 view (Platforms 197 + Models 268 + Auth 303 + Kanban 256 = 1024 行) + 8 wrapper + wails build 干净 (9.638s),但 panic 在 commit step 之前 | leader 帮 commit `feat(s9): 4 final views` + manual complete worker task | 3 min |

**观察**:
- worker LLM 工具预算典型 **~50 API calls**,超过就高概率 panic
- panic 时常声称"patch fail",文件其实 **已经 in tree**(只是没 commit / 没 complete)
- panic 模式演进:**早期是"完全不动"(S4)→ 中期是"后端写完前端漏"(S7/S8a)→ 后期是"全写完 + build 干净 + 只缺 commit"(S9)**,反映 worker LLM 工具预算压力逐步缓解
- **leader 救场 = 标准操作,不是异常情况**;**6 次 panic 全部 leader 5-10 min 接手 commit**,不是重派

**预防**:
- step JSON spec 写小一点(单 view 而不是 3-4 view)
- worker body 末尾加 "如超 30 min / 50 calls, commit + complete 立即, 不要继续" 提示
- 给 worker 配更窄 spec(如 "S7a: McpView only" → "S7b: CronView only" → "S7c: PluginsView only")
- **leader 提早准备 fallback**:spec 末尾必贴 **MANDATORY WORKER HARD GATE** + leader 接手触发条件("你已经 commit + wails build 干净 → leader manual complete")

**leader 必看**:S6 / S7 / S8a / S8c / S9 都验过,**worker panic ≠ 任务失败**。第一反应不是"重派 LLM",而是"git status 救场"。**v0.1.0 8 次 panic 里有 6 次是 leader 接手 commit**,反映 multi-agent pipeline 中 leader 接续是常态设计,而非异常分支。

---

## 十三、TypeScript union type narrow bug(S8c 实战 · 2026-07-03) — v2.5 新加

**症状**:worker 写完 700+ 行 view(典型如 WikiView 双 tab + 树状 + 自写 [[link]] parser),`wails build` 5 phases 全 fail `exit status 2`,worker LLM 卡 wails build 重试 5-11 min 不前进。

**根因**:React `useState` 用 discriminated union(如 `type PageState = {status:'idle'} | {status:'loading'} | {status:'err';err:string} | {status:'ok';body:string}`),`if/else` 链里 `else` 兜底分支**没**显式 narrow 成 `{status:'ok'}`,访问 `page.body` 触发 TS2339 `Property 'body' does not exist on type ...`。

**S8c WikiView.tsx L578 真 bug 模式**:

```tsx
if (page.status === 'loading') {
  body = <div>(loading…)</div>;
} else if (page.status === 'err') {
  body = <div>{page.err}</div>;
} else {                                  // ❌ TS 不知道 page 是 'ok'
  const blocks = parseMarkdown(page.body); // ❌ TS2339 报 page.body 不存在
  body = <div className="wiki-rendered">...</div>;
}
```

**一行修**:

```tsx
} else if (page.status === 'ok') {       // ✅ 显式 narrow
  const blocks = parseMarkdown(page.body);
  ...
}
```

**leader 救场 SOP**(S8c 11 min 卡 wails build 时执行):
1. `tail -5 /tmp/sX_wails.txt` → `grep "error TS" /tmp/sX_wails.txt` 拿 file:line
2. `read_file` 看 5-10 行上下文
3. `patch` 加 `if (... === 'ok')` narrow(或 `as` cast / optional chaining)
4. `wails build` 第二次(典型 6-11s 干净)
5. **leader 接手 commit + complete worker task**

**预防**(写入 step JSON 的 worker.body 末尾):
- view 用了 union type state 必显式 narrow
- 写 worker prompt 末尾加"超过 30 min 没 wails build 干净 = leader 救场模式"

**未来同类项目**:TypeScript React 项目**最高频**的 wails build fail,verifier hard gate 应包含 `grep -nE "else \{[^}]*\\." frontend/src/views/*.tsx` 兜底抽查。

## 十四、`swarm_step.py start` 漏 dispatch verifier task 模式(S8a/S8b/S8c 实战 · 2026-07-03) — v2.5 新加

**症状**:`python scripts/swarm_step.py start --config swarms/SX-*.json` 创建 4 个 kanban task(root + worker + verifier + synth)成功,但 `kanban list` 显示只有 root + worker 2 个,todo 状态,**verifier 和 synth 没创建**。

**根因**:`swarm_step.py start` v2.3 实现只保证 root + workers 创建(看 `lib_swarm.py::create_swarm` 源码),**verifier 和 synth** 这 2 个 task 是 v2.3 假设"future dev will dispatch" 状态。**真业务 S8a/S8b/S8c 连续 3 step 全踩中**。

**leader 救场 SOP**(实测,3 次用同一条):
1. 派 verifier LLM 时,**显式在 prompt 里说**:
   > "找 verifier task ID: 先 `timeout 8 hermes kanban list --tenant hstudio | grep -E "tester.*S8"`; 如果没找到(被 S8a 同 pattern 漏 dispatch), 走 dispatch fallback: `hermes kanban task add` 自起 verifier task,assignee=tester, parents=[<root_id>], tenant=hstudio"
2. verifier LLM 自己起 verifier task + claim + 跑 + complete
3. 同理派 synth LLM(它通常自己 claim t_19f1da7f 这种 ready task,不存在就 fall through)

**为什么 v2.5 升级**:
- v2.3 写了 `swarm_step.py start` vs `swarm_drive.py run` 误用陷阱,但**没写** "即使正确用 start,verifier/synth 也不自动 dispatch"
- 真业务连续 3 step 全踩,leader 必须给后续 step JSON 加 fallback 协议

**预防**(写入未来 step JSON):
- verifier LLM 必带 "找 verifier task,fallback 自己 create"
- synth LLM 必带 "找 synth task,fallback 自己 claim ready t_xxx"

---

## 十五、v0.1.0 SHIPPED 终态参考值(2026-07-03 hermes-config-tool · tag v0.1.0) — v2.6 新加

> **本节是 future hstudio 工作的"已知良好终态"参考值**。任何 v0.1.x 阶段工作的起点都从这组数字开始验证。

### 关键数字(commit `3388947`,tag `v0.1.0` annotated)

| 维度 | 值 | 验证命令 |
|---|---|---|
| view 数 | 12 (Auth/Config/Cron/Kanban/Mcp/Memory/Models/Platforms/Plugins/Profiles/Skills/Wiki) | `ls frontend/src/views/*.tsx \| wc -l` |
| wails wrapper 数 | 40 (S5=12 + S6=3 + S7=8 + S8a=3 + S8b=2 + S8c=3 + S9=8) | `grep -c '^func (a \*App)' app.go` |
| App.d.ts 反射 method 数 | 40 (wails 自动生成) | `grep -c '^export function' frontend/wailsjs/go/main/App.d.ts` |
| tests | 138 PASS / 0 FAIL (handlers 125 + hermesloc 13),`go test -count=1 -race ./internal/...` | — |
| exe 大小 | 11.4 MB PE32+ Windows GUI | `ls -la build/bin/hermes-studio.exe` |
| wails build 干净 | 9-11s (S8c 10.958s / S9 9.638s / S10 9.638s) | `wails build 2>&1 \| tee /tmp/s10_wails.txt` |
| 12 view 文件大小 | 4.6-23.2 KB | `wc -l frontend/src/views/*.tsx` |

### 12 view 文件大小对照表

| View | bytes | 主要模式 |
|---|---|---|
| ConfigView | 4598 | S5 read-only 模板 |
| ProfilesView | 13985 | S6 双 tab + Save + audit(最长 end-to-end save) |
| McpView | 9220 | S7 toggle + log drawer 模板(origin) |
| CronView | 9045 | S7 Upsert + delete + log |
| PluginsView | 6536 | S7 enable + manifest.json |
| SkillsView | 12552 | S8a frontmatter R-only + 60s Ctrl+Z undo |
| MemoryView | 14066 | S8b 4KB 预算 + wiki lint |
| WikiView | 23232 | S8c tree + 自写 [[link]] parser(最大) |
| AuthView | 9968 | S9 tabbed view + 两步硬删 confirm |
| KanbanView | 8491 | S9 ListKanbanTasks + ArchiveKanbanTask + status filter dropdown |
| PlatformsView | 6405 | S9 ListPlatforms + TestPlatformConnection |
| ModelsView | 8934 | S9 ListProviders + SetDefaultProvider + TestProviderConnection + ListProviderNames |

### leader 接续 commit 模式(6 次实测)

所有 6 次 leader 接手 commit 都是同一个脚本:

```bash
cd D:/HermesProject/hermes-config-tool

# 1. 看 git 现状(panic worker 报告内容 vs tree 真实)
git status
git log --oneline -3

# 2. 真测产物(避免 worker LLM 自报)
export PATH="/c/Users/ASUS/distrib/mingw64/bin:$PATH"
go test -count=1 -race ./internal/... 2>&1 | tail -3
wails build 2>&1 | tee /tmp/sL_wails.txt | tail -5
ls -la build/bin/hermes-studio.exe

# 3. 修真 bug(如 save handler 漏 backup,view 漏 export default 等)
# 4. commit + manual complete
git add -A && git commit -m "feat(sN): <scope>... (leader 接续)"
timeout 8 hermes kanban comment <worker_id> "<解释 panic + leader 接续>"
timeout 8 hermes kanban complete <worker_id> --metadata '{...}'
```

### v0.2.0 planning 起点(智能体可调用接口)

S10 SHIP 时已发现的工具基础:

- **`hermes mcp serve` 子命令已存在**:把 hermes 自身的 conversation 工具通过 stdio MCP 暴露(原型已就位)
- **`github.com/modelcontextprotocol/go-sdk v1.4.0`** 已装(Go 官方 MCP SDK)
- 40 个 wails wrapper **可直接** reshape 成 40 个 MCP tool,声明式 schema

评估见对话 2026-07-03 21:23 mini-eval 3 方案对比(A MCP server / B JSON-RPC HTTP / C wails binding),**用户已选 A 并暂缓,等人工使用验证当前 v0.1.0 实现后再评估**。下次激活条件:user 命令"做 v0.2.0 MCP interface"。
