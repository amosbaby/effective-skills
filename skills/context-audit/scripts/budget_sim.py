#!/usr/bin/env python3
"""模拟 skill 列表超预算时哪些 skill 的描述会被丢掉(只读,结果均为估算)。

官方文档:列表上限是上下文窗口的一个比例(skillListingBudgetFraction,默认 0.01);
超出时保留所有名字,从「调用最少」的 skill 开始丢描述;单条描述上限默认 1536 字符。
文档未说明预算按 token 还是字符计,也未说明「调用最少」的统计窗口,所以:
  - 有 debug 日志里的 `... chars > Y budget` 时,用 --budget-chars Y(最可信);
  - 否则按 比例 × 窗口 token × 每 token 字符数 估算,结果标「估算」。

用法:
  python3 budget_sim.py inventory.json usage.json \
      [--window-tokens 200000] [--chars-per-token 3.5] [--fraction F] \
      [--budget-chars Y] [--plugin-chars N]
  inventory.json = inventory.py 的输出;usage.json = usage_scan.py 的输出。
  --plugin-chars:plugin skill 列表的字符数(可用 plugin details 的 Always-on token × 每 token 字符数),
  按固定占用计入,不参与逐条丢弃(本地查不到 plugin skill 的逐条描述)。
"""
import argparse, json, sys

MAX_DESC = 1536      # 官方默认 skillListingMaxDescChars
ENTRY_OVERHEAD = 4   # 每条列表项的格式开销(估算)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('inventory')
    ap.add_argument('usage')
    ap.add_argument('--window-tokens', type=int, default=200000)
    ap.add_argument('--chars-per-token', type=float, default=3.5)
    ap.add_argument('--fraction', type=float)
    ap.add_argument('--budget-chars', type=int)
    ap.add_argument('--plugin-chars', type=int, default=0)
    a = ap.parse_args()

    inv = json.load(open(a.inventory, encoding='utf-8'))
    use = json.load(open(a.usage, encoding='utf-8'))
    ov = inv.get('skillOverrides') or {}
    calls = {k: v.get('calls', 0) for k, v in (use.get('skills') or {}).items()}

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
        desc_cost = 0 if o == 'name-only' else min(s.get('desc_chars') or 0, MAX_DESC)
        entries.append({'name': name, 'name_cost': name_cost, 'desc_cost': desc_cost,
                        'calls': calls.get(name, 0)})

    total = a.plugin_chars + sum(e['name_cost'] + e['desc_cost'] for e in entries)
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
        'basis': basis, 'budget_chars': budget,
        'listing_chars_estimate': total,
        'plugin_chars_fixed': a.plugin_chars,
        'over_budget': total > budget,
        'still_over_after_drops': cur > budget,
        'predicted_desc_dropped': dropped,
        'note': '估算;只覆盖 ~/.claude/skills 与传入的 plugin 字符数;桌面内置 skill 与项目级 skill 未计入',
    }, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
