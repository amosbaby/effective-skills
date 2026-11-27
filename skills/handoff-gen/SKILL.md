---
name: handoff-gen
description: 从 Claude Code 或 Codex CLI 的 session 记录（JSONL/rollout 文件）生成结构化交接文档（handoff），用于 agent 之间接力、额度用完后切换 agent、或恢复中断的工作。凡是用户提到"交接"、"handoff"、"接力"、"切换 agent 继续"、"额度用完了"、"从上一个 session 继续"、"读一下之前 CC/Codex 的 session"、"another agent 接手"，或需要把一个 agent 的工作上下文传给另一个 agent 时，都应使用本 skill。支持按 session id、id 前缀、文件路径或 --latest 定位 session，纯本地解析，不消耗任何模型额度。
---

# handoff-gen：跨 agent 交接文档生成器

从 Claude Code / Codex 落盘的 session 记录里抽取交接上下文，生成结构化 markdown。
不调用任何模型 —— 即使额度已耗尽也能运行，因为对话本来就被增量写在磁盘上。

## 最快路径：/handoff 命令

包内 `commands/handoff.md` 安装到 `~/.claude/commands/` 后，在 CC 里：

```
/handoff              # 当前 worktree 里最近的 codex session，自动附 git status
/handoff 019f5f9a     # 指定 session id
```

命令用内联 bash 把 handoff + git status 直接注入上下文，并附带接手指令
（核对文件、从进行中任务续做、方案冲突先说明、信息不足先确认）。

## 核心用法

```bash
# 零参数：当前目录最近一个 session（任一 agent）—— 撞额度后的最常见场景
python3 scripts/handoff_gen.py   # 路径相对 skill 目录；装在 ~/.claude/skills/handoff-gen 时请写完整路径

# 按 session id（或 id 前缀）——自动在 CC 和 Codex 的默认目录里搜
python3 scripts/handoff_gen.py 019c9c21

# 直接给文件路径（CC 的 projects JSONL 或 Codex 的 rollout 文件均可，可混合多个）
python3 scripts/handoff_gen.py ~/.claude/projects/<hash>/<session-id>.jsonl
python3 scripts/handoff_gen.py ~/.codex/sessions/2026/07/15/rollout-*.jsonl

# 取最近一个 session（cc / codex / any）；--cwd 限定只取本 worktree 的
python3 scripts/handoff_gen.py --latest codex --cwd .

# 写入文件供接手 agent 读取
python3 scripts/handoff_gen.py --latest codex -o HANDOFF.md

# 程序化调用（返回 JSON: {markdown, meta}）
python3 scripts/handoff_gen.py 019c9c21 --json
```

**把结果返回给调用方 agent**：默认打印到 stdout。作为被调用的 skill 时，直接运行命令并读取 stdout 即可拿到完整 handoff markdown；需要落盘给下一个 agent 读时用 `-o HANDOFF.md`。交接文档含会话原文，可能带敏感内容，不要提交进公开仓库。

## 输出结构（四段）

1. **任务 / 用户请求** —— 用户在该 session 里提出的诉求（每条取首行）
2. **已改文件** —— CC 取 Write/Edit/MultiEdit/NotebookEdit 的 file_path；Codex 从 apply_patch 参数里的 `*** Update/Add/Delete File:` 标记抽取；去重并标注修改次数
3. **未完成项** —— CC 取最后一次 TodoWrite；Codex 取最后一次 update_plan；按 进行中/待办/已完成 分组
4. **关键决策 / 最近推理** —— 最近 N 条 assistant 输出（默认 6，`--last N` 调整；`--thinking` 附带 thinking/reasoning 块）

## 格式识别

`--format auto`（默认）逐文件探测：

- 行内有 `payload` 且 type ∈ {session_meta, response_item, event_msg, turn_context} → **Codex rollout**
- 行内有 `sessionId` 或 `message.role` → **Claude Code**
- Codex 的 `.jsonl.zst` 压缩档会自动解压（优先 `zstandard` 模块，回退 `zstd` 命令）

识别失败时用 `--format cc|codex` 强制。

## session 定位规则

位置参数按以下顺序解析：存在的文件路径 → 直接用；含 glob 字符 → 展开；
否则视为 session id（前缀），在 `~/.claude/projects` 与 `~/.codex/sessions`
递归搜索 `*<token>*.jsonl(.zst)`。自定义搜索目录用 `--roots`。

多个 session 可一次传入（例如 CC + Codex 各一个），输出会合并且按 agent 标注来源。

## 典型工作流：额度耗尽后切换 agent

1. CC 撞额度 → 找到其 session id（CC 界面可见，或 `ls -t ~/.claude/projects/*/`）
2. `python3 scripts/handoff_gen.py <id> -o HANDOFF.md`
3. 在同一 worktree 启动接手 agent（例如在同一目录新开一个终端并启动目标 agent），首条 prompt 让它读 `HANDOFF.md`

## 已知限制（接手方须知）

- "已改文件"对 Codex 是尽力而为：经 shell 命令（sed/echo 重定向等）改的文件不会被检出，务必对照 `git status` / `git diff`
- 第 4 段只是"最近输出"，不是语义级的"关键决策"提炼；需要精炼摘要时，把本输出再喂给一个有额度的模型总结（那一步才花额度）
- 若 session 被 resume 产生了多份文件，把它们都传进来，脚本按时间戳合并
