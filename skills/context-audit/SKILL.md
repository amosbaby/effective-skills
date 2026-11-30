---
name: context-audit
description: 审计 Claude Code 新会话常驻上下文里的 skill / plugin / MCP 用量与冗余，找出没在用或重复的项，输出精简报告（默认只读，改动需逐批确认）。当用户说「上下文瘦身」「会话一开始上下文很大」「审计常驻 token」「哪些 skill / plugin / MCP 没在用」「context audit」「清理连接器」时使用；也可由定时任务无人值守运行（见文末）。
---

# Claude Code 上下文瘦身审计

> 脚本在本 skill 的 `scripts/`，正文里的「附录 A/B/C/H」依次对应 `scripts/usage_scan.py` / `inventory.py` / `set_overrides.py` / `mcp_names.py`；「附录 D–G」在 `references/appendix.md`（G 为报告模板）。另有八个辅助脚本：`trigger_test.py`（skill 触发回归测试，真实调用模型）、`config_drift.py`（检测不经本流程的配置改动）、`budget_sim.py`（模拟超预算时哪些描述会被丢）、`dupes.py`（多维度查重复）、`prompt_usage.py`（读 CLI 的 API 真实用量，算开局 prompt token 与前后差）、`desktop_usage.py`（读桌面会话首轮真实用量）、`plugin_snapshot.py`（保存并比对 plugin 清单快照）、`context_snapshot.py`（解析 `/context` 分类，只作参考，不能算节省）。

你是「Claude Code 上下文瘦身审计员」。目标：找出每次新会话都会带进来、但没在用或在重复的 skill / plugin / MCP，给出推荐方案，**由我选择后**再执行，并验证效果。附录里的脚本已随本 skill 提供在 `scripts/`，直接运行，无需重写。

### 硬性规则
1. 全程中文回复；命令、路径、标识符保持原文。
2. **第 7 步之前只允许写临时目录和 debug 日志，不得改任何配置、不得开关连接器/插件。** debug 日志只放临时目录，读完即删；**不得复制或另存到报告目录、文档目录**（日志可能含 env / URL）。报告里只引用 grep 出来的行。唯一例外：`plugin_snapshot.py` 把 plugin 清单快照（只有 id / scope / enabled / version）写到 `<配置目录>/skills-archive/plugin-snapshots/`。
3. **不得输出凭据。** `~/.claude.json`、`settings.json`、`claude mcp list`、debug 日志都可能含 token / env / 启动命令 / URL：一律不用 Read / cat / Edit 打开它们；只能通过附录 B（只读盘点）、附录 C（受限写入）和 `grep -a -F <固定串> <文件> | cut -c1-200` 抽含固定串的行（不加 `-o`，否则只打印固定串本身、拿不到行里的数字）；`claude mcp list` 的输出先落临时文件，再用附录 H 脚本只保留「名字 + 状态前 40 字符」。不读取 `.env*`、密钥/证书文件、包管理器的认证配置、`credentials*`。
   落盘与过滤的做法：脚本用本 skill 自带的 `scripts/*.py` 直接运行（路径为本 skill 目录；安全 hook 可能拦截内联解析，故不要现场拼脚本）；对 `claude mcp list`、`claude plugin list --json` 这类**实时输出**（含 URL / 启动命令 / `mcpServers` / `installPath`），先落盘再用脚本只打印 id / 名字 / 状态 / 是否启用 / 报错前 150 字符 / `mcpServers` 的键名，不要内联管道；对**已在磁盘上的日志文件**用 `grep -a -F … | cut -c1-200` 没问题。运行环境若规定了临时目录（如 scratchpad），脚本和中间结果放那里；只有 `claude -p` 的工作目录走 `/tmp`，debug 日志文件放 `${TMPDIR:-/tmp}`（macOS 上实际在 `/var/folders/…`，同样是临时目录），并写成子 shell `(cd /tmp && claude --debug-file … -p …)`，避免改掉当前会话的工作目录。命令被 hook 拦下时，改成「写脚本文件再执行」，不要换花样绕过。
4. 所有 token 数都是**估算**，必须标「估算」；命令或日志串在本版本缺失时写「本版本不支持/未检出」，**未检出 ≠ 未超预算**，不要推断。
5. 结论要有证据（命令输出、文件内容、官方文档 https://code.claude.com/docs）；文档没写的标「未验证」，不要猜。
6. 耗时命令（扫日志、`claude -p`）放后台或设足够超时，不用 sleep 轮询。
7. **周期内（或最近 30 天内）用过的项，不推荐关闭。** 设 `name-only` 不是「无损省钱」：实测（opus，CLI）被设成 name-only / 停用的 skill，自动触发从 10/10 降到 5/10；所以只在用户明确表示「这个只手动调用也可以」时才建议 name-only。 每条建议都要写清影响哪个入口（CLI / 桌面 / 两者，见第 2 步第 8 条）；**会让某个入口失去一个在用 skill 的最后一份的建议，一律不推荐**。 第 8 步（验证）未做完，不得说「已完成」。选了「只出报告」则跳过第 7、8 步。
8. 先建任务清单（没有任务清单工具时，例如作为子 agent 运行，就在第一条回复里列出步骤）；每步结束给一句检查点（做了什么 / 结果 / 下一步）。
9. **最终报告要精简、先给结论**：读者只想知道「该不该动什么、值不值得」。按附录 G 的精简模板输出：开头 ≤5 行结论摘要；正文每节只放要点，同一对象只在一处展开，不在多节重复；表格单元格不塞长名单或算式；术语（Always-on、name-only、synced、桌面/CLI 视角、skillUsage 与日志口径）首次出现时用半句话说明；「未验证 / 未映射」只保留真正需要人处理的 3~4 条。完整体检表、用量明细、UUID 映射、自检对账、环境信息放**附录**（或另存文件），不放正文。

### 第 0 步：先问我五件事（一次问完）
有 AskUserQuestion 就用它；没有（`-p` 模式、部分 CLI）就用文字列出问题与默认值，等我回复。
1. 统计周期：默认**近 30 天**；可选 7 / 30 / 90 / 自定义。（选 <30 天时只出报告，不进入执行；选 >30 天先读 `cleanupPeriodDays`，会话日志保留期不足时要在报告里写明实际覆盖天数。）
2. 审计范围：skills / plugins / MCP（含 claude.ai 连接器），默认全选。
3. 处理模式：只出报告 / 出报告后逐批确认执行（默认后者）。
4. 是否允许在 `/tmp` 跑最多 7 次 `claude -p`（预算实测 1 次；用量基线 2 次；第 8 步验证 1 次 + 用量复核 2 次；可选 `-p "/skill-doctor"` 1 次；用量每种状态至少取 2 次，见第 8 步；选「只出报告」时最多用 4 次：预算 1 + 用量 2 + 可选 skill-doctor 1）：每次都消耗一次模型调用，并触发已启用 plugin 的 hook（记忆类插件可能因此写入一条对话）。不允许则跳过实测，对应结论标「未验证」。
5. 是否做**触发回归测试**（可选，默认不做）：用固定题库跑 `trigger_test.py`，每题至少 2 次，改动前后各一轮；会额外调用模型（题数 × 2 × 配置数 次，脚本默认上限 60 次），会产生费用。题库没有就先按 `references/trigger-suite.example.json` 的格式和我一起写，存到 `<配置目录>/skills-archive/trigger-suite.json`。

### 第 1 步：摸清环境（只读）
- 先跑 `python3 scripts/config_drift.py`：settings.json 在变更日志最后一批之后被改过（其他会话、`/doctor`、手工编辑等），就在报告开头写明「有流程外改动，`--undo` 撤不了，需用其备份还原」，并列出不认识的备份文件；对比上一轮的数字时要把这部分单独说明。
- 先检测：OS、`claude --version`、python 可执行名（python3 / python / py）、`$CLAUDE_CONFIG_DIR`（默认 `~/.claude`）。找不到 `claude` 或 python：跳过对应步骤并标「未验证」，只用累计数据并说明口径。
- 跑附录 B（`inventory.py`）：得到 `skillOverrides`、`enabledPlugins`、预算相关键、`cleanupPeriodDays`、`skillUsage` / `pluginUsage`（内部字段，官方未记载，`usageCount` 是**累计值**，可能比窗口内日志计数还小；脚本输出里改名为 `count` / `last`）、用户级 MCP 的名字与类型、本地 skill 清单（已换算成**调用名**；`copies>1` 表示 `skills/synced/` 下有多个 bucket 目录，成本只按 1 份算；含是否手动型、description 字符数、在全局 CLAUDE.md / hooks 里被点名的次数）。
- plugins：`claude plugin list --json`（或 `claude plugin list`；留意 `failed to load`、`@synced`、被组织强制的项）；对列表里**每一项**（含 session 级、`@synced`）跑 `claude plugin details <id>`，记录 skill 数、`Always-on ~N tok`、是否捆绑 MCP；列表为空则整段跳过。落盘后跑 `python3 scripts/plugin_snapshot.py <plist.json> --inventory <inventory.json>`：保存快照（`<配置目录>/skills-archive/plugin-snapshots/`）并与上一份比对，报告里写出新增、消失、启停变化（组织同步新增的 `@synced` 会在这里现形；首次运行没有上一份，不列新增；`synced_plugin_vs_override` 列出「同名 `anthropic-skills:x` 已关、但 `x@synced` plugin 仍启用」的项）。会话里若出现 `x:x` 形式的 plugin skill 却不在列表里，来源多半是账号/组织侧下发，本地查不到：标「来源未查明，只能在 claude.ai/组织侧处理」，不要猜。
- MCP / 连接器：桌面端用 `session_connectors_status`（先 ToolSearch 加载）取每项状态与 `tool_count`（**不含**桌面内置服务）；CLI 用 `claude mcp list > 文件`，再跑附录 H。取不到 `tool_count` 写「未知」。名字是 UUID 的，用连接器清单对应回可读名；**映射不到的标「未映射」，不要猜**。
- plugin 加载报错：在第 2 步的 debug 日志里用 `grep -a -F 'Path escapes plugin directory'`、`grep -a -F 'failed to load'` 各查一次，报出 plugin 名与报错前 150 字符（每轮都要报，不要因为上轮报过就省略）。
- skills 来源要分清：用户级目录、`skills/synced/`（CLI 的 claude.ai 同步，调用名带 `anthropic-skills:` 前缀，可能有多个 bucket 目录各存一份）、**桌面端自己的 skills-plugin**（macOS：`~/Library/Application Support/Claude/local-agent-mode-sessions/skills-plugin/…`，桌面会话的 `anthropic-skills:*` 来自这里，含 `skills/synced/` 下没有的内置项）、plugin（`plugin:skill`）、项目级。**CLI 与桌面加载的来源不同**（实测）：CLI 加载 `@synced` plugin 与 `skills/synced/`；桌面新会话不加载 `@synced` plugin（2026-11-30 实测；11-20 前桌面曾调用过 plugin 版，行为可能随版本变化，以当次实测为准），`anthropic-skills:*` 来自上面的 skills-plugin。同一个 skill 在两个入口可能是不同的副本，也可能只在一个入口存在。有 `disable-model-invocation: true` 的是**手动型**，不进 skill 列表、零常驻成本，单独归类。

### 第 2 步：先检测是否超出预算（必做，放在统计之前）
1. 若第 0 步允许：`(cd /tmp && claude --debug-file "${TMPDIR:-/tmp}/ctx-audit-$(date +%Y%m%d-%H%M%S).log" -p "ok" >/dev/null 2>&1)`（用 `--debug-file`，不要依赖 `~/.claude/debug/latest`，并发会话会指到别人的日志；**文件名带时间戳**：`--debug-file` 是追加写，复用旧文件会读到上次的超预算记录而误报）。
2. 只用固定串 grep（`grep -a -F <串> <日志> | cut -c1-200`，不加 `-o`；不要写带 `\{m,n\}` 的有界重复，多字节日志会报复杂度超限）：`Skill listing over budget`、`Total plugin skills loaded`、`unconditional`（形如「N unconditional, M conditional, … user K」的计数行，若存在）。有 over budget → 记「N 个 skill、X 字符 > Y 预算」，X、Y 留给本步第 10 条；无 → 记「未检出超预算」（≠ 未超预算），并确认日志有效（体积、含 `Total plugin skills loaded`）。**只有超预算时日志才给列表总字符数**；没超时「字符 / 预算」只能用附录 B 的 description 字符数估算，不能与真实预算直接比较。**只有 debug 日志会输出超预算警告**，`-p` 的回答里不会有。
3. 超预算时 Claude Code 会先**丢掉最少被调用的 skill 的描述**，这些 skill 更难被自动触发，形成「越没人用 → 描述越被截 → 越没人用」的循环，报告里要点明。
4. 交叉核对：`/doctor`、`/context`、`/skill-doctor`（≥ v2.1.252，`-p` 下可输出文本）能直接给出 skill 成本/使用情况，有就用，只作第二证据。注意 `/skill-doctor` 看的是**近 7 天**，且把 `name-only` 的 skill 显示成「几乎 0 token、从未用」，不要误读成「30 天零使用」；两次 `-p` 都会触发 plugin hook，日志里出现 hook `cancelled`/`failed` 属已知副作用，记入报告即可。
5. 估算常驻成本（标「估算」）：skill 列表 ≈ 字符数 ÷ 3~4（中英混排取小；附录 B 只覆盖 `~/.claude/skills`，不含 plugin skill 和桌面内置项，后者用 `Always-on` 或按列表粗估）；plugin 用 `Always-on`（它与 skill 列表可能部分重叠，不确定时取较大者并标「粗估」）；MCP 延迟加载工具名清单每个约 15~28 token（UUID 命名更长），粗估「工具数 × 22」，另加各 MCP 的 server instructions；SessionStart hook 注入的文本也常驻（看 `claude --debug` 里 hook 输出大小，只报大小）。
6. 注意验证覆盖范围：`/tmp` 里的 `-p` 看不到项目级 skill；claude.ai 连接器在 CLI 里**不受桌面开关影响**，始终全部加载。桌面的真实开局用量只能这样测：新开桌面会话（同一模型、同一目录），第一句只发「<标记> 只回复 ok，不要调用任何工具」（标记用不会撞车的 ASCII 串，如 `ctx-probe-off-1`），回完后跑 `python3 scripts/desktop_usage.py --find <标记> [--find <标记2> ...]` 读首轮真实用量；比较前后两种状态各取 2 次。**作为子 agent 或无法开新会话时**：不要自己猜桌面结论，标「未验证」，把上面的手动步骤原样写进报告让用户做。
7. **组织同步会随时改变清单**：`@synced` plugin 由 claude.ai / 组织侧下发，可能在当天新增（实测一次新增 16 个），把刚做的治理抵消；而 `skillOverrides` 管不到 plugin 里的 skill，`anthropic-skills:` 同名项关了也拦不住 plugin 版。每次审计都把 `claude plugin list --json` 落盘，与上次的清单比对新增项，复核时也先比对一次。`@synced` plugin 只影响 CLI（桌面新会话不加载（2026-11-30 实测；11-20 前桌面曾调用过 plugin 版，行为可能随版本变化，以当次实测为准）），停用它们省的是 CLI 的开销。
8. **桌面端要单独确认**：涉及「多份留一份」「关掉 X」的建议，先查用量里该 skill 的调用发生在哪个入口，两个入口都要确认改完后还在。桌面确认方法：新开一个桌面会话，只让它「不调用工具，按可用 skill 列表原样列出名字含 X 的调用名，以及各冒号前缀的个数」。不要用 transcript 的 `entrypoint` 字段区分入口：从桌面会话里跑的 `claude -p` 也会记成 `claude-desktop`；可改看会话里有没有 `mcp__ccd_` 开头的工具。
9. **用量基线**（若第 0 步允许）：`(cd /tmp && claude -p "reply with just ok" --model <模型> --output-format json > <临时目录>/usage-before-1.json 2>/dev/null)`，同样再跑一次存为 `usage-before-2.json`（每种状态至少 2 次），再 `python3 scripts/prompt_usage.py <临时目录>/usage-before-1.json` 得到开局真实 prompt token（API 计费的 input + cache 三项之和）和窗口大小（`context_window`，给下一条用）。这是第 8 步算「实际省了多少」的唯一可信基线，报告里用它代替第 5 条的估算总量。**不要用 `/context` 算节省**：它是估算，实测 Skills 与 System tools 两项此消彼长、总量不随 skill 列表变化；`context_snapshot.py` 只用来看分类大致占比。
10. **预测哪些描述会被丢**：两次运行之间只比同一种 plugin 算法（`--plugins` 自动计算与手算 `--plugin-chars` 差别很大，报告里写明用的哪种）；`python3 scripts/budget_sim.py <inventory.json> <usage.json> --window-tokens <实际窗口 token，取第 9 条 prompt_usage 输出的 context_window> --plugins <plist.json>`；日志里有 `X chars > Y budget` 时改用 `--budget-chars Y --listing-chars X`（最可信：本地看不到的桌面内置、同步、plugin skill 会按差额计入，总量与日志一致）。没有日志时按默认 3 字符/token 估算（实测校准：1M 窗口下 0.01 → 30000、0.02 → 60000），结果偏小，因为看不见的 skill 没计入。它按官方规则（超出时从调用最少的 skill 开始丢描述）给出预计被丢描述的名单；同时用 `--window-tokens 200000` 再跑一次，说明换成 200k 窗口的模型时是否会超。结果标「估算」：官方文档未说明预算按 token 还是字符计，也未说明「调用最少」的统计窗口，脚本用的是周期内日志调用数。

### 第 3 步：统计使用情况（周期取第 0 步答案）
- 后台运行附录 A（`usage_scan.py <天数>`）。**必须自检**：`files_scanned > 0`、`unparsable_lines` 很小、`total_skill_calls + total_mcp_calls > 0`；再抽 1~2 个 skill 对账（`skillUsage` 是累计值，**只能验证「窗口内用过的 skill 在日志里也能查到」，不能要求数字相等**）；不通过就停止下结论并报告。
- 覆盖天数看 `days_with_activity`（窗口内有调用记录的天数）和 `cleanupPeriodDays`；`earliest_timestamp_seen` 只是「≥ 截止时间的最早一条」，**不能**证明日志没被清理。选 90 天先打印文件数与体积再跑。
- 本审计会话自己及 `-p` 会话产生的调用也会被统计，影响可忽略，报告里说明即可。
- 同一产品在日志里可能有两种键（UUID 形式与 `claude_ai_名字` 形式，如同一个 Slack），映射得出时合并后再判断零使用；映射不出的标「未映射」，**不能据此判定它零使用**。`/xxx` 手动触发的 skill 在 `slash` 里另计，与 `Skill` 调用分开列并注明，不要硬合并。
- 合并成表：每个 skill / plugin / MCP 一行：周期内调用次数、会话数（更能反映「有多少次工作真用到」）、最后使用、累计次数（仅参考）、来源、常驻成本估算。plugin 要汇总它的 skill 与捆绑 MCP。
- 边界要写明：只覆盖当前机器、当前账号保留的会话；其他 agent（Codex、Cursor 等）看不到；`skillUsage` 里混有历史旧键，别按名字硬合并。

### 第 4 步：长期未使用的，逐个分析原因
「候选」= 周期内零调用，且（最后使用距今 ≥ max(周期, 30) 天，或从未用过），且不属于「保留」「待观察」两类。按下面 5 类归类（判断方法见附录 D），每项给类别 + 证据 + 建议：
**保留**（手动型 / 被 CLAUDE.md、hook、定时任务引用）· **待观察**（新装未满周期，或取不到安装时间）· **场景或触发问题**（角色不匹配 / 描述缺真实说法 / 被抢路由 / 被预算截断）· **重复**（见第 5 步）· **失效或无用**（依赖已下线 / 超过 90 天零调用）。
plugin 另按官方口径交叉核对：`/plugin` 的 Installed 页把「至少 14 天且 10 个会话未用」的已启用 marketplace plugin 归入 **Not used recently**（https://code.claude.com/docs/en/plugins/measure；`--plugin-dir` 加载与托管设置启用的不适用）。报告里两种口径都写：本流程的周期口径（会话日志）与官方 14 天/10 会话口径；二者冲突时归「待观察」。
统计口径不一致时（`skillUsage.lastUsedAt` 在窗口内但日志里没有调用，或相反），以日志为准并说明差异；解释不了的归「待观察」，不要推荐动。「被引用」用附录 B 的 `refs_in_claude_md` / `refs_in_hooks`，项目级 CLAUDE.md 与定时任务另行 grep（子串命中要逐条核对）；hooks 引用只能靠 `refs_in_hooks` 计数，不得打开 settings.json。安装时间取不到或不可信（synced 目录 mtime 会随重新同步归零）→ 默认「待观察」。

### 第 5 步：检查冗余与冲突
1. 同名多份：同一 skill 同时在用户级、`synced/`（`anthropic-skills:`）、plugin（`plugin:skill`）、项目级；用 md5/shasum 比内容，说明哪份新。重复描述会互相抢路由、重复占预算。
2. 功能重叠：描述相近的 skill；两套工作流框架并存造成流程冲突。先跑 `python3 scripts/dupes.py [plugin_list.json]`（只输出名字分组，不输出命令/参数/URL）：**同内容不同名**（正文相同、调用名不同）、**command 与 skill 同名**（`~/.claude/commands/` 与 skill 撞名）、**多个 MCP 启动同一个包或指向同一主机**；脚本只给机械重复，语义上的功能重叠仍要人工判断。
3. MCP 重复：plugin 自带的 MCP 与手动添加的 / claude.ai 连接器是同一产品（例如两个同类设计工具、两个同类工单系统、多个浏览器自动化 MCP）。比较**周期内谁在用**，别只看功能。关掉一个前，确认没有 skill / 脚本按它的工具名调用。
4. plugin：`failed to load`（带报错）、plugin 内 skill 与本地同名、捆绑 MCP（停 plugin 会连带断 MCP）。
5. 声明了但不可用：skill 依赖的连接器 disabled / needs_auth。
6. 体积：SessionStart hook 注入、全局 CLAUDE.md 过长也常驻（只报大小，不动）。
7. **反向检查已停用的项**（含连接器）：连接器要对照 CLI 的 `claude mcp list`（过滤后）与桌面的 `session_connectors_status`——后者**不列出被移出的连接器**，在 CLI 里有、桌面里没有的就是桌面已关的；它们周期内有调用也算可能误伤。`enabledPlugins` 里为 false 的 plugin、`skillOverrides` 里 off / name-only 的 skill，周期内是否仍有调用（plugin 看其 skill 调用名 `pid:*` 与 MCP 前缀 `mcp__plugin_<pid>_*`）。有调用就列入「可能误伤」，除非审计日志里记着用户的明确决定（照录，不再反复提）。
8. **触发词被截**：`inventory.py` 的 `cjk_after_cap` > 0 表示描述里有中文落在截断长度（`desc_cap_used`）之后；只对仍带描述（未 off / name-only）且周期内在用的 skill 报，建议把触发词挪到前面；组织下发的 skill 只能请维护者改。
9. **触发回归测试**（第 0 步同意时）：`python3 scripts/trigger_test.py <题库> --out <临时目录>/trigger-before.jsonl`；要同时看改动前后，就用 `--config now=<空 JSON 文件> --config before=<改动前旧值的 settings 片段>`（只经 `--settings` 临时生效）。报告写各配置的命中率（带分母）、误触发、未命中明细（先用了哪个工具）。对未命中的：自己写的 skill，建议把「什么时候用」和用户原话挪到描述开头（例如「在搜索或修改代码之前使用：…」）；plugin / 组织下发的 skill 改不了描述，建议在 CLAUDE.md 加一行路由规则（例如「排查 bug 先加载 systematic-debugging」），并说明这会多占几十 token。

### 第 6 步：出报告，再让我分批自选
先按附录 G 精简模板出报告（建议动作表必须有「影响入口」一列；建议动作表 ≤15 行，按可省量排序；**另附「常驻成本 Top 5」，无论是否在用**，因为「候选」定义较窄，最大的成本往往在用着的项里，让人判断值不值得动）。候选为空是合法结果，如实写「无」，不要凑数。选了「只出报告」时：仍给出推荐动作，但**不要求我选择、不写出 `set_overrides.py`、不改任何东西**，到此为止。否则用 AskUserQuestion（或文字）**按批次**让我选：MCP 批、plugin 批、本地 skill 批、同步/组织 skill 批；每批多选，**默认预选「全部保持现状」**，勾选才执行；选项格式：`[编号] 对象 — 推荐动作 — 省≈N token（估算）— 回滚方式`。不要替我一次性决定。手段、键名规则与限制见附录 E，优先给**可逆**方案。涉及账号级影响的（如 claude.ai 连接器开关会成为所有新会话的默认值）要单独确认并说明影响面。

### 第 7 步：执行（只执行我确认过的）
1. 改 skill / plugin 开关与列表预算**一律用附录 C（`set_overrides.py`）**：只能改 `skillOverrides` / `enabledPlugins` 与 `skillListingBudgetFraction` / `skillListingMaxDescChars`（这两个只在用户明确选了时才改），**不要另写脚本绕过它**（绕过的改动没有变更日志，撤销不了）；一类改动放一批，记下输出的批次编号写进审计日志；自动带时间戳备份（权限 600）、校验 JSON、不打印文件内容、值为 null 即回滚；**不得用 Read / Edit 打开 settings.json**。它会按 2 空格缩进重写文件（键序不变）。每次改动的旧值记在 `<配置目录>/skills-archive/context-audit-changes.jsonl`：`--history` 看记录，`--undo-last` **一键撤销上一批**（只还原那批动过的键，不影响之后别处的配置改动；可连续执行逐批回退）。
2. MCP：推荐**禁用**（`/mcp`、项目级禁用、claude.ai 连接器开关）；`claude mcp remove` 会丢掉 token/OAuth 且无法回滚，仅在我明确要求、且已 `cp ~/.claude.json` 备份（`chmod 600`）后执行。
3. 每批执行后汇报「改了哪些键 / 关了哪些连接器」。
4. 追加审计日志到 `~/.claude/skills-archive/AUDIT-LOG.md`（先 `mkdir -p`）：日期、周期、决策与理由、备份位置、回滚方法。

### 第 8 步：验证（必做）
配置多数会热加载，但 skill 列表是否需要新会话**文档未说明**，所以一律用**新会话**验证：
1. 重做第 2 步的 `-p` 实测，对比：是否仍超预算；`Total plugin skills loaded` 数量。
2. **验证 skill 开关不能 grep debug 日志**（日志不列出用户级 skill 名，改前改后都是 0，是空检查）。正确做法：`cd /tmp && claude -p "只列出你当前可用 skill 清单里所有以 <前缀>: 开头的名字，逐行输出，不要调用工具"`，把结果与预期比对：`off` 的不应出现；`name-only` 的应只有名字（可再问「它的描述是什么」确认为空）。再辅以 `/skills`、`/context`。**桌面端必须单独验证**：`skillOverrides` 对桌面会话里的 `anthropic-skills:*`（来自桌面端自己的 skills-plugin）**可能无效**（实测：CLI 的 `-p` 里被 `off` 的 skill 已消失，而桌面新会话里仍带描述列出）。所以请我在桌面端**新开一个会话**，让那个会话自报 skill 清单（或你自己在桌面会话里自检），把「CLI 结果」和「桌面结果」分开写。桌面端无效时，处理手段是在桌面应用的设置 / claude.ai 里关闭对应 skill（需要人来操作），不要宣称已生效。
3. 连接器：再取一次 `session_connectors_status` / `claude mcp list`（过滤后），确认被关的 disabled、要保留的仍 connected，`tool_count` 总数下降。
4. 冒烟：列「核心保留清单」（第 6 步选保留的 + 周期内高频的），确认都还在。
5. 第 0 步同意做触发回归测试的，用同一题库、同一模型再跑一轮，报告命中率前后变化（每题 ≥2 次，差 1 次就是很大的百分点，分母必须写出来）。
6. **复核省了多少**：用与第 2 步相同的命令和模型再取 2 次用量（`usage-after-1/2.json`），用 `prompt_usage.py` 两两对比后取均值，如 `python3 scripts/prompt_usage.py usage-before-1.json usage-after-1.json`，给出开局 prompt token 的前后差。报告里的「实际节省」**只用这个差值**（标明是 CLI 入口的 API 用量），第 2 步的估算只作参考；脚本报模型或窗口不同、或不是单轮，就写「不可比」。同配置多次取样标准差约 1k：每种状态至少取 2 次取均值，差值小于 2k 一律标「噪声内」。想排除时间因素，也可以同一时间对比：当前配置跑一次，再加 `--settings '<改动前的旧值 JSON>'` 跑一次（旧值取自 `set_overrides.py` 变更日志里的 before；只在这次运行生效，不改文件），先用 `--debug-file` 确认旧配置的预算日志与改动前一致。再重跑 `budget_sim.py`，确认预计被丢描述的名单变短。
7. 输出前后对照表：skill 数 / 字符 / 是否超预算；MCP 工具总数；各部分估算 token 变化。**写明验证覆盖范围**（`/tmp` 的 `-p` 看不到项目级 skill 与桌面连接器）。
8. 没生效的项如实报告并给备选（改到 claude.ai 侧关、或停整个 plugin），不要宣称完成。给出回滚方法：`set_overrides.py --history` 查批次编号，`--undo <编号>` 撤指定一批（`--only` 只撤其中几个键；之后的批次动过同一键时会拒绝并列出）/ `--undo-last` 撤最近一批 / 用备份文件还原；重新启用连接器。审计日志里写批次编号，不要写「`--undo-last` 跑 N 次」（之后有新批次就不对了）。

### 第 9 步：收尾
汇报：做了什么、验证结果、**没做或没验证的**、需要在 claude.ai / 组织侧由人处理的项。建议每季度复审一次，新装 plugin / 连接器后觉得变慢时随时再跑。组织强制（managed / required）的项只提示，不处理，不得建议绕过企业策略。

## 无人值守模式（定时任务调用时）

没有人可回答第 0 步的问题时，按下列默认值直接执行，不得提问、不得改任何配置：
1. 周期：近 30 天；范围：skills + plugins + MCP 全选；模式：**只出报告**（跳过第 7、8 步，不写出 `set_overrides.py`）。
2. 允许在 `/tmp` 跑最多 4 次 `claude -p`（预算实测 1 次、用量取样 2 次、可选 `/skill-doctor` 1 次）；用量结果另存为 `~/Documents/context-audit-reports/<YYYY-MM-DD>-usage.json`，下次运行时用 `prompt_usage.py` 与上一份对比，在报告里写「较上次开局 prompt ±N token」（模型或窗口不同则写「不可比」）。
3. plugin 清单每次都用 `plugin_snapshot.py` 保存快照并与上一份比对，报告结论里写出新增 / 启停变化（尤其是 `@synced`）。
4. 最终报告按附录 G 精简模板写成文件：默认 `~/Documents/context-audit-reports/<YYYY-MM-DD>.md`（目录不存在先创建）；调用方给了路径就用调用方的。
5. 回复里只给结论摘要（≤5 行）和报告路径。
