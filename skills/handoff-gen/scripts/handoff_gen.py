#!/usr/bin/env python3
"""handoff_gen — 从 Claude Code 或 Codex CLI 的 session 记录生成结构化交接 markdown。

纯本地解析，不调用任何模型，不消耗额度。支持:
  - Claude Code: ~/.claude/projects/<hash>/<session-id>.jsonl
  - Codex CLI:   ~/.codex/sessions/YYYY/MM/DD/rollout-<ts>-<uuid>.jsonl[.zst]

用法（位置参数既可以是文件路径，也可以是 session id / id 前缀）:
    handoff_gen.py <session-id-or-path> [...] [选项]
    handoff_gen.py 019c9c21                       # 按 id 前缀在默认目录搜
    handoff_gen.py ~/.claude/projects/x/abc.jsonl # 直接给路径
    handoff_gen.py --latest cc                    # 最近一个 CC session
    handoff_gen.py --latest codex                 # 最近一个 Codex session
    handoff_gen.py --latest any                   # 两边取最近

选项:
    -o, --out FILE   写入文件；不给则打印到 stdout（方便调用方 agent 直接读）
    --format {auto,cc,codex}  强制格式（默认 auto，逐文件探测）
    --last N         "最近推理"段保留最近 N 条 assistant 文本（默认 6，0=全部）
    --thinking       包含 thinking/reasoning 块（默认不含）
    --full-text      不截断
    --roots DIR ...  额外的搜索根目录（默认 ~/.claude/projects 和 ~/.codex/sessions）
    --json           以 JSON 输出 {markdown, meta}（给程序化调用方）
"""
import argparse
import glob
import io
import json
import os
import re
import subprocess
import sys
from datetime import datetime

CC_EDIT_TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit"}
TRUNC = 800
PATCH_FILE_RE = re.compile(r"\*\*\* (?:Update|Add|Delete) File: (.+)")

CC_ROOT = os.path.expanduser("~/.claude/projects")
CODEX_ROOT = os.path.expanduser("~/.codex/sessions")


# ---------- IO ----------

def read_lines(path):
    """读 JSONL，透明处理 .zst 压缩（优先 zstandard 模块，回退 zstd 命令）。"""
    if path.endswith(".zst"):
        try:
            import zstandard  # type: ignore
            with open(path, "rb") as f:
                data = zstandard.ZstdDecompressor().stream_reader(f).read()
            return io.StringIO(data.decode("utf-8", "replace")).readlines()
        except ImportError:
            try:
                out = subprocess.run(["zstd", "-dc", path], capture_output=True, check=True)
                return out.stdout.decode("utf-8", "replace").splitlines()
            except (OSError, subprocess.CalledProcessError):
                print(f"warn: 无法解压 {path}（缺 zstandard 模块和 zstd 命令），已跳过", file=sys.stderr)
                return []
    with open(path, encoding="utf-8") as f:
        return f.readlines()


def load_rows(path):
    rows = []
    for ln in read_lines(path):
        ln = ln.strip()
        if not ln:
            continue
        try:
            rows.append(json.loads(ln))
        except json.JSONDecodeError:
            continue
    return rows


# ---------- 格式探测与 session 定位 ----------

def detect_format(rows):
    for r in rows[:20]:
        t = r.get("type")
        if t in ("session_meta", "response_item", "event_msg", "turn_context"):
            return "codex"
        if "sessionId" in r or (isinstance(r.get("message"), dict) and "role" in r["message"]):
            return "cc"
    return "unknown"


def resolve_sessions(tokens, roots):
    """把 token 解析成文件列表：存在的路径直接用；否则当 session id（前缀）搜。"""
    paths = []
    for tok in tokens:
        expanded = os.path.expanduser(tok)
        hits = sorted(glob.glob(expanded)) if any(c in tok for c in "*?[") else []
        if hits:
            paths.extend(hits)
            continue
        if os.path.isfile(expanded):
            paths.append(expanded)
            continue
        found = []
        for root in roots:
            found += glob.glob(os.path.join(root, "**", f"*{tok}*.jsonl"), recursive=True)
            found += glob.glob(os.path.join(root, "**", f"*{tok}*.jsonl.zst"), recursive=True)
        if not found:
            print(f"warn: 未找到匹配 '{tok}' 的 session 文件", file=sys.stderr)
        paths.extend(sorted(found))
    # 去重保序
    seen, out = set(), []
    for p in paths:
        if p not in seen:
            seen.add(p)
            out.append(p)
    return out


def peek_cwd(path):
    """读文件头几行拿 session 的 cwd（CC 行内 cwd 字段 / Codex session_meta.payload.cwd）。"""
    try:
        if path.endswith(".zst"):
            head = read_lines(path)[:8]
        else:
            import itertools
            with open(path, "r", encoding="utf-8", errors="replace") as fh:
                head = list(itertools.islice(fh, 8))
        for ln in head:
            try:
                r = json.loads(ln)
            except json.JSONDecodeError:
                continue
            if r.get("cwd"):
                return r["cwd"]
            p = r.get("payload") or {}
            if r.get("type") == "session_meta" and p.get("cwd"):
                return p["cwd"]
    except OSError:
        pass
    return None


def latest_session(kind, roots, cwd_filter=None):
    pats = []
    if kind in ("cc", "any"):
        pats.append(os.path.join(CC_ROOT, "**", "*.jsonl"))
    if kind in ("codex", "any"):
        pats.append(os.path.join(CODEX_ROOT, "**", "rollout-*.jsonl*"))
    for root in roots:
        pats.append(os.path.join(root, "**", "*.jsonl*"))
    cands = []
    for p in pats:
        cands += glob.glob(p, recursive=True)
    cands = [c for c in cands
             if c.endswith((".jsonl", ".jsonl.zst")) and "/subagents/" not in c.replace(os.sep, "/")]
    cands.sort(key=os.path.getmtime, reverse=True)
    if cwd_filter:
        want = os.path.realpath(os.path.expanduser(cwd_filter))
        for c in cands:
            got = peek_cwd(c)
            if got and os.path.realpath(got) == want:
                return c
        return None
    return cands[0] if cands else None


# ---------- 通用中间结构 ----------

class Extract:
    def __init__(self):
        self.session = ""
        self.branch = ""
        self.cwd = ""
        self.agent = ""
        self.human = []            # 用户请求文本
        self.edited = {}           # path -> count（保序）
        self.todos = None          # [{content,status}]，取最后一次
        self.assistant = []        # (ts, text)
        self.first_ts = ""
        self.last_ts = ""
        self.n_rows = 0

    def note_ts(self, ts):
        if ts:
            if not self.first_ts:
                self.first_ts = ts
            self.last_ts = ts

    def touch(self, fp):
        if fp:
            self.edited[fp] = self.edited.get(fp, 0) + 1


def trunc(s, n, full):
    if full or len(s) <= n:
        return s
    return s[:n].rstrip() + " …[截断]"


# ---------- Claude Code 解析 ----------

def cc_blocks(msg):
    c = msg.get("content")
    if isinstance(c, str):
        return [{"type": "text", "text": c}]
    return c if isinstance(c, list) else []


def parse_cc(rows, include_thinking):
    ex = Extract()
    ex.agent = "Claude Code"
    for row in rows:
        ex.n_rows += 1
        ts = row.get("timestamp", "")
        ex.note_ts(ts)
        ex.session = row.get("sessionId", ex.session)
        ex.branch = row.get("gitBranch", ex.branch)
        ex.cwd = row.get("cwd", ex.cwd)
        msg = row.get("message") or {}
        role = msg.get("role")
        bl = cc_blocks(msg)

        if role == "user" and not any(
            isinstance(b, dict) and b.get("type") == "tool_result" for b in bl
        ):
            txt = "\n".join(
                b["text"].strip() for b in bl
                if isinstance(b, dict) and b.get("type") == "text" and b.get("text", "").strip()
            )
            if txt and not txt.startswith("<"):  # 跳过注入的 system-reminder 等标签体
                ex.human.append(txt)

        if role == "assistant":
            texts = []
            for b in bl:
                if not isinstance(b, dict):
                    continue
                t = b.get("type")
                if t == "tool_use":
                    name = b.get("name", "")
                    inp = b.get("input") or {}
                    if name in CC_EDIT_TOOLS:
                        ex.touch(inp.get("file_path") or inp.get("notebook_path"))
                    elif name == "TodoWrite" and isinstance(inp.get("todos"), list):
                        ex.todos = inp["todos"]
                elif t == "text" and b.get("text", "").strip():
                    texts.append(b["text"].strip())
                elif t == "thinking" and include_thinking and b.get("thinking", "").strip():
                    texts.append("[thinking] " + b["thinking"].strip())
            if texts:
                ex.assistant.append((ts, "\n".join(texts)))
    return ex


# ---------- Codex 解析 ----------

def parse_codex(rows, include_thinking):
    ex = Extract()
    ex.agent = "Codex"
    for row in rows:
        ex.n_rows += 1
        ts = row.get("timestamp", "")
        ex.note_ts(ts)
        t = row.get("type")
        p = row.get("payload") or {}

        if t == "session_meta":
            ex.session = p.get("id", ex.session)
            ex.cwd = p.get("cwd", ex.cwd)
            git = p.get("git") or {}
            ex.branch = git.get("branch") or p.get("git_branch") or ex.branch

        elif t == "event_msg":
            pt = p.get("type")
            if pt == "user_message" and p.get("message", "").strip():
                m = p["message"].strip()
                if not m.startswith("<"):  # 过滤 environment_context / user_instructions 注入
                    ex.human.append(m)
            elif pt == "agent_message" and p.get("message", "").strip():
                ex.assistant.append((ts, p["message"].strip()))
            elif pt == "agent_reasoning" and include_thinking:
                txt = p.get("text") or p.get("message") or ""
                if txt.strip():
                    ex.assistant.append((ts, "[reasoning] " + txt.strip()))

        elif t == "response_item":
            pt = p.get("type")
            if pt == "function_call":
                name = p.get("name", "")
                args_raw = p.get("arguments", "")
                if name == "update_plan":
                    try:
                        plan = (json.loads(args_raw) or {}).get("plan")
                        if isinstance(plan, list):
                            ex.todos = [
                                {"content": s.get("step", ""), "status": s.get("status", "")}
                                for s in plan
                            ]
                    except (json.JSONDecodeError, AttributeError):
                        pass
                # apply_patch 直接调用，或 shell 命令里内嵌 apply_patch heredoc:
                # 都从 arguments 文本里抓 "*** Update/Add/Delete File:" 标记。
                # arguments 是 JSON 套 JSON：先解内层拿真实换行；失败则还原转义换行。
                patch_text = args_raw
                try:
                    inner = json.loads(args_raw)
                    if isinstance(inner, dict):
                        patch_text = "\n".join(
                            v for v in inner.values() if isinstance(v, str)
                        )
                except (json.JSONDecodeError, TypeError):
                    patch_text = args_raw.replace("\\n", "\n")
                for m in PATCH_FILE_RE.finditer(patch_text):
                    ex.touch(m.group(1).strip())
            # event_msg 缺席时的兜底：从 response_item message 抽文本
            elif pt == "message":
                role = p.get("role")
                txt = "\n".join(
                    c.get("text", "").strip()
                    for c in (p.get("content") or [])
                    if isinstance(c, dict)
                    and c.get("type") in ("input_text", "output_text")
                    and c.get("text", "").strip()
                )
                if not txt:
                    continue
                if role == "user" and not txt.startswith("<") and txt not in ex.human:
                    ex.human.append(txt)
                elif role == "assistant" and (ts, txt) not in ex.assistant[-3:]:
                    # event_msg.agent_message 通常已覆盖；只补漏，避免重复
                    if not any(a[1] == txt for a in ex.assistant[-5:]):
                        ex.assistant.append((ts, txt))
    return ex


# ---------- 渲染 ----------

def render(extracts, args):
    out = []
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    heads = " + ".join(
        f"{e.agent} {e.session[:8] if e.session else '?'}" for e in extracts
    )
    out.append(f"# Handoff — {heads}")
    out.append("")
    out.append(f"- 生成时间: {now}（本地解析，未消耗额度）")
    for e in extracts:
        out.append(
            f"- [{e.agent}] 分支: `{e.branch or '?'}` · 目录: `{e.cwd or '?'}`"
            f" · 记录 {e.n_rows} 条 · 最后活动 {e.last_ts or '?'}"
        )
    out.append("")

    out.append("## 1. 任务 / 用户请求")
    any_h = False
    for e in extracts:
        for h in e.human:
            out.append(f"- {trunc(h.splitlines()[0], 200, args.full_text)}")
            any_h = True
    if not any_h:
        out.append("- （无）")
    out.append("")

    out.append("## 2. 已改文件")
    merged = {}
    for e in extracts:
        for fp, n in e.edited.items():
            merged[fp] = merged.get(fp, 0) + n
    if merged:
        for fp, n in merged.items():
            out.append(f"- `{fp}`" + (f" ×{n}" if n > 1 else ""))
    else:
        out.append("- （未检出编辑记录；Codex 若经 shell 改文件可能漏检，请对照 `git status`）")
    out.append("")

    out.append("## 3. 未完成项（最后一次 plan/todo）")
    todos = None
    for e in extracts:
        if e.todos:
            todos = e.todos  # 后一个 session 覆盖
    if todos:
        doing = [t for t in todos if t.get("status") == "in_progress"]
        pending = [t for t in todos if t.get("status") == "pending"]
        done = [t for t in todos if t.get("status") == "completed"]
        for t in doing:
            out.append(f"- [~] 进行中: {t.get('content', '')}")
        for t in pending:
            out.append(f"- [ ] 待办: {t.get('content', '')}")
        if done:
            out.append(f"- （已完成 {len(done)} 项，略）")
    else:
        out.append("- （无 plan/todo 记录，需人工确认进度）")
    out.append("")

    out.append("## 4. 关键决策 / 最近推理")
    out.append("> 机器无法可靠判定“关键决策”，以下为最近的 assistant 输出，供接手方 skim。")
    out.append("")
    for e in extracts:
        recent = e.assistant[-args.last:] if args.last > 0 else e.assistant
        for ts, txt in recent:
            out.append(f"### [{e.agent}] {ts}")
            out.append(trunc(txt, TRUNC, args.full_text))
            out.append("")
    return "\n".join(out).rstrip() + "\n"


# ---------- main ----------

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("sessions", nargs="*", help="session id / id 前缀 / 文件路径 / glob")
    ap.add_argument("--latest", choices=["cc", "codex", "any"])
    ap.add_argument("--cwd", nargs="?", const=".", default=None,
                    help="只取 cwd 匹配该目录的 session（配合 --latest；不带值=当前目录）")
    ap.add_argument("--format", choices=["auto", "cc", "codex"], default="auto")
    ap.add_argument("-o", "--out")
    ap.add_argument("--last", type=int, default=6)
    ap.add_argument("--thinking", action="store_true")
    ap.add_argument("--full-text", action="store_true")
    ap.add_argument("--roots", nargs="*", default=[])
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    roots = [CC_ROOT, CODEX_ROOT] + [os.path.expanduser(r) for r in args.roots]
    roots = [r for r in roots if os.path.isdir(r)] or [os.path.expanduser(r) for r in args.roots]

    # 零参数默认：取“当前目录里最近一个 session”（任一 agent）——撞额度后的最常见场景
    if not args.sessions and not args.latest:
        args.latest = "any"
        if args.cwd is None:
            args.cwd = "."
        print("info: 未指定 session，默认取当前目录最近一个 session（--latest any --cwd .）",
              file=sys.stderr)

    paths = []
    if args.latest:
        p = latest_session(args.latest, args.roots, cwd_filter=args.cwd)
        if not p:
            where = f"（cwd={os.path.realpath(os.path.expanduser(args.cwd))}）" if args.cwd else ""
            print(f"error: 未找到匹配的 session 文件{where}；"
                  f"可去掉 --cwd 或改用 session id", file=sys.stderr)
            sys.exit(1)
        paths.append(p)
    paths += resolve_sessions(args.sessions, roots)
    if not paths:
        print("error: 没有可用的 session（给 id/路径，或用 --latest）", file=sys.stderr)
        sys.exit(1)

    extracts = []
    for p in paths:
        rows = load_rows(p)
        if not rows:
            print(f"warn: {p} 无可解析记录，跳过", file=sys.stderr)
            continue
        fmt = args.format if args.format != "auto" else detect_format(rows)
        if fmt == "cc":
            extracts.append(parse_cc(rows, args.thinking))
        elif fmt == "codex":
            extracts.append(parse_codex(rows, args.thinking))
        else:
            print(f"warn: 无法识别 {p} 的格式，跳过（可用 --format 强制）", file=sys.stderr)

    if not extracts:
        print("error: 所有输入都无法解析", file=sys.stderr)
        sys.exit(1)

    md = render(extracts, args)
    if args.json:
        payload = json.dumps(
            {
                "markdown": md,
                "meta": [
                    {"agent": e.agent, "session": e.session, "branch": e.branch,
                     "cwd": e.cwd, "rows": e.n_rows, "last_ts": e.last_ts}
                    for e in extracts
                ],
            },
            ensure_ascii=False,
        )
        if args.out:
            with open(args.out, "w", encoding="utf-8") as f:
                f.write(payload)
        else:
            sys.stdout.write(payload)
        return

    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(md)
        print(f"已写入 {args.out}（{len(md)} 字符）", file=sys.stderr)
    else:
        sys.stdout.write(md)


if __name__ == "__main__":
    main()
