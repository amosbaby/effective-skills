---
name: pr-workflow
description: Use when Codex creates or updates a pull request it owns, handles review feedback or CI for that PR, or refreshes its PR description before delivery.
---

# Codex PR Workflow

## Scope

Apply this workflow only to PRs created by Codex for the user. Do not rewrite teammate-authored or other human-authored PRs, add a repository PR template, or impose this format on human workflows. If PR provenance is unclear, do not apply the policy automatically.

## Delivery Gate

Before creating or updating the PR body:

1. Resolve the actual base branch and review the final `base...HEAD` diff.
2. Read the current body, unresolved review threads, and newest CI checks for the current head.
3. Address actionable blockers in code first. Do not reply to or resolve review threads unless the user explicitly authorizes that GitHub write.
4. Remove claims invalidated by later code or review changes. Report pending or failing checks as pending or failing.
5. Write the description in Chinese, then re-read it against the final diff and latest verification results.

## Required Description

Use these five headings:

```markdown
## 背景
## 修改内容
## 为什么这样做
## 影响
## 验证
```

- Keep one focused change as short paragraphs or bullets.
- Use a comparison table for two or more parallel problems or behavior changes.
- Use Mermaid only when a multi-step state transition is materially clearer than prose.
- Separate user-visible and developer-visible impact when both exist.
- List only commands and checks actually run for the latest relevant change, including exact pending/failure state.

## Quick Reference

| Situation | Action |
| --- | --- |
| Review changed the implementation | Re-check diff, threads, checks, and body |
| CI ran before the last code change | Do not claim the final head passed |
| Two independent fixes | Prefer a compact comparison table |
| Thread is actionable | Fix locally; leave GitHub reply/resolution untouched without authorization |
| Human-authored PR | Do not enforce this workflow |

## Common Mistakes

- Copying commit logs instead of explaining intent.
- Assuming the base branch or CI state.
- Reporting an older successful run as verification of the current head.
- Leaving stale scope, impact, or test claims after review changes.
- Adding diagrams or implementation trivia that make the body longer without making it clearer.
