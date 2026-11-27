#!/usr/bin/env bash
set -euo pipefail
DAYS=${1:-7}

# 1. 解析当前仓库共享的 git 目录，拿到所有 worktree
COMMON=$(git rev-parse --git-common-dir 2>/dev/null) || { echo "not a git repo" >&2; exit 1; }
REPO_ROOT=$(cd "$(dirname "$COMMON")" && pwd)

# 不用 mapfile：兼容 macOS 自带的 bash 3.2
WORKTREES=()
while IFS= read -r line; do WORKTREES+=("$line"); done < <(git worktree list --porcelain | awk '/^worktree /{print $2}')

# 2. Claude：把每个 worktree 对应的 hash 目录都扫一遍
CLAUDE_DIR="$HOME/.claude/projects"
for wt in "${WORKTREES[@]}"; do
  # Claude 把路径里所有非字母数字字符都替换成 -（不只是 /，例如 . 和 _ 也会）
  hash=$(printf '%s' "$wt" | sed 's|[^A-Za-z0-9]|-|g')
  dir="$CLAUDE_DIR/$hash"
  [ -d "$dir" ] || continue
  echo "===== Claude session: $wt ====="
  find "$dir" -name "*.jsonl" -mtime -"$DAYS" -print0 | xargs -0 cat
done

# 3. Codex：按 cwd 过滤（Codex 日志会记录当前路径）
CODEX_DIR="$HOME/.codex/sessions"
if [ -d "$CODEX_DIR" ]; then
  while IFS= read -r f; do
    # 取前 50 行看 cwd 是否指向本仓库任意 worktree
    # 按固定字符串匹配，避免路径里的 . 等被当成正则
    for wt in "${WORKTREES[@]}"; do
      if [ -n "$(head -n 50 "$f" | grep -F -m1 -- "$wt")" ]; then   # 放进 $(...)，避免 pipefail 下 SIGPIPE 误判
        echo "===== Codex session: $f ====="; cat "$f"; break
      fi
    done
  done < <(find "$CODEX_DIR" -name "*.jsonl" -mtime -"$DAYS")
fi
