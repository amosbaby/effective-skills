#!/usr/bin/env python3
"""受限写入器:只允许改 settings.json 的 skillOverrides / enabledPlugins 两个键。
用法: python3 set_overrides.py '<JSON>'
  JSON 例: {"skillOverrides":{"foo":"off","bar":"name-only","baz":null},
            "enabledPlugins":{"x@mkt":false}}
  值为 null = 删除该键(用于回滚)。不会打印文件内容,只回显被改动的键。"""
import json, os, sys, time, shutil, tempfile

ALLOWED = {'skillOverrides', 'enabledPlugins'}
SKILL_VALUES = {'on', 'name-only', 'user-invocable-only', 'off'}

cfg_dir = os.path.expanduser(os.environ.get('CLAUDE_CONFIG_DIR', '~/.claude'))
path = os.path.realpath(os.path.join(cfg_dir, 'settings.json'))   # 跟随符号链接，写真实文件
try:
    changes = json.loads(sys.argv[1])
except (IndexError, ValueError):
    sys.exit('参数必须是 JSON')
if not isinstance(changes, dict) or not set(changes) <= ALLOWED:
    sys.exit('只允许键: %s' % sorted(ALLOWED))

with open(path) as f:
    data = json.load(f)

bak = '%s.bak-%s' % (path, time.strftime('%Y%m%d-%H%M%S'))
shutil.copy2(path, bak)
os.chmod(bak, 0o600)          # 备份里可能含 env 明文

report = []
for top, kv in changes.items():
    if not isinstance(kv, dict):
        sys.exit('%s 必须是对象' % top)
    cur = data.setdefault(top, {})
    for k, v in kv.items():
        if top == 'skillOverrides' and v is not None and not (isinstance(v, str) and v in SKILL_VALUES):
            sys.exit('非法值 %r(允许 %s)' % (v, sorted(SKILL_VALUES)))
        if top == 'enabledPlugins' and v is not None and not isinstance(v, bool):
            sys.exit('enabledPlugins 的值必须是 true/false/null')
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
print('备份: %s' % bak)
print('\n'.join(report) or '(无变化)')
