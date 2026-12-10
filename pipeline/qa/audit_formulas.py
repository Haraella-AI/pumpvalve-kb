# -*- coding: utf-8 -*-
"""
公式审计：每条断言里的"书上印刷值"必须真的出现在所引页面上。

用途与表格审计相同——不是信任，是**伪造检测**：
如果子代理编了一个数，这个数在那一页的原文里根本不会出现。

局限：只能证明"这个数在那一页出现过"，不能证明它属于这个式子。
所以还要靠 --strict 之外的抽查，以及公式本身能否复现该数（selftest 已保证）。

用法: python pipeline/qa/audit_formulas.py
"""
from __future__ import annotations

import json
import os
import re
import sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, REPO)

import compute as KB  # noqa: E402
from pipeline.common import book_from_argv  # noqa: E402
from server.common import paths  # noqa: E402

B = book_from_argv()
pages = {}
with open(paths.pages_path(B.slug), encoding='utf-8') as f:
    for line in f:
        p = json.loads(line)
        pages[p['book_page']] = p.get('text') or ''


def norm(s: str) -> str:
    return (s.replace(' ', '').replace('\u3000', '').replace('\\', '')
             .replace(',', '').replace('，', ''))


def variants(x) -> list[str]:
    out = []
    if isinstance(x, bool) or x is None:
        return out
    if not isinstance(x, (int, float)):
        return out
    for fmt in ('%.6g', '%.2f', '%.3f', '%.4f', '%.1f', '%.0f'):
        out.append(fmt % x)
    out.append(str(x))
    return out


rows = []
F = KB.ENGINES[B.slug].formulas
for fid, f in F.items():
    for ex in f.examples:
        params, want = ex[0], ex[1]
        tag = ex[2] if len(ex) > 2 else None
        if tag == 'derived':
            continue  # 自洽构造用例，书上没有印刷值，不参与本审计
        bp = tag if isinstance(tag, int) else f.book_page
        vals = want if isinstance(want, (list, tuple)) else [want]
        txt = norm(pages.get(bp, '') + '\n' + pages.get(bp + 1, ''))
        if not txt:
            rows.append((fid, bp, '无页面原文', vals))
            continue
        miss = [v for v in vals
                if not any(norm(vs) in txt for vs in variants(v))]
        if miss:
            rows.append((fid, bp, '印刷值未在该页出现', miss))

n_f = len(F)
n_ex = sum(len(f.examples) for f in F.values())
print('%s 公式 %d，断言 %d，可疑 %d 条' % (B.slug, n_f, n_ex, len(rows)))
for fid, bp, why, miss in rows:
    print('  %-28s p%-4d %s: %s' % (fid, bp, why, [str(m)[:12] for m in miss][:5]))
