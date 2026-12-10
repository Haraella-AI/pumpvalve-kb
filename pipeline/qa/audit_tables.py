# -*- coding: utf-8 -*-
"""
独立核对：把我录入的数值与同一页 OCR 原文比对。

不是信任 OCR，而是反向用作"伪造检测"：
子代理如果凭空编一个数，这个数在那一页的 OCR 里根本不会出现。
对不上的要么是 OCR 读错了（应当被报告），要么是录入错了——两者都要人工看。

用法: python pipeline/qa/audit_tables.py
"""
from __future__ import annotations

import json
import os
import re
import sys
from decimal import Decimal, InvalidOperation

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, REPO)

from pipeline.common import book_from_argv  # noqa: E402
from server.common import paths  # noqa: E402

B = book_from_argv()
VERIFY = paths.book_dir(B.slug) / 'tables' / 'verify'

tables = json.load(open(paths.COMPUTE_DIR / B.slug / 'tables.json',
                       encoding='utf-8'))
raw = json.load(open(paths.book_dir(B.slug) / 'tables' / 'tables_raw.json', encoding='utf-8'))
pages = [json.loads(l) for l in open(paths.pages_path(B.slug), encoding='utf-8')]
page_text = {p['book_page']: (p.get('text') or '') for p in pages}

DIGIT = re.compile(r'\d')


def canon(s: str) -> str | None:
    """把 1 000 / 1,000 / 1000.0 归一成 '1000'。"""
    s = s.replace(' ', '').replace(',', '').replace('，', '').replace('\u3000', '')
    if not DIGIT.search(s):
        return None
    try:
        d = Decimal(s)
    except InvalidOperation:
        return None
    if d == d.to_integral_value():
        return str(int(d))
    return format(d.normalize(), 'f')


def page_numbers(bp: int) -> set[str]:
    # 跨页续表（如表6-5 在 p118-119）要把后一页也算进来
    t = page_text.get(bp, '') + '\n' + page_text.get(bp + 1, '')
    out = set()
    for m in re.finditer(r'\d+(?:\.\d+)?', t):
        c = canon(m.group(0))
        if c:
            out.add(c)
    return out


def flatten(data):
    for row in data:
        for v in row:
            if isinstance(v, list):
                yield from v
            elif isinstance(v, (int, float)):
                yield v


rows = []
for t in tables:
    nums = list(flatten(t['data']))
    if not nums:
        continue
    pool = page_numbers(t['book_page'])
    missing = [n for n in nums if canon(str(n)) not in pool]
    rate = 1 - len(missing) / len(nums)
    rows.append((rate, t, missing))

STEMS = {os.path.splitext(f)[0]: os.path.getsize(VERIFY / f)
         for f in os.listdir(VERIFY) if f.endswith('.png')} if VERIFY.exists() else {}


def evidence(tid: str, bp: int) -> str:
    """强凭证=该表的裁剪图；中凭证=整页渲染图。"""
    for stem, size in STEMS.items():
        if size <= 5000:
            continue
        if stem == tid or (len(stem) >= 6 and (tid.startswith(stem) or stem.startswith(tid))):
            return '表图'
    for cand in (f'page{bp}', f'p{bp}', f'full_p{bp}'):
        p = VERIFY / f'{cand}.png'
        if p.exists() and p.stat().st_size > 5000:
            return '页图'
    return '缺!'


rows.sort(key=lambda r: r[0])
print('%-24s %-9s %4s %6s %-6s %s' % ('table_id', 'label', '页', '命中率', '凭证', '对不上的值'))
print('-' * 96)
bad = 0
no_ev = 0
for rate, t, missing in rows:
    ev = evidence(t['table_id'], t['book_page'])
    if ev == '缺!':
        no_ev += 1
    if rate < 0.9:
        bad += 1
    print('%-24s %-9s %4d %5.0f%%  %-6s %s%s' % (
        t['table_id'], t['label'], t['book_page'], rate * 100, ev,
        ', '.join(str(m) for m in missing[:6]), '' if rate >= 0.9 else '  <<<'))

print()
print('表数 %d，命中率<90%% 的 %d 张，无凭证 %d 张' % (len(rows), bad, no_ev))
