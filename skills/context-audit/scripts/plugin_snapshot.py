#!/usr/bin/env python3
"""保存 plugin 清单快照并与上一份比对(只读 plugin 清单,只记 id / scope / enabled / version)。

用法:
  (cd /tmp && claude plugin list --json > "$TMPDIR/plist.json" 2>/dev/null)
  python3 plugin_snapshot.py "$TMPDIR/plist.json"            保存快照并与上一份比对
  python3 plugin_snapshot.py "$TMPDIR/plist.json" --no-save  只比对不保存(复核时用)
  加 --inventory inv.json(inventory.py 的输出):另外列出「同名 anthropic-skills:x 已设 off/name-only,
  但 x@synced plugin 仍启用」的项——skillOverrides 管不到 plugin 版,它仍会在 CLI 加载。
快照位置:<配置目录>/skills-archive/plugin-snapshots/<YYYYmmdd-HHMMSS>.json(权限 600)。
用途:组织 / claude.ai 同步(`@synced`)可能随时新增或重新启用 plugin,把刚做的治理抵消;
每次审计开头和复核时各跑一次,报告里写出新增、消失、启停变化。
"""
import glob, json, os, sys, time

cfg = os.path.expanduser(os.environ.get('CLAUDE_CONFIG_DIR', '~/.claude'))
snap_dir = os.path.join(cfg, 'skills-archive', 'plugin-snapshots')


def slim(items):
    return {p['id']: {'scope': p.get('scope'), 'enabled': p.get('enabled', True), 'version': p.get('version')}
            for p in items if isinstance(p, dict) and p.get('id')}


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    try:
        cur = slim(json.load(open(sys.argv[1], encoding='utf-8')))
    except (OSError, ValueError):
        sys.exit('读不到 %s:应为 claude plugin list --json 的输出' % sys.argv[1])
    prev_files = sorted(glob.glob(os.path.join(snap_dir, '*.json')))
    prev, prev_name = {}, None
    if prev_files:
        prev_name = os.path.basename(prev_files[-1])
        prev = json.load(open(prev_files[-1], encoding='utf-8'))
    added = sorted(set(cur) - set(prev))
    removed = sorted(set(prev) - set(cur))
    both = set(cur) & set(prev)
    toggled = sorted('%s: %s -> %s' % (k, prev[k]['enabled'], cur[k]['enabled'])
                     for k in both if prev[k]['enabled'] != cur[k]['enabled'])
    bumped = sorted('%s: %s -> %s' % (k, prev[k].get('version'), cur[k].get('version'))
                    for k in both if prev[k].get('version') and prev[k].get('version') != cur[k].get('version'))
    paired = []
    if '--inventory' in sys.argv:
        i = sys.argv.index('--inventory')
        ov = (json.load(open(sys.argv[i + 1], encoding='utf-8')).get('skillOverrides') or {})
        for k, v in sorted(cur.items()):
            base = k.split('@')[0]
            o = ov.get('anthropic-skills:' + base)
            if k.endswith('@synced') and v['enabled'] and o in ('off', 'name-only'):
                paired.append('%s 仍启用,而 anthropic-skills:%s 已设 %s' % (k, base, o))
    saved = None
    if '--no-save' not in sys.argv:
        os.makedirs(snap_dir, exist_ok=True)
        saved = os.path.join(snap_dir, time.strftime('%Y%m%d-%H%M%S') + '.json')
        with open(saved, 'w', encoding='utf-8') as f:
            json.dump(cur, f, ensure_ascii=False, indent=1, sort_keys=True)
        os.chmod(saved, 0o600)
    first = prev_name is None
    print(json.dumps({
        'compared_with': prev_name or '(首次快照,没有可比对的上一份;下面不列新增)',
        'plugins': len(cur), 'enabled': sum(1 for v in cur.values() if v['enabled']),
        'added': [] if first else ['%s (%s, enabled=%s)' % (k, cur[k]['scope'], cur[k]['enabled']) for k in added],
        'removed': removed, 'enabled_changed': toggled, 'version_changed': bumped,
        'synced_plugin_vs_override': paired, 'saved': saved,
    }, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
