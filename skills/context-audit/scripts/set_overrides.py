#!/usr/bin/env python3
"""受限写入器:只允许改 settings.json 的下列键,其他键一概不碰。
  对象键:skillOverrides / enabledPlugins(按子键改,值为 null = 删除该子键)
  标量键:skillListingBudgetFraction(0~1 的数)/ skillListingMaxDescChars(50~10000 的整数),值为 null = 删除该键
用法:
  python3 set_overrides.py '<JSON>'                 改动(一批)
  python3 set_overrides.py --history                列出每批:编号、时间、类型、动过的键(不含文件内容)
  python3 set_overrides.py --undo <编号>            撤销指定一批(只还原那批动过的键)
  python3 set_overrides.py --undo <编号> --only k1,k2   只撤那批里的部分键(键写成 顶层键.子键 或 标量键名)
  python3 set_overrides.py --undo-last              撤销最近一批未撤销的改动
  JSON 例: {"skillOverrides":{"foo":"off","bar":"name-only","baz":null},
            "enabledPlugins":{"x@mkt":false}, "skillListingMaxDescChars":300}
整批没有任何变化时不备份、不写文件、不记日志。
每次有变化都会:整份备份 settings.json(权限 600),并把「改动前的旧值」追加到
<配置目录>/skills-archive/context-audit-changes.jsonl,供撤销精确还原。
撤销某批时,若之后的批次也动过同一个键,会拒绝并列出那些批次(先撤后面的,或用 --only 避开)。"""
import json, os, sys, time, shutil, tempfile

MAPS = {'skillOverrides', 'enabledPlugins'}
SCALARS = {'skillListingBudgetFraction', 'skillListingMaxDescChars'}
SKILL_VALUES = {'on', 'name-only', 'user-invocable-only', 'off'}
MISSING = None   # 键不存在记为 null,撤销时删除

cfg_dir = os.path.expanduser(os.environ.get('CLAUDE_CONFIG_DIR', '~/.claude'))
path = os.path.realpath(os.path.join(cfg_dir, 'settings.json'))   # 跟随符号链接,写真实文件
log_dir = os.path.join(cfg_dir, 'skills-archive')
log_path = os.path.join(log_dir, 'context-audit-changes.jsonl')


def read_log():
    try:
        with open(log_path, encoding='utf-8') as f:
            return [json.loads(l) for l in f if l.strip()]
    except (OSError, ValueError):
        return []


def append_log(entry):
    os.makedirs(log_dir, exist_ok=True)
    with open(log_path, 'a', encoding='utf-8') as f:
        f.write(json.dumps(entry, ensure_ascii=False) + '\n')
    os.chmod(log_path, 0o600)


def check_scalar(k, v):
    if v is None:
        return
    if k == 'skillListingBudgetFraction' and not (isinstance(v, (int, float)) and not isinstance(v, bool) and 0 < v <= 1):
        sys.exit('skillListingBudgetFraction 必须是 0~1 之间的数或 null')
    if k == 'skillListingMaxDescChars' and not (isinstance(v, int) and not isinstance(v, bool) and 50 <= v <= 10000):
        sys.exit('skillListingMaxDescChars 必须是 50~10000 的整数或 null')


def keys_of(changes):
    out = []
    for top, kv in changes.items():
        if top in MAPS:
            out += ['%s.%s' % (top, k) for k in kv]
        else:
            out.append(top)
    return out


def apply(changes, tag, extra=None):
    if not isinstance(changes, dict) or not set(changes) <= MAPS | SCALARS:
        sys.exit('只允许键: %s' % sorted(MAPS | SCALARS))
    with open(path) as f:
        data = json.load(f)

    report, before = [], {}
    for top, kv in changes.items():
        if top in SCALARS:
            check_scalar(top, kv)
            old = data.get(top, MISSING)
            if old == kv:
                continue
            before[top] = old
            if kv is None:
                data.pop(top, None)
                report.append('- %s' % top)
            else:
                data[top] = kv
                report.append('%s = %s' % (top, kv))
            continue
        if not isinstance(kv, dict):
            sys.exit('%s 必须是对象' % top)
        cur = data.get(top) or {}
        for k, v in kv.items():
            if top == 'skillOverrides' and v is not None and not (isinstance(v, str) and v in SKILL_VALUES):
                sys.exit('非法值 %r(允许 %s)' % (v, sorted(SKILL_VALUES)))
            if top == 'enabledPlugins' and v is not None and not isinstance(v, bool):
                sys.exit('enabledPlugins 的值必须是 true/false/null')
            old = cur.get(k, MISSING)
            if old == v:
                continue
            before.setdefault(top, {})[k] = old
            if v is None:
                cur.pop(k, None)
                report.append('%s: - %s' % (top, k))
            else:
                cur[k] = v
                report.append('%s: %s = %s' % (top, k, v))
        if top in before or top in data:
            data[top] = cur

    if not report:
        print('(无变化,未写入、未记日志)')
        return None

    eid = '%s-%06d' % (time.strftime('%Y%m%d-%H%M%S'), int(time.time() * 1e6) % 1000000)
    bak = '%s.bak-%s' % (path, eid)
    shutil.copy2(path, bak)
    os.chmod(bak, 0o600)          # 备份里可能含 env 明文

    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), suffix='.tmp')
    with os.fdopen(fd, 'w') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write('\n')
    json.load(open(tmp))           # 校验合法
    os.chmod(tmp, os.stat(path).st_mode & 0o777)   # 保持原文件权限
    os.replace(tmp, path)

    after = {t: ({k: changes[t][k] for k in before[t]} if t in MAPS else changes[t]) for t in before}
    entry = {'id': eid, 'ts': time.strftime('%Y-%m-%d %H:%M:%S'), 'tag': tag, 'backup': bak,
             'before': before, 'after': after}
    entry.update(extra or {})
    append_log(entry)
    print('批次编号: %s' % eid)
    print('备份: %s' % bak)
    print('\n'.join(report))
    return eid


def pick(before, only):
    if not only:
        return before
    out = {}
    for top, kv in before.items():
        if top in MAPS:
            sub = {k: v for k, v in kv.items() if '%s.%s' % (top, k) in only}
            if sub:
                out[top] = sub
        elif top in only:
            out[top] = kv
    return out


def undo(target_id, only):
    log = read_log()
    undone = {e.get('undo_of') for e in log if e.get('tag') == 'undo-mark'}
    changes = [e for e in log if e.get('tag') == 'change' and e.get('id') not in undone]
    if target_id is None:
        if not changes:
            sys.exit('没有可撤销的改动')
        target = changes[-1]
    else:
        target = next((e for e in changes if e.get('id') == target_id), None)
        if not target:
            sys.exit('找不到未撤销的批次 %s(用 --history 查看)' % target_id)
    restore = pick(target['before'], only)
    if not restore:
        sys.exit('--only 指定的键不在这一批里')
    keys = set(keys_of(restore))
    # 之后仍生效的改动批次(已撤销的批次和撤销操作本身都不算:后者只是把值还原回去)
    pos = log.index(target)    # 按日志顺序判断先后,同一秒内的批次也不会错位
    later = [e for e in log[pos + 1:] if e.get('tag') == 'change' and e.get('id') not in undone
             and keys & set(keys_of(e.get('after') or {}))]
    if later:
        sys.exit('之后的批次也改过这些键,直接撤销会覆盖它们: %s\n先撤这些批次,或用 --only 避开重叠的键'
                 % ', '.join(sorted(e['id'] for e in later)))
    eid = apply(restore, 'undo', {'undo_of': target['id']})
    if not only:   # 整批撤销才标记,部分撤销后该批仍可继续撤剩下的键
        append_log({'ts': time.strftime('%Y-%m-%d %H:%M:%S'), 'tag': 'undo-mark', 'undo_of': target['id']})
    print('已撤销批次 %s(%s)%s' % (target['id'], target['ts'], '' if eid else ',配置本来就是旧值'))


def main():
    args = sys.argv[1:]
    arg = args[0] if args else ''
    if arg == '--history':
        undone = {e.get('undo_of') for e in read_log() if e.get('tag') == 'undo-mark'}
        for e in read_log():
            if e.get('tag') == 'undo-mark':
                continue
            mark = ' [已撤销]' if e.get('id') in undone else ''
            src = ' (撤销 %s)' % e['undo_of'] if e.get('undo_of') else ''
            print('%s  %s  %s%s%s  %s' % (e.get('id', '-'), e.get('ts'), e.get('tag'), src, mark,
                                         ', '.join(keys_of(e.get('after') or {}))))
        return
    if arg in ('--undo-last', '--undo'):
        target = None
        if arg == '--undo':
            if len(args) < 2:
                sys.exit('用法: --undo <批次编号> [--only k1,k2]')
            target = args[1]
        only = set()
        if '--only' in args:
            i = args.index('--only')
            only = {k.strip() for k in (args[i + 1] if i + 1 < len(args) else '').split(',') if k.strip()}
        undo(target, only)
        return
    try:
        changes = json.loads(arg)
    except ValueError:
        sys.exit('参数必须是 JSON,或 --history / --undo <编号> / --undo-last')
    apply(changes, 'change')


if __name__ == '__main__':
    main()
