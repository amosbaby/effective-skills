#!/usr/bin/env python3
"""把 `/context` 的输出解析成分类 token 表,并对比两次快照(只读)。
注意:只用来看分类大致占比,不能算节省。实测 Skills 与 System tools 两项此消彼长(改 skill 列表后两项之和不变),
总量也不随 skill 列表变化;算节省用 prompt_usage.py(API 真实用量)。

取快照(新会话里跑,和第 2 步一样放在 /tmp 子 shell 里):
  (cd /tmp && claude -p "/context" > "$TMPDIR/ctx-before.txt" 2>&1)
解析:  python3 context_snapshot.py before.txt
对比:  python3 context_snapshot.py before.txt after.txt
只读取「Estimated usage by category」表格;Messages、Free space、Autocompact buffer 与本次治理无关,
对比时单列「开局固定占用」= 其余分类之和(不含 deferred 两项,它们是否进每轮上下文文档未说明)。
"""
import json, re, sys

SKIP = {'Messages', 'Free space', 'Autocompact buffer'}
ROW = re.compile(r'^\|\s*([^|]+?)\s*\|\s*([\d.]+)(k|m)?\s*\|')


def parse(path):
    out, on = {}, False
    for line in open(path, encoding='utf-8', errors='ignore'):
        if 'Estimated usage by category' in line:
            on = True
            continue
        if on and line.startswith('###'):
            break
        m = ROW.match(line) if on else None
        if m and m.group(1) not in ('Category',):
            n = float(m.group(2)) * {'k': 1e3, 'm': 1e6, None: 1}[m.group(3)]
            out[m.group(1)] = int(round(n))
    return out


def fixed(cats):
    return sum(v for k, v in cats.items() if k not in SKIP and '(deferred)' not in k)


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    a = parse(sys.argv[1])
    if not a:
        sys.exit('没解析到分类表:确认文件是 /context 的输出')
    if len(sys.argv) == 2:
        print(json.dumps({'categories': a, 'fixed_startup_tokens': fixed(a)}, ensure_ascii=False, indent=1))
        return
    b = parse(sys.argv[2])
    rows = {k: {'before': a.get(k), 'after': b.get(k),
                'delta': (b.get(k) or 0) - (a.get(k) or 0)} for k in sorted(set(a) | set(b))}
    print(json.dumps({'categories': rows,
                      'fixed_startup_tokens': {'before': fixed(a), 'after': fixed(b),
                                               'delta': fixed(b) - fixed(a)},
                      'note': '/context 自身为估算;两次快照须同一模型、同一入口(CLI/桌面)才可比'},
                     ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
