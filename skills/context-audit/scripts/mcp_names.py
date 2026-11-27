#!/usr/bin/env python3
"""过滤 `claude mcp list` 的输出,只保留「名字 | 状态前 40 字符」,丢掉 URL/命令/参数/错误详情。
用法: RAW=$(mktemp) && chmod 600 "$RAW" && claude mcp list > "$RAW" 2>&1 ; python3 mcp_names.py "$RAW" ; rm -f "$RAW"
（原始输出可能含带 token 的 URL 或参数，务必用 mktemp 且用完即删）"""
import sys

for line in open(sys.argv[1], errors='ignore'):
    line = line.rstrip('\n')
    if ' - ' not in line or ': ' not in line:
        continue
    name = line.split(': ', 1)[0]
    status = line.rsplit(' - ', 1)[1].strip()[:40]
    print(name, '|', status)
