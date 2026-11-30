#!/usr/bin/env python3
"""读 `claude -p --output-format json` 的结果,给出开局真实 prompt token(只读)。

取样(放在 /tmp 子 shell 里跑,同一模型):
  (cd /tmp && claude -p "reply with just ok" --model <模型> --output-format json > "$TMPDIR/usage-before.json" 2>/dev/null)
  单轮、无工具调用时,这次请求的 prompt = input_tokens + cache_creation_input_tokens + cache_read_input_tokens,
  即 API 实际计费的开局上下文(系统提示、工具定义、skill 列表、记忆等全部包含)。
用法:  python3 prompt_usage.py usage.json            看一次
       python3 prompt_usage.py before.json after.json 对比
为什么不用 /context:它的分类是估算,实测 Skills 与 System tools 两项此消彼长(改 skill 列表后两项之和不变),
总量也不随 skill 列表变化,不能用来算节省。
"""
import json, sys

KEYS = ('input_tokens', 'cache_creation_input_tokens', 'cache_read_input_tokens')


def load(p):
    try:
        d = json.load(open(p, encoding='utf-8'))
    except (OSError, ValueError):
        sys.exit('%s 不是 claude -p --output-format json 的输出' % p)
    u = d.get('usage') or {}
    if not any(k in u for k in KEYS):
        sys.exit('%s 里没有 usage 字段' % p)
    mu = d.get('modelUsage') or {}
    return {'prompt_tokens': sum(u.get(k) or 0 for k in KEYS),
            'num_turns': d.get('num_turns'),
            'models': sorted(mu.keys()),
            'context_window': sorted({v.get('contextWindow') for v in mu.values() if isinstance(v, dict)} - {None})}


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    a = load(sys.argv[1])
    if len(sys.argv) == 2:
        print(json.dumps(a, ensure_ascii=False, indent=1))
        return
    b = load(sys.argv[2])
    warn = []
    if a['models'] != b['models'] or a['context_window'] != b['context_window']:
        warn.append('两次模型或窗口不同,不可比')
    if a['num_turns'] != 1 or b['num_turns'] != 1:
        warn.append('不是单轮(中间调了工具),prompt 含额外消息,不可比')
    print(json.dumps({'before': a, 'after': b, 'delta': b['prompt_tokens'] - a['prompt_tokens'],
                      'warnings': warn,
                      'note': '同配置多次取样有波动(实测 5 次标准差约 1k),差值小于 2k 时各取样 2~3 次取均值再下结论'},
                     ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
