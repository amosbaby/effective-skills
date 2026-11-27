#!/usr/bin/env bash
# effective-skills 安装脚本：把本仓库 skills/ 下的 skill 复制（或软链）到 Claude Code 的 skills 目录。
# 只从本仓库的 skills/ 目录取；默认不覆盖已存在的同名 skill。
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SRC_ROOT="$SCRIPT_DIR/skills"
DEST="${HOME}/.claude/skills"
MODE="copy"      # copy | link
FORCE=0
ALL=0
LIST=0
NAMES=()

usage() {
  cat <<'EOF'
用法:
  ./install.sh --list                       列出可安装的 skill
  ./install.sh --all [选项]                 安装全部
  ./install.sh <name> [<name>...] [选项]    安装指定的 skill

选项:
  --dest <dir>   目标目录，默认 ~/.claude/skills（项目级用 <项目>/.claude/skills）
  --link         用软链代替复制（git pull 后自动更新；不要删除本仓库）
  --force        目标已存在时覆盖（默认跳过并提示）
  -h, --help     显示本说明

name 只允许小写字母、数字和连字符。
EOF
}

die() { echo "错误: $*" >&2; exit 1; }

valid_name() { [[ "$1" =~ ^[a-z0-9-]+$ ]] && [[ "$1" != -* ]]; }

list_skills() {
  local d n
  for d in "$SRC_ROOT"/*/; do
    [ -f "${d}SKILL.md" ] || continue
    n="$(basename "$d")"
    valid_name "$n" && [ ! -L "${d%/}" ] && echo "$n"
  done
}

describe() {
  # 取 frontmatter 里 description 的首行，截断显示
  sed -n 's/^description: *//p' "$SRC_ROOT/$1/SKILL.md" | head -n1 | LC_ALL=en_US.UTF-8 cut -c1-80
}

while [ $# -gt 0 ]; do
  case "$1" in
    --list) LIST=1 ;;
    --all) ALL=1 ;;
    --link) MODE="link" ;;
    --force) FORCE=1 ;;
    --dest)
      [ $# -ge 2 ] || die "--dest 需要一个目录参数"
      [ -n "$2" ] || die "--dest 不能为空"
      DEST="$2"; shift ;;
    -h|--help) usage; exit 0 ;;
    -*) usage >&2; die "未知选项: $1" ;;
    *) NAMES+=("$1") ;;
  esac
  shift
done

[ -d "$SRC_ROOT" ] || die "找不到 $SRC_ROOT，请在 clone 下来的仓库里运行本脚本"

if [ "$LIST" -eq 1 ]; then
  while IFS= read -r n; do
    printf '%-28s %s\n' "$n" "$(describe "$n")"
  done < <(list_skills)
  exit 0
fi

if [ "$ALL" -eq 1 ] && [ "${#NAMES[@]}" -gt 0 ]; then
  die "--all 不能和具体 skill 名同时使用"
fi
if [ "$ALL" -eq 0 ] && [ "${#NAMES[@]}" -eq 0 ]; then
  usage >&2
  exit 1
fi

if [ "$ALL" -eq 1 ]; then
  NAMES=()
  while IFS= read -r n; do NAMES+=("$n"); done < <(list_skills)
  [ "${#NAMES[@]}" -gt 0 ] || die "skills/ 下没有可安装的 skill"
fi

# 先整体校验名字，任何一个不合法就不动手
for n in "${NAMES[@]}"; do
  valid_name "$n" || die "非法的 skill 名: '$n'（只允许 [a-z0-9-]）"
  [ -f "$SRC_ROOT/$n/SKILL.md" ] && [ ! -L "$SRC_ROOT/$n" ] || die "仓库里没有这个 skill: $n（用 --list 查看）"
done

CREATED=0; [ -d "$DEST" ] || CREATED=1
mkdir -p -- "$DEST"
DEST_RAW="$DEST"
DEST="$(cd -- "$DEST" && pwd -P)"
SRC_REAL="$(cd -- "$SRC_ROOT" && pwd -P)"
# 目标目录不能是本仓库的 skills/ 本身或其内部，否则 --force 会删掉源码
case "$DEST/" in
  "$SRC_REAL"/*)
    # 刚由本次运行创建出来的空目录要清掉，避免在仓库里留下垃圾目录
    [ "$CREATED" -eq 1 ] && rmdir -- "$DEST_RAW" 2>/dev/null || true
    die "--dest 不能指向本仓库的 skills/ 目录或其内部: $DEST" ;;
esac

installed=0; skipped=0
for n in "${NAMES[@]}"; do
  src="$SRC_ROOT/$n"
  target="$DEST/$n"
  if [ -e "$target" ] || [ -L "$target" ]; then
    if [ "$FORCE" -ne 1 ]; then
      echo "跳过 $n：$target 已存在（确认要覆盖请加 --force）"
      skipped=$((skipped + 1))
      continue
    fi
    rm -rf -- "$target"
  fi
  if [ "$MODE" = "link" ]; then
    ln -s -- "$src" "$target"
    echo "已链接 $n -> $src"
  else
    cp -R -- "$src" "$target"
    echo "已复制 $n -> $target"
  fi
  installed=$((installed + 1))
done

echo "完成：安装 $installed 个，跳过 $skipped 个，目标目录 $DEST"
[ "$installed" -gt 0 ] && echo "提示：新开一个 Claude Code 会话后生效。"
exit 0
