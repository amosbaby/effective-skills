#!/usr/bin/env python3
"""统计窗口内 Skill / MCP 工具 / slash 命令的调用次数与会话数(只读)。
用法: python3 usage_scan.py [天数,默认30]
按 JSON 解析 message.content 里的 tool_use 块,不依赖键顺序;只统计真正的调用。"""
import os, re, sys, time, json, collections, datetime
from concurrent.futures import ProcessPoolExecutor

SLASH = re.compile(r'<command-name>/?([^<]+)</command-name>')


def scan(args):
    path, cutoff_iso = args
    sk, mc, sl = collections.Counter(), collections.Counter(), collections.Counter()
    first_ts, bad, days = None, 0, set()
    try:
        with open(path, 'r', errors='ignore') as f:
            for line in f:
                if '"tool_use"' not in line and '<command-name>' not in line:
                    continue
                try:
                    o = json.loads(line)
                except ValueError:
                    bad += 1
                    continue
                ts = o.get('timestamp') if isinstance(o, dict) else None
                if not ts or ts < cutoff_iso:
                    continue
                if first_ts is None or ts < first_ts:
                    first_ts = ts
                days.add(ts[:10])
                content = (o.get('message') or {}).get('content')
                if isinstance(content, str):
                    for x in SLASH.findall(content):
                        sl[x.strip()] += 1
                    continue
                for b in content or []:
                    if not isinstance(b, dict):
                        continue
                    if b.get('type') == 'tool_use':
                        n = b.get('name', '')
                        if n == 'Skill':
                            s = (b.get('input') or {}).get('skill')
                            if s:
                                sk[s] += 1
                        elif n.startswith('mcp__'):
                            mc[n] += 1
                    elif b.get('type') == 'text' and '<command-name>' in b.get('text', ''):
                        for x in SLASH.findall(b['text']):
                            sl[x.strip()] += 1
    except OSError:
        pass
    return os.path.basename(path), sk, mc, sl, first_ts, bad, days


def main():
    try:
        days = int(sys.argv[1]) if len(sys.argv) > 1 else 30
    except ValueError:
        sys.exit('用法: usage_scan.py [天数(整数,默认30)]')
    cfg = os.path.expanduser(os.environ.get('CLAUDE_CONFIG_DIR', '~/.claude'))
    base = os.path.join(cfg, 'projects')
    now = time.time()
    cutoff_iso = datetime.datetime.fromtimestamp(
        now - days * 86400, datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S')
    files = [(os.path.join(r, f), cutoff_iso)
             for r, _, fs in os.walk(base) for f in fs
             if f.endswith('.jsonl') and os.path.getmtime(os.path.join(r, f)) >= now - days * 86400]
    skill_c, skill_s = collections.Counter(), collections.defaultdict(set)
    mcp_c, mcp_s = collections.Counter(), collections.defaultdict(set)
    slash_c = collections.Counter()
    earliest, bad_total, active_days = None, 0, set()
    with ProcessPoolExecutor(max_workers=min(8, os.cpu_count() or 4)) as ex:
        for fname, sk, mc, sl, first_ts, bad, day_set in ex.map(scan, files, chunksize=10):
            bad_total += bad
            active_days |= day_set
            if first_ts and (earliest is None or first_ts < earliest):
                earliest = first_ts
            for k, v in sk.items():
                skill_c[k] += v; skill_s[k].add(fname)
            for k, v in mc.items():
                srv = k.split('__')[1]; mcp_c[srv] += v; mcp_s[srv].add(fname)
            for k, v in sl.items():
                slash_c[k] += v
    print(json.dumps({
        'window_days': days, 'files_scanned': len(files),
        'earliest_timestamp_seen': earliest, 'days_with_activity': len(active_days),
        'unparsable_lines': bad_total,
        'total_skill_calls': sum(skill_c.values()), 'total_mcp_calls': sum(mcp_c.values()),
        'skills': {k: {'calls': skill_c[k], 'sessions': len(skill_s[k])} for k in skill_c},
        'mcp_servers': {k: {'calls': mcp_c[k], 'sessions': len(mcp_s[k])} for k in mcp_c},
        'slash': dict(slash_c)}, ensure_ascii=False, indent=1))


if __name__ == '__main__':   # 必须保留:macOS 多进程会重新 import 本文件
    main()
