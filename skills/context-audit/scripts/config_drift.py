#!/usr/bin/env python3
"""检测流程外的配置改动(只读:只看文件修改时间、文件名和变更日志,不读 settings.json 内容)。

用法:python3 config_drift.py
判断依据:
  - settings.json 的修改时间晚于变更日志(context-audit-changes.jsonl)最后一批的时间 → 有不经 set_overrides.py 的改动
    (可能是其他会话、/doctor、手工编辑、应用自身写入;这些改动 --undo 撤不了);
  - settings.json.bak-* 里不是 set_overrides.py 生成的备份(文件名不在变更日志里)→ 别的工具改过,列出名字和时间,
    还原时可用。
报告里写出结论;对比两次审计的数字时,先确认中间没有流程外改动,否则差值不能全算在本流程头上。
"""
import glob, json, os, time

cfg = os.path.expanduser(os.environ.get('CLAUDE_CONFIG_DIR', '~/.claude'))
path = os.path.realpath(os.path.join(cfg, 'settings.json'))
log_path = os.path.join(cfg, 'skills-archive', 'context-audit-changes.jsonl')


def fmt(t):
    return time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(t))


def main():
    try:
        rows = [json.loads(l) for l in open(log_path, encoding='utf-8') if l.strip()]
    except (OSError, ValueError):
        rows = []
    batches = [r for r in rows if r.get('tag') in ('change', 'undo') and r.get('ts')]
    last_ts = max((r['ts'] for r in batches), default=None)
    known = {os.path.basename(r.get('backup') or '') for r in batches}
    mtime = os.path.getmtime(path) if os.path.exists(path) else None
    drift = bool(mtime and (last_ts is None or fmt(mtime) > last_ts))
    others = []
    for b in sorted(glob.glob(path + '.bak*'), key=os.path.getmtime):
        name = os.path.basename(b)
        if name not in known:
            others.append('%s  %s' % (fmt(os.path.getmtime(b)), name))
    print(json.dumps({
        'settings_mtime': fmt(mtime) if mtime else None,
        'last_logged_batch': last_ts,
        'out_of_band_change_after_last_batch': drift,
        'note': ('settings.json 在最后一批之后被别的途径改过,这部分 --undo 撤不了' if drift
                 else '最后一批之后没有流程外改动(只看修改时间,同一秒内的改动分辨不出)'),
        'backups_not_from_set_overrides': others[-15:],
    }, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
