#!/usr/bin/env python3
"""多维度查重复(只读;只打印名字与分组,绝不打印 MCP 的命令/参数/env/URL)。

  1. 同内容不同名:SKILL.md 正文(去掉 frontmatter、压缩空白)相同但调用名不同的 skill
  2. command 与 skill 同名:~/.claude/commands/*.md 与 skill 同名(会互相抢 `/` 菜单与路由)
  3. 多个 MCP 启动同一个包 / 指向同一主机:按「包名或可执行名」或 URL 主机分组,只输出 server 名

用法: python3 dupes.py [plugin_list.json]
  plugin_list.json 可选,为 `claude plugin list --json` 的落盘文件;给了就额外扫已安装 plugin 的
  skills/ 与 .mcp.json(只扫 installPath,不扫缓存里的旧版本)。
"""
import glob, hashlib, json, os, re, sys
from urllib.parse import urlparse

cfg = os.path.expanduser(os.environ.get('CLAUDE_CONFIG_DIR', '~/.claude'))
home_json = (os.path.join(cfg, '.claude.json') if os.environ.get('CLAUDE_CONFIG_DIR')
             else os.path.expanduser('~/.claude.json'))
LAUNCHERS = {'npx', 'bunx', 'uvx', 'pnpm', 'dlx', 'yarn', 'pipx', 'node', 'python', 'python3',
             'uv', 'deno', 'docker', 'run', 'exec', 'tool'}


def load(p):
    try:
        with open(p, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def body_hash(path):
    try:
        t = open(path, encoding='utf-8', errors='ignore').read()
    except OSError:
        return None
    if t.startswith('---'):
        parts = t.split('---', 2)
        t = parts[2] if len(parts) == 3 else t
    t = re.sub(r'\s+', ' ', t).strip()
    return hashlib.sha1(t.encode()).hexdigest() if len(t) > 40 else None


def skill_dirs(plugins):
    out = []   # (调用名, SKILL.md 路径)
    for p in glob.glob(os.path.join(cfg, 'skills', '**', 'SKILL.md'), recursive=True):
        rel = os.path.relpath(os.path.dirname(p), cfg).split(os.sep)
        if '.trash' in rel or 'skills-archive' in rel:
            continue
        synced = len(rel) >= 4 and rel[1] == 'synced'
        out.append((('anthropic-skills:' if synced else '') + rel[-1], p))
    for pl in plugins:
        root, pid = pl.get('installPath') or '', (pl.get('id') or '').split('@')[0]
        for p in glob.glob(os.path.join(root, 'skills', '*', 'SKILL.md')):
            out.append(('%s:%s' % (pid, os.path.basename(os.path.dirname(p))), p))
        if root and os.path.isfile(os.path.join(root, 'SKILL.md')):   # @synced 单 skill plugin:SKILL.md 在根目录
            out.append(('%s:%s' % (pid, pid), os.path.join(root, 'SKILL.md')))
    return out


def mcp_key(v):
    """返回分组键;只用于内部比较,不输出。"""
    v = v or {}
    url = v.get('url')
    if url:
        return 'url:' + (urlparse(url).hostname or '')
    cmd = os.path.basename(str(v.get('command') or ''))
    args = [str(x) for x in (v.get('args') or [])]
    if cmd in LAUNCHERS:
        for x in args:
            if not x.startswith('-') and os.path.basename(x) not in LAUNCHERS:
                return 'pkg:' + re.sub(r'@[^/@]*$', '', os.path.basename(x))   # 去掉 @版本
    return 'cmd:' + cmd if cmd else None


def main():
    plugins = load(sys.argv[1]) if len(sys.argv) > 1 else []
    plugins = [p for p in plugins if isinstance(p, dict) and p.get('enabled', True)]

    # 1. 同内容不同名
    groups = {}
    skills = skill_dirs(plugins)
    for name, p in skills:
        h = body_hash(p)
        if h:
            groups.setdefault(h, set()).add(name)
    same_content = sorted(sorted(v) for v in groups.values() if len(v) > 1)

    # 2. command 与 skill 同名
    bare = {}
    for name, _ in skills:
        bare.setdefault(name.split(':')[-1], set()).add(name)
    cmds = [os.path.splitext(os.path.basename(p))[0]
            for p in glob.glob(os.path.join(cfg, 'commands', '**', '*.md'), recursive=True)]
    cmd_clash = sorted({c: sorted(bare[c]) for c in cmds if c in bare}.items())

    # 3. MCP 同包 / 同主机
    servers = {}
    for k, v in ((load(home_json).get('mcpServers')) or {}).items():
        servers['user:' + k] = v
    for pl in plugins:
        m = load(os.path.join(pl.get('installPath') or '', '.mcp.json'))
        for k, v in ((m.get('mcpServers') if 'mcpServers' in m else m) or {}).items():
            if isinstance(v, dict):
                servers['plugin:%s:%s' % ((pl.get('id') or '').split('@')[0], k)] = v
    by = {}
    for name, v in servers.items():
        key = mcp_key(v)
        if key:
            by.setdefault(key, []).append(name)
    mcp_same = [sorted(v) for v in by.values() if len(v) > 1]

    print(json.dumps({
        'same_content_diff_name': same_content,
        'command_vs_skill_same_name': [{'command': c, 'skills': s} for c, s in cmd_clash],
        'mcp_same_package_or_host': mcp_same,
        'scanned': {'skills': len(skills), 'commands': len(cmds), 'mcp_servers': len(servers)},
        'note': 'claude.ai 连接器与桌面内置服务不在本地配置里,不参与第 3 项;同名多份另见 inventory 的 copies 与第 5 步 md5 对比',
    }, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
