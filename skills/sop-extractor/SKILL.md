---
name: sop-extractor
description: Analyze recent Claude Code sessions across this project and extract a reusable SOP (decisions, optimizations, recurring fixes). Use when the user asks to summarize work patterns, build a playbook, or distill experience from past sessions.
---

# SOP Extractor

## When invoked

1. Run `bash ~/.claude/skills/sop-extractor/scripts/collect.sh [days]`（路径按实际安装位置调整；输出可能很大，先用 `| wc -c` 看体量，必要时缩小 days） to gather session JSONL from the last N days (default 7).
2. Parse user/assistant turns; ignore tool noise unless it shows a repeated failure→fix loop.
3. Group findings into four buckets:
   - **Decisions**: 选了什么方案、为什么、放弃了什么
   - **Optimizations**: 性能/可读性/流程上的改进
   - **Pitfalls**: 踩过两次以上的坑 + 规避方法
   - **Commands & snippets**: 反复使用的命令/正则/脚本
4. 只保留出现 ≥2 次或被用户明确认可的项；一次性的细节丢掉。
5. 输出到 `./SOP.md`，并在末尾追加一段"建议写入 CLAUDE.md 的硬规则"。写入前去掉密钥、token、邮箱等敏感内容，并提醒用户不要把 `SOP.md` 提交进公开仓库。
