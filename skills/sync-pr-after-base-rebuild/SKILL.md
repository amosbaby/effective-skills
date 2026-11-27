---
name: sync-pr-after-base-rebuild
description: Use when an existing GitHub PR must move to a release or base branch that was merged, deleted, recreated, rebased, or otherwise replaced, especially when old and new histories diverge or the current worktree contains unrelated changes. 中文触发：release 分支重建、PR 改 base、rebase 复杂则 merge、长期分支删除重建后同步 PR。
---

# Sync PR After Base Rebuild

## Overview

Synchronize the PR head to the replacement base without replaying old-base noise, overwriting concurrent work, or touching unrelated worktrees. Prefer rebase only when the intended replay set is provable; otherwise merge the new base into the PR head.

## Non-Negotiable Rules

- Stay read-only when the user asks only for analysis or a workflow.
- Never stash, reset, clean, or switch a dirty worktree. Reuse a clean PR worktree or create `.worktrees/pr-<number>-base-sync`.
- Validate the PR number as digits and branch names with `git check-ref-format --branch`; quote every derived value and never use `eval`.
- Never print raw remote URLs (`git remote -v` is forbidden); URLs may contain embedded credentials. Resolve remote names through trusted configuration and redact credentials inside the command pipeline before any output.
- Record exact old-head and new-base SHAs and create a local backup ref before rewriting history.
- Run rebase with `--no-update-refs`; user config must not move the backup ref.
- Rebase push: explicit `--force-with-lease=<head-ref>:<old-head-sha>`. Merge push: ordinary fast-forward push only. Never use bare `--force`.
- Push the synchronized head before changing the GitHub PR base.
- Do not inspect secret files (such as .env or credential files) or bypass hooks, authorization, branch protection, or failing tests.

## Workflow

### 1. Resolve Scope Read-Only

Run `git status --short --branch`, `git worktree list --porcelain`, and:

```bash
gh pr view <pr-number> --repo <owner/repo> \
  --json state,baseRefName,baseRefOid,headRefName,headRefOid,headRepositoryOwner,isCrossRepository,commits,url
```

Confirm the PR is open, identify the actual head repository/remote without exposing its raw URL, and state assumptions. For fork PRs, stop unless the writable head remote is unambiguous and its Git transport permission is verified.

### 2. Isolate and Pin the Inputs

Fetch the replacement base and `refs/pull/<number>/head` explicitly. Verify the fetched PR ref equals GitHub's recorded head SHA. Capture:

- `oldHeadSha`
- `newBaseSha`
- `headBranch`
- `baseBranch`

Create or reuse the isolated worktree at `oldHeadSha`; verify its `HEAD`, clean status, and lack of an in-progress rebase/merge before mutation. Create `backup/pr-<number>-before-base-rebuild-<stamp>` at `oldHeadSha`. Keep it until GitHub diff and CI are verified.

### 3. Classify the History

Inspect:

```bash
git merge-base <new-base-sha> <old-head-sha>
git rev-list --left-right --count <new-base-sha>...<old-head-sha>
git cherry -v <new-base-sha> <old-head-sha>
git log --graph --oneline --boundary <new-base-sha>...<old-head-sha>
git diff --stat <new-base-sha>...<old-head-sha>
```

Commit count is evidence, not the decision. Compare the candidate replay set with the PR's intended commits and files.

| Condition | Strategy |
| --- | --- |
| Replay set is the intended linear PR commits | `git rebase --no-update-refs <new-base-sha>` |
| Intended commits are a proven contiguous suffix | `git rebase --no-update-refs --onto <new-base-sha> <boundary-sha>` |
| Replay includes unrelated old-base commits or the boundary is uncertain | Merge fallback |

If the user explicitly requires a literal rebase attempt, do it only in the isolated worktree. Abort immediately when the first unrelated commit conflicts, conflicts repeat across old-base changes, or a resolution cannot preserve clear PR intent.

### 4. Resolve or Fall Back

During rebase, inspect `git rebase --show-current-patch`. Preserve new-base behavior and reapply the current PR commit's intent; do not globally select `ours` or `theirs`. Skip an empty commit only after proving patch equivalence.

For fallback, abort rebase and start again from `oldHeadSha`, then merge the base into the PR head:

```bash
git merge --no-ff --no-edit <new-base-sha>
```

Never merge the PR head into the base branch. Resolve semantic conflicts together with affected tests and current repository rules. If the PR diff still contains unexplained old-base changes, abort and request a new strategy such as a clean cherry-pick rebuild.

### 5. Validate the Candidate

Always run `git diff --check`, ensure no unmerged entries remain, and verify `newBaseSha` is an ancestor of `HEAD`.

- Rebase: use `git range-diff` against the original intended commit range.
- Merge: verify both `oldHeadSha` and `newBaseSha` are ancestors and inspect the merge parents/combined diff.
- Run affected tests, the repository's lint and type-check commands, and its delivery gate when proportionate. Treat dependency/worktree bootstrap failures separately from code failures; do not automatically run generation flows the repository or your organization forbids.

### 6. Recheck, Push, Then Retarget

Immediately before push, fetch again and stop if either the remote PR head or replacement base moved.

Rebase path:

```bash
git push <head-remote> HEAD:refs/heads/<head-branch> \
  --force-with-lease=refs/heads/<head-branch>:<old-head-sha>
```

Merge path, after proving `oldHeadSha` is an ancestor of `HEAD`:

```bash
git push <head-remote> HEAD:refs/heads/<head-branch>
```

Confirm GitHub sees the pushed head, then run `gh pr edit <number> --repo <owner/repo> --base <base-branch>`. Re-read the PR and verify base name, head SHA, file list, mergeability, and checks. Results are valid only for the recorded SHAs; later base movement can reintroduce conflicts.

## Final Report

Report PR/base/head names and SHAs, isolation location, selected strategy and reason, conflicts resolved, validation results, push mode, PR base update, merge/CI state, and confirmation that unrelated worktrees were untouched.

## Common Mistakes

| Mistake | Required correction |
| --- | --- |
| Plain rebase replays old-base commits | Prove a boundary or use merge fallback |
| Backup branch moves during rebase | Require `--no-update-refs` |
| Force-with-lease used for merge | Use ordinary fast-forward push |
| PR base changed before head push | Push and verify head first |
| Raw remote URLs printed during fork discovery | Use sanitized owner/repository mapping |
| GitHub was clean earlier | Recheck exact head/base SHAs now |
