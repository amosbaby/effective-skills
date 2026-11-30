#!/usr/bin/env python3
"""受限写入器:只允许改 settings.json 的 skillOverrides / enabledPlugins 两个键。
用法:
  python3 set_overrides.py '<JSON>'      改动
  python3 set_overrides.py --undo-last   撤销上一次改动(只还原那次动过的键,不影响别的配置)
  python3 set_overrides.py --history     列出改动记录(时间 + 动过的键,不含文件内容)
  JSON 例: {"skillOverrides":{"foo":"off","bar":"name-only","baz":null},
            "enabledPlugins":{"x@mkt":false}}
  值为 null = 删除该键(用于回滚)。不会打印文件内容,只回显被改动的键。
每次改动都会:整份备份 settings.json(权限 600),并把「改动前的旧值」追加到
<配置目录>/skills-archive/context-audit-changes.jsonl,供 --undo-last 精确撤销。"""
import json, os, sys, time, shutil, tempfile

ALLOWED = {'skillOverrides', 'enabledPlugins'}
SKILL_VALUES = {'on', 'name-only', 'user-invocable-only', 'off'}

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


def apply(changes, tag):
    if not isinstance(changes, dict) or not set(changes) <= ALLOWED:
        sys.exit('只允许键: %s' % sorted(ALLOWED))
    with open(path) as f:
        data = json.load(f)

    eid = '%s-%06d' % (time.strftime('%Y%m%d-%H%M%S'), int(time.time() * 1e6) % 1000000)
    bak = '%s.bak-%s' % (path, eid)
    shutil.copy2(path, bak)
    os.chmod(bak, 0o600)          # 备份里可能含 env 明文

    report, before = [], {}
    for top, kv in changes.items():
        if not isinstance(kv, dict):
            sys.exit('%s 必须是对象' % top)
        cur = data.setdefault(top, {})
        for k, v in kv.items():
            if top == 'skillOverrides' and v is not None and not (isinstance(v, str) and v in SKILL_VALUES):
                sys.exit('非法值 %r(允许 %s)' % (v, sorted(SKILL_VALUES)))
            if top == 'enabledPlugins' and v is not None and not isinstance(v, bool):
                sys.exit('enabledPlugins 的值必须是 true/false/null')
            before.setdefault(top, {})[k] = cur.get(k)   # 不存在记为 null,撤销时删除
            if v is None:
                if cur.pop(k, None) is not None:
                    report.append('%s: - %s' % (top, k))
            else:
                if cur.get(k) != v:
                    report.append('%s: %s = %s' % (top, k, v))
                cur[k] = v

    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), suffix='.tmp')
    with os.fdopen(fd, 'w') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write('\n')
    json.load(open(tmp))           # 校验合法
    os.chmod(tmp, os.stat(path).st_mode & 0o777)   # 保持原文件权限
    os.replace(tmp, path)

    os.makedirs(log_dir, exist_ok=True)
    with open(log_path, 'a', encoding='utf-8') as f:
        f.write(json.dumps({'id': eid, 'ts': time.strftime('%Y-%m-%d %H:%M:%S'), 'tag': tag, 'backup': bak,
                            'before': before, 'after': changes}, ensure_ascii=False) + '\n')
    os.chmod(log_path, 0o600)
    print('备份: %s' % bak)
    print('\n'.join(report) or '(无变化)')


def main():
    arg = sys.argv[1] if len(sys.argv) > 1 else ''
    if arg == '--history':
        for e in read_log():
            keys = ['%s.%s' % (t, k) for t, kv in e.get('after', {}).items() for k in kv]
            print(e.get('ts'), e.get('tag'), ', '.join(keys))
        return
    if arg == '--undo-last':
        log = [e for e in read_log() if e.get('tag') == 'change']
        undone = {e.get('undo_of') for e in read_log() if e.get('tag') == 'undo-mark'}
        todo = [e for e in log if e.get('id') not in undone]
        if not todo:
            sys.exit('没有可撤销的改动')
        last = todo[-1]
        apply(last['before'], 'undo')
        # 标记已撤销,避免重复撤销同一条
        with open(log_path, 'a', encoding='utf-8') as f:
            f.write(json.dumps({'ts': time.strftime('%Y-%m-%d %H:%M:%S'), 'tag': 'undo-mark',
                                'undo_of': last.get('id')}) + '\n')
        print('已撤销 %s 的改动' % last['ts'])
        return
    try:
        changes = json.loads(arg)
    except ValueError:
        sys.exit('参数必须是 JSON,或 --undo-last / --history')
    apply(changes, 'change')


if __name__ == '__main__':
    main()
