#!/usr/bin/env python3
"""只读盘点:只抽取指定键,绝不打印 env / hooks 内容 / headers / args / token。"""
import json, os, re, sys, time, glob

cfg_dir = os.path.expanduser(os.environ.get('CLAUDE_CONFIG_DIR', '~/.claude'))
home_json = (os.path.join(cfg_dir, '.claude.json') if os.environ.get('CLAUDE_CONFIG_DIR')
             else os.path.expanduser('~/.claude.json'))


def load(p):
    try:
        with open(p) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def ms(v):
    return time.strftime('%Y-%m-%d', time.localtime(v / 1000)) if v else None


st = load(os.path.join(cfg_dir, 'settings.json'))
hj = load(home_json)
try:
    claude_md = open(os.path.join(cfg_dir, 'CLAUDE.md'), errors='ignore').read()
except OSError:
    claude_md = ''
hooks_txt = json.dumps(st.get('hooks', {}), ensure_ascii=False)   # 只用于计数,不输出

CAP = st.get('skillListingMaxDescChars') or 1536   # 描述截断长度(官方默认 1536)
CJK = re.compile(r'[\u4e00-\u9fff]')
DESC = re.compile(r'^description:\s*(.*?)(?=^[A-Za-z][\w-]*:|\Z)', re.S | re.M)
skills = {}
for p in glob.glob(os.path.join(cfg_dir, 'skills', '**', 'SKILL.md'), recursive=True):
    rel = os.path.relpath(os.path.dirname(p), cfg_dir).split(os.sep)   # skills/<n> 或 skills/synced/<bucket>/<n>
    if '.trash' in rel or 'skills-archive' in rel:
        continue
    synced = len(rel) >= 4 and rel[1] == 'synced'
    name = rel[-1]
    call = ('anthropic-skills:' + name) if synced else name           # 在 skill 列表/用量里的调用名
    try:
        head = open(p, errors='ignore').read(6000)
    except OSError:
        continue
    fm = head.split('---')[1] if head.startswith('---') and head.count('---') >= 2 else ''
    m = DESC.search(fm)
    e = skills.setdefault(call, {'call_name': call, 'source': 'synced' if synced else 'user',
                                 'copies': 0, 'manual_only': False, 'desc_chars': 0, 'cjk_after_cap': 0,
                                 'refs_in_claude_md': claude_md.count(name),
                                 'refs_in_hooks': hooks_txt.count(name)})
    e['copies'] += 1                      # synced 下有多个 bucket 目录时会 >1,统计成本时按 1 份算
    e['manual_only'] |= 'disable-model-invocation: true' in fm
    d = m.group(1).strip() if m else ''
    e['desc_chars'] = max(e['desc_chars'], len(d))
    e['cjk_after_cap'] = max(e['cjk_after_cap'], len(CJK.findall(d[CAP:])))   # >0:中文触发词有一部分被截掉

out = {
    'settings_keys_read': ['skillOverrides', 'enabledPlugins', 'skillListingBudgetFraction',
                           'skillListingMaxDescChars', 'syncClaudeAiSkills', 'cleanupPeriodDays', 'hooks(仅计数)'],
    'skillOverrides': st.get('skillOverrides', {}),
    'enabledPlugins': st.get('enabledPlugins', {}),
    'skillListingBudgetFraction': st.get('skillListingBudgetFraction'),
    'skillListingMaxDescChars': st.get('skillListingMaxDescChars'),
    'syncClaudeAiSkills': st.get('syncClaudeAiSkills'),
    'cleanupPeriodDays': st.get('cleanupPeriodDays'),
    # 内部字段,官方未记载;usageCount 是累计值,甚至可能小于窗口内日志计数,仅作参考
    'skillUsage': {k: {'count': v.get('usageCount'), 'last': ms(v.get('lastUsedAt'))}
                   for k, v in (hj.get('skillUsage') or {}).items()},
    'pluginUsage': {k: {'count': v.get('usageCount'), 'last': ms(v.get('lastUsedAt'))}
                    for k, v in (hj.get('pluginUsage') or {}).items()},
    'user_mcp_servers': {k: (v or {}).get('type', 'stdio')
                         for k, v in (hj.get('mcpServers') or {}).items()},
    'desc_cap_used': CAP,
    'local_skills': sorted(skills.values(), key=lambda x: x['call_name']),
}
json.dump(out, sys.stdout, ensure_ascii=False, indent=1)
