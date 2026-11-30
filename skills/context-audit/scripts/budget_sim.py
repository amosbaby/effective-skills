#!/usr/bin/env python3
"""模拟 skill 列表超预算时哪些 skill 的描述会被丢掉(只读,结果均为估算)。

官方文档:列表上限是上下文窗口的一个比例(skillListingBudgetFraction,默认 0.01);
超出时保留所有名字,从「调用最少」的 skill 开始丢描述;单条描述上限默认 1536 字符。
文档未说明预算按 token 还是字符计,也未说明「调用最少」的统计窗口,所以:
  - 有 debug 日志里的 `N skills, X chars > Y budget` 时,用 --listing-chars X --budget-chars Y(最可信);
  - 否则按 比例 × 窗口 token × 每 token 字符数 估算,结果标「估算」。默认 3 字符/token 是用实测校准的:
    1M 窗口下比例 0.01 → 日志预算 30000、0.02 → 60000;换算关系未见官方说明,有日志时以日志为准。

用法:
  python3 budget_sim.py inventory.json usage.json \
      [--window-tokens 200000] [--chars-per-token 3.5] [--fraction F] \
      [--budget-chars Y] [--listing-chars X] [--plugins plist.json | --plugin-chars N]
  inventory.json = inventory.py 的输出;usage.json = usage_scan.py 的输出。
  --plugins:`claude plugin list --json` 的落盘文件,自动按已启用 plugin 的 SKILL.md 描述(按截断长度)算出 plugin 部分,
  代替手算的 --plugin-chars(注意:@synced plugin 只在 CLI 加载,桌面不加载)。
  --plugin-chars:plugin skill 列表的字符数(可用 plugin details 的 Always-on token × 每 token 字符数),
  按固定占用计入,不参与逐条丢弃(本地查不到 plugin skill 的逐条描述)。
  --listing-chars:debug 日志里的列表总字符数 X。给了就把「X − 本地可见条目合计」当作看不见的固定占用
  (桌面内置、claude.ai 同步、plugin 等),让模拟的总量与日志一致;此时 --plugin-chars 不再单独计入。
"""
import argparse, glob, json, os, re, sys

MAX_DESC = 1536      # 官方默认 skillListingMaxDescChars;settings 里设了就用设置值
ENTRY_OVERHEAD = 4   # 每条列表项的格式开销(估算)


def plugin_chars(path, cap):
    total = 0
    for p in json.load(open(path, encoding='utf-8')):
        if not isinstance(p, dict) or not p.get('enabled', True):
            continue
        root, pid = p.get('installPath') or '', (p.get('id') or '').split('@')[0]
        files = glob.glob(os.path.join(root, 'skills', '*', 'SKILL.md'))
        if root and os.path.isfile(os.path.join(root, 'SKILL.md')):
            files.append(os.path.join(root, 'SKILL.md'))
        for f in files:
            t = open(f, encoding='utf-8', errors='ignore').read(8000)
            m = re.match(r'---\n(.*?)\n---', t, re.S)
            fm = m.group(1) if m else ''
            if re.search(r'^disable-model-invocation:\s*true', fm, re.M):
                continue
            dm = re.search(r'^description:\s*(.*?)(?=^[A-Za-z][\w-]*:|\Z)', fm, re.S | re.M)
            name = '%s:%s' % (pid, os.path.basename(os.path.dirname(f)))
            total += len(name) + ENTRY_OVERHEAD + min(len(dm.group(1).strip()) if dm else 0, cap)
    return total


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('inventory')
    ap.add_argument('usage')
    ap.add_argument('--window-tokens', type=int, default=200000)
    ap.add_argument('--chars-per-token', type=float, default=3.0)
    ap.add_argument('--fraction', type=float)
    ap.add_argument('--budget-chars', type=int)
    ap.add_argument('--plugin-chars', type=int, default=0)
    ap.add_argument('--listing-chars', type=int)
    ap.add_argument('--plugins')
    a = ap.parse_args()

    inv = json.load(open(a.inventory, encoding='utf-8'))
    use = json.load(open(a.usage, encoding='utf-8'))
    ov = inv.get('skillOverrides') or {}
    calls = {k: v.get('calls', 0) for k, v in (use.get('skills') or {}).items()}
    max_desc = inv.get('skillListingMaxDescChars') or MAX_DESC

    frac = a.fraction or inv.get('skillListingBudgetFraction') or 0.01
    if a.budget_chars:
        budget, basis = a.budget_chars, 'debug 日志给出的预算'
    else:
        budget = int(frac * a.window_tokens * a.chars_per_token)
        basis = '估算: %s × %d token × %.1f 字符/token' % (frac, a.window_tokens, a.chars_per_token)

    entries = []
    for s in inv.get('local_skills') or []:
        name = s['call_name']
        o = ov.get(name)
        if s.get('manual_only') or o in ('off', 'user-invocable-only'):
            continue
        name_cost = len(name) + ENTRY_OVERHEAD
        desc_cost = 0 if o == 'name-only' else min(s.get('desc_chars') or 0, max_desc)
        entries.append({'name': name, 'name_cost': name_cost, 'desc_cost': desc_cost,
                        'calls': calls.get(name, 0)})

    local = sum(e['name_cost'] + e['desc_cost'] for e in entries)
    if a.plugins and not a.listing_chars:
        a.plugin_chars = plugin_chars(a.plugins, max_desc)
    if a.listing_chars:
        fixed = max(0, a.listing_chars - local)
        fixed_basis = 'debug 日志总字符数 − 本地可见条目'
    else:
        fixed, fixed_basis = a.plugin_chars, ('--plugins 自动计算' if a.plugins else '--plugin-chars')
    total = local + fixed
    dropped, cur = [], total
    if cur > budget:
        for e in sorted(entries, key=lambda e: (e['calls'], e['name'])):
            if cur <= budget:
                break
            if e['desc_cost']:
                cur -= e['desc_cost']
                dropped.append({'name': e['name'], 'calls_in_window': e['calls'],
                                'desc_chars': e['desc_cost']})

    print(json.dumps({
        'basis': basis, 'budget_chars': budget, 'max_desc_chars': max_desc,
        'listing_chars_estimate': total,
        'local_entries_chars': local,
        'unseen_fixed_chars': fixed, 'unseen_fixed_basis': fixed_basis,
        'over_budget': total > budget,
        'still_over_after_drops': cur > budget,
        'predicted_desc_dropped': dropped,
        'note': ('估算;逐条丢弃只模拟 ~/.claude/skills 里的条目,看不见的部分按固定占用计入'
                 + ('' if a.listing_chars else ';未给 --listing-chars,桌面内置 / 同步 / 项目级 skill 未计入,总量会偏小')),
    }, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
