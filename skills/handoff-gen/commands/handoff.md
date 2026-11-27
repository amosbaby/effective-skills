---
description: 读取上一个 agent session（Codex/CC）的交接上下文并继续其未完成的工作
argument-hint: [session-id | 留空=当前目录最近的 session]
allowed-tools: Bash(python3 ~/.claude/skills/handoff-gen/scripts/handoff_gen.py:*), Bash(git status:*), Bash(git diff:*)
---

## 交接上下文（脚本本地生成，未消耗额度）

!`python3 ~/.claude/skills/handoff-gen/scripts/handoff_gen.py $ARGUMENTS 2>&1`

## 当前 git 状态（用于校验"已改文件"，Codex 经 shell 的改动脚本检不出）

!`git status --short 2>&1 | head -30`

---

请基于以上交接文档继续工作：

1. 对照 git status 核实"已改文件"一节，如有出入以 git 为准
2. 从"未完成项"中标记为「进行中」的任务接手，随后处理「待办」
3. 如"关键决策"中提到的技术方案与现有代码不一致，先说明差异再动手
4. 若交接文档信息不足以继续（如任务不明确），列出缺失信息并向我确认，不要猜
