# effective-skills

个人自建的、提高效率的 Claude Code skills 合集，均为通用内容，不依赖特定公司或项目。

## 目录结构

```
effective-skills/
├── README.md
├── install.sh              # 安装脚本（clone 后本地运行）
└── skills/
    └── <skill-name>/
        ├── SKILL.md        # 必需：frontmatter（name、description）+ 正文
        ├── scripts/        # 可选：随 skill 使用的脚本
        ├── references/     # 可选：按需加载的参考资料
        └── commands/ 等    # 可选：其他随 skill 分发的文件
```

## Skills 索引

| 名称 | 作用 | 触发场景 |
| --- | --- | --- |
| [context-audit](skills/context-audit) | 审计新会话常驻上下文里 skill / plugin / MCP 的用量与冗余：30 天真实调用统计、多维度查重、预测超预算时哪些 skill 描述会被丢；输出精简报告，改动逐批确认、可按批撤销，并用 API 真实用量前后对比实际节省 | 「上下文瘦身」「审计常驻 token」「哪些 skill / MCP 没在用」「context audit」 |
| [handoff-gen](skills/handoff-gen) | 从 Claude Code / Codex 的 session 记录本地生成交接文档，不消耗模型额度 | 「交接」「handoff」「额度用完了切换 agent」「从上一个 session 继续」 |
| [impl-trace](skills/impl-trace) | 实现需求时埋 `@impl REQ-xxxx` 锚点并写 `.trace/`，交付时给出决策与假设清单；也用于按锚点反查业务逻辑 | 实现带 REQ id 的需求、「这个逻辑在哪」「为什么这么写」 |
| [req-index](skills/req-index) | 把 PRD / 设计稿 / 测试用例拆成带稳定 ID 的原子需求清单，并单列「待澄清」与「假设」 | 拿到 PRD、设计稿或需求单，动手写代码之前 |
| [sop-extractor](skills/sop-extractor) | 汇总近期 Claude Code / Codex 会话，提炼可复用的 SOP（决策、优化、反复踩的坑） | 「总结工作模式」「沉淀 playbook」「从历史会话提炼经验」 |
| [sync-pr-after-base-rebuild](skills/sync-pr-after-base-rebuild) | base 分支被合并、删除或重建后，安全地把已有 PR 同步并改到新 base | 「release 分支重建」「PR 改 base」「rebase 太复杂就 merge」 |
| [pr-workflow](skills/pr-workflow) | 约束 agent 自己创建的 PR：交付前核对 diff、评审线程与 CI，按固定五段式写中文描述 | agent 创建或更新自己拥有的 PR、处理评审意见或 CI |
| [plain-language](skills/plain-language) | 按 ISO 24495-1:2023 平白语言标准改写或审阅中英文文字：先定读者，按 5.1–5.4 四条原则逐条对照、引用准确的条款号，不编造事实和分数，最后附读者测试方案 | 「按 ISO 24495 改写/审一下」「说人话」「去公文腔」「make this clearer」，写通知、邮件、文档、UI 文案、错误提示时 |

## context-audit 简介

**痛点**：skill、plugin、MCP 越装越多，新会话一开局就占掉约 10 万 token，哪些在用、哪些白占，说不清。skill 列表超了预算，低频 skill 的描述会被丢掉，结果就是该触发的 skill 不触发。刚清理完，组织又同步下来新 plugin，效果被悄悄抵消。

**功能**：默认只读：按近 30 天的真实调用，找出零调用、重复、超预算的项，并发现新同步下来的 plugin。你确认后才逐批修改，每批都能撤销；改完用 API 真实用量核对效果。

**效果**（作者本机）：

- skill 列表原来有 6.6 万字符，超出 3 万的预算一倍多，按调用量模拟约有 68 个 skill 的描述会被丢掉，其中包括 `code-review` 这样正在用的；治理后回到预算以内，一条描述都不丢。
- 弄清了开局 10 万 token 花在哪：MCP 连接器约 16k、hook 约 14k，skill 列表只占几 k。关掉零调用的连接器后，每个新会话开局少约 4k。

**使用**：

```bash
git clone https://github.com/amosbaby/effective-skills.git
cd effective-skills && ./install.sh context-audit
```

新开会话说「帮我做一次上下文瘦身审计」。

## plain-language 简介

**痛点**：通知、邮件、PRD、错误提示写出来，读的人找不到要做什么，看不懂，也不知道期限。让 AI「改得好懂一点」，它常会顺手补上原文没有的日期和链接，把「建议」改成「必须」，或者给一个没有出处的「合规分 85」。

**功能**：按 ISO 24495-1:2023 平白语言标准改写或审阅中英文文字。先确定读者，再按 5.1–5.4 四条原则逐条对照，引用准确的条款号。事实只搬不造，缺失的就占位并列出来。不打分，按原则给出「满足 / 部分满足 / 不满足」。最后附一个 5 分钟的读者测试方案。只要改好的文本、一两句短文案、完整审阅，三种情况各有对应的输出格式。

**效果**：8 道固定题在 haiku、sonnet、opus 上各跑 2 次，共 48 次。硬规则一次都没破：条款号全部有效，没给过未标注的分数，也没把结论写成「已通过」。根据这轮暴露的问题补了两条规则后，又复测了 42 次：多余占位从 15 次降到 1 次，把「建议」改成「必须」、给原文补解释这类事实走样从 4 次降到 1 次。

**使用**：把下面这句发给你的 agent，它会自己完成安装：

```text
请阅读 https://github.com/amosbaby/effective-skills/blob/main/README.md，按「给 agent 的安装指引」帮我安装 plain-language。
```

装好后新开会话，输入 `/plain-language`，后面贴上要改的文字，例如 `/plain-language 只要文本：<原文>`。它默认只能这样手动运行，agent 不会自己加载（SKILL.md 里设了 `disable-model-invocation: true`）。

想让 agent 写文案时自动用它，改发这句。agent 会删掉上面那一行，再在你的 `~/.claude/CLAUDE.md` 里加一条规则。以后重装或更新这个 skill，要重新删一次：

```text
请阅读 https://github.com/amosbaby/effective-skills/blob/main/README.md，按「给 agent 的安装指引」帮我安装 plain-language，删掉装好的 SKILL.md 里 disable-model-invocation: true 这一行，再在我的 ~/.claude/CLAUDE.md 里加一条规则：凡是要交给别人读的文案（通知、邮件、Slack 消息、文档、PRD、UI 文案、错误提示、Jira 票、PR 描述）都先加载 plain-language 按它的规则改写，只给改好的文本、不附分析。
```

想让 agent 平时回答你也这样写，在规则里加上「和我对话的回复也算」。

## 安装

默认安装到用户级目录 `~/.claude/skills/`。需要先 clone 仓库，再在本地运行 `install.sh`（macOS / Linux，bash）。

```bash
git clone https://github.com/amosbaby/effective-skills.git
cd effective-skills

./install.sh --list                       # 查看可安装的 skill
./install.sh --all                        # 全部安装
./install.sh req-index impl-trace         # 挑选安装（可跟多个名字）
```

选项：

| 选项 | 说明 |
| --- | --- |
| `--dest <dir>` | 安装到指定目录。项目级安装用 `--dest <项目根>/.claude/skills` |
| `--link` | 用软链代替复制，之后在仓库里 `git pull` 即可更新（不要删除或移动本仓库） |
| `--force` | 目标已存在时才覆盖。默认遇到同名 skill 会跳过并提示，不会覆盖 |

安全约束：skill 名只允许 `[a-z0-9-]`，只从本仓库 `skills/` 目录取，名字不合法或不存在时整批不执行。

安装后在**新开的会话**里生效。不提供 `curl | bash` 方式。

不想用脚本时，手动把 `skills/<name>/` 整个目录复制或软链到 `~/.claude/skills/` 即可。

注意：`handoff-gen` 自带 `/handoff` 命令文件（`skills/handoff-gen/commands/handoff.md`），需要的话另行复制到 `~/.claude/commands/`。该命令里写死了默认安装位置 `~/.claude/skills/handoff-gen/`，用 `--dest` 装到别处时需要同步改命令里的路径。

注意：`pr-workflow` 与 `sync-pr-after-base-rebuild` 面向 Codex 编写（后者带 `agents/openai.yaml`），其中 `pr-workflow` 约定 PR 描述用中文五段式，属个人偏好，按需调整。

注意：`sop-extractor`、`handoff-gen` 的输出（`SOP.md`、`HANDOFF.md`）来自原始会话记录，可能含敏感内容；不要提交进公开仓库。

## 给 agent 的安装指引

如果你是读到本 README 的 agent，按下面步骤帮用户安装：

1. clone 仓库到一个本地目录（已 clone 过就 `git pull`）：`git clone https://github.com/amosbaby/effective-skills.git`，进入该目录。
2. 运行 `./install.sh --list`，把清单展示给用户。
3. 询问用户：全部安装，还是挑选哪些；以及装到用户级（默认 `~/.claude/skills/`）还是项目级（`<项目根>/.claude/skills`，用 `--dest`）；是否要软链（`--link`）。用户没指定就用默认值：用户级、复制。
4. 执行对应命令：`./install.sh --all` 或 `./install.sh <name> [<name>...]`，按需加 `--dest`、`--link`。
5. 如果脚本提示「跳过 xxx：已存在」，把这条告诉用户，由用户决定是否覆盖。**只有用户明确同意后**才对该 skill 加 `--force` 重跑，不要自行覆盖。
6. 用 `ls <目标目录>` 校验每个 skill 目录下都有 `SKILL.md`。
7. 提醒用户：新开一个 Claude Code 会话后才会加载这些 skill。

可直接复制给 agent 的提示词：

```text
请阅读 https://github.com/amosbaby/effective-skills/blob/main/README.md，按「给 agent 的安装指引」帮我安装 effective-skills 里的 <全部 skills / skill 名列表>。
```

## 新增 skill 的约定

- 一个 skill 一个目录 `skills/<name>/`，目录名与 `SKILL.md` frontmatter 里的 `name` 一致，只用小写字母、数字、连字符。
- `description` 写清楚「做什么」和「什么时候触发」，包含用户实际会说的中英文短语。
- 脚本放 `scripts/`，参考资料放 `references/`，随 skill 一起分发。
- 只放通用内容：不含公司或内部系统信息、个人绝对路径、邮箱、凭据；示例用虚构数据。
- 不放第三方 skill 的拷贝；有出处的内容在 skill 里注明来源。
- 新增后在上面的索引表补一行，并跑一次 `./install.sh --list` 确认能被识别。
