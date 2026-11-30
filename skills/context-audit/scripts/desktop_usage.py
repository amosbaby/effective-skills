#!/usr/bin/env python3
"""读桌面会话首轮请求的真实 prompt token(只读会话记录)。CLI 的 `claude -p` 量不到桌面:
桌面连接器开关、桌面自带的 anthropic-skills:* 只在桌面生效。

做法:新开桌面会话(同一模型、同一目录),第一句只发「<标记> 只回复 ok,不要调用任何工具」,
标记用不会撞车的 ASCII 串,如 ctx-probe-off-1。等它回完,再:
  python3 desktop_usage.py --find ctx-probe-off-1 [--find ctx-probe-off-2 ...] [--hours 6]
  python3 desktop_usage.py <会话.jsonl> ...                 直接给文件
只认「标记出现在该会话第一条用户消息里」的会话,避免把引用过标记的普通会话当成探针。
输出每个会话:开始时间、首轮 prompt token(input + cache 三项)、模型、是否桌面会话
(记录里出现 mcp__ccd_ 工具即视为桌面;不要用 entrypoint 字段,从桌面里跑的 claude -p 也会记成 claude-desktop)。
若探针早于最近一次配置改动(变更日志最后一批,或 settings.json 的修改时间,取较晚者;后者能发现流程外改动),
会提示「探针早于最近一次配置改动」——它测的是旧配置。时间一律按本地时间输出。
比较两种状态时每种至少 2 个会话,差值小于 2k 视为噪声。
"""
import glob, json, os, sys, time

KEYS = ('input_tokens', 'cache_creation_input_tokens', 'cache_read_input_tokens')
cfg = os.path.expanduser(os.environ.get('CLAUDE_CONFIG_DIR', '~/.claude'))


def text_of(msg):
    c = (msg or {}).get('content')
    if isinstance(c, str):
        return c
    return ' '.join(x.get('text', '') for x in c or [] if isinstance(x, dict))


def scan(path):
    """返回 (开始时间, 首条用户消息文本, 首轮用量, 模型, 是否桌面)。"""
    start = first_user = usage = model = None
    desktop = False
    with open(path, encoding='utf-8', errors='ignore') as f:
        for line in f:
            if 'mcp__ccd_' in line:
                desktop = True
            if usage is not None and first_user is not None and desktop:
                break
            try:
                d = json.loads(line)
            except ValueError:
                continue
            start = start or d.get('timestamp')
            if d.get('type') == 'user' and first_user is None and not d.get('isMeta'):
                first_user = text_of(d.get('message'))
            if d.get('type') == 'assistant' and usage is None:
                m = d.get('message') or {}
                u = m.get('usage') or {}
                usage, model = sum(u.get(k) or 0 for k in KEYS), m.get('model')
    return start, first_user or '', usage, model, desktop


def last_change_ts():
    ts = []
    try:
        rows = [json.loads(l) for l in open(os.path.join(cfg, 'skills-archive', 'context-audit-changes.jsonl'),
                                            encoding='utf-8') if l.strip()]
        ts = [r.get('ts') for r in rows if r.get('tag') in ('change', 'undo') and r.get('ts')]
    except (OSError, ValueError):
        pass
    st = os.path.realpath(os.path.join(cfg, 'settings.json'))
    if os.path.exists(st):
        ts.append(time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(os.path.getmtime(st))))
    return max(ts) if ts else None


def to_local(iso):
    import calendar
    t = calendar.timegm(time.strptime(iso[:19], '%Y-%m-%dT%H:%M:%S'))   # 记录里是 UTC
    return time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(t))


def row(path, marker=None):
    start, first, u, m, d = scan(path)
    local = to_local(start) if start else None
    r = {'file': os.path.basename(path), 'started_local': local, 'prompt_tokens': u, 'model': m, 'desktop': d}
    if marker:
        r['marker'] = marker
    lc = last_change_ts()
    if lc and local:
        if local < lc:
            r['warning'] = '探针早于最近一次配置改动(%s),测的是旧配置' % lc
    return r, first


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
        since = time.time() - hours * 3600
        cands = [p for p in glob.glob(os.path.join(cfg, 'projects', '*', '*.jsonl')) if os.path.getmtime(p) >= since]
        for mk in markers:
            found = 0
            for p in cands:
                r, first = row(p, mk)
                if mk in first:
                    rows.append(r); found += 1
            if not found:
                rows.append({'marker': mk, 'error': '近 %g 小时内没有第一条用户消息含该标记的会话' % hours})
    for p in files:
        rows.append(row(p)[0])
    rows.sort(key=lambda r: r.get('started_local') or '')
    print(json.dumps(rows, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
