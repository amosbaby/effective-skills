#!/usr/bin/env python3
"""读桌面会话首轮请求的真实 prompt token(只读会话记录)。CLI 的 `claude -p` 量不到桌面:
桌面连接器开关、桌面自带的 anthropic-skills:* 只在桌面生效。

做法:新开桌面会话(同一模型、同一目录),第一句只发「<标记> 只回复 ok,不要调用任何工具」,
标记用不会撞车的 ASCII 串,如 ctx-probe-off-1。等它回完,再:
  python3 desktop_usage.py --find ctx-probe-off-1 [--find ctx-probe-off-2 ...] [--hours 6]
  python3 desktop_usage.py <会话.jsonl> ...                 直接给文件
输出每个会话:首轮 prompt token(input + cache 三项)、模型、是否桌面会话(记录里出现 mcp__ccd_ 工具即视为桌面;
不要用 entrypoint 字段,从桌面里跑的 claude -p 也会记成 claude-desktop)。
比较两种状态时每种至少 2 个会话,差值小于 2k 视为噪声。
"""
import glob, json, os, sys, time

KEYS = ('input_tokens', 'cache_creation_input_tokens', 'cache_read_input_tokens')


def first_usage(path):
    usage = model = None
    desktop = False
    with open(path, encoding='utf-8', errors='ignore') as f:
        for line in f:
            if 'mcp__ccd_' in line:
                desktop = True
            if usage is None and '"assistant"' in line:
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if d.get('type') == 'assistant':
                    m = d.get('message') or {}
                    u = m.get('usage') or {}
                    usage, model = sum(u.get(k) or 0 for k in KEYS), m.get('model')
            if usage is not None and desktop:
                break
    return usage, model, desktop


def find(markers, hours):
    since = time.time() - hours * 3600
    root = os.path.expanduser('~/.claude/projects')
    hits = {}
    for p in glob.glob(os.path.join(root, '*', '*.jsonl')):
        if os.path.getmtime(p) < since:
            continue
        head = open(p, encoding='utf-8', errors='ignore').read(200000)
        for mk in markers:
            if mk in head:
                hits.setdefault(mk, []).append(p)
    return hits


def main():
    a = sys.argv[1:]
    if not a:
        sys.exit(__doc__)
    hours = 6.0
    if '--hours' in a:
        i = a.index('--hours'); hours = float(a[i + 1]); del a[i:i + 2]
    markers = [a[i + 1] for i, x in enumerate(a) if x == '--find' and i + 1 < len(a)]
    files = [x for i, x in enumerate(a) if x != '--find' and (i == 0 or a[i - 1] != '--find')]
    rows = []
    if markers:
        hits = find(markers, hours)
        for mk in markers:
            ps = hits.get(mk) or []
            if not ps:
                rows.append({'marker': mk, 'error': '近 %g 小时内没找到含该标记的会话记录' % hours})
            for p in ps:
                u, m, d = first_usage(p)
                rows.append({'marker': mk, 'file': os.path.basename(p), 'prompt_tokens': u, 'model': m, 'desktop': d})
    for p in files:
        u, m, d = first_usage(p)
        rows.append({'file': os.path.basename(p), 'prompt_tokens': u, 'model': m, 'desktop': d})
    print(json.dumps(rows, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
