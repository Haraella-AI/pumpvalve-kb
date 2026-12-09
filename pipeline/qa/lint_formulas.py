# -*- coding: utf-8 -*-
"""公式分片的静态检查：字段、命名、参数、断言的完整性。"""
from __future__ import annotations

import inspect
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
from compute import formulas as F  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PARTS_DIR = os.path.join(REPO, "compute", "formulas", "parts")

REQUIRED = ('id', 'name', 'chapter', 'book_page', 'latex', 'ret_unit', 'validity', 'note', 'fn', 'examples')
UNIT_HINT = ('_m', '_mm', '_m3s', '_m3h', '_rpm', '_kw', '_mpa', '_n', '_pct', '_mps', '_s', '_pa', '_kg', '_c')
ALLOW_PLAIN = {'rho', 'eta', 'k', 'k2', 'C', 'K', 'ns_cn', 'alpha', 'psi', 'phi', 'sigma', 'beta', 'mu', 'lam',
               'x', 'y', 'z', 'value', 'frm', 'to', 'readings', 'r_eta', 'r_h',
               'm_flow_ratio', 'n_head_ratio', 'k_factor', 'eta_pct_ref', 'eta_pct',
               'poles', 'slip', 'kind', 'drive', 'grade'}

problems = []
for fid, f in F.REGISTRY.items():
    for fld in REQUIRED:
        if not getattr(f, fld, None) and not (fld == 'examples' and f.examples):
            problems.append(f'{fid}: 缺字段 {fld}')
    if not f.latex or ('=' not in f.latex and '\\' not in f.latex):
        problems.append(f'{fid}: latex 不像公式 → {f.latex[:40]}')
    if not f.examples:
        problems.append(f'{fid}: 没有断言')
    if f.fn is not None:
        sig = list(inspect.signature(f.fn).parameters)
        for ex in f.examples:
            params = ex[0]
            if set(params) - set(sig):
                problems.append(f'{fid}: 断言参数 {sorted(set(params) - set(sig))} 不在签名 {sig} 里')
            missing = [p for p in sig if p not in params and
                       inspect.signature(f.fn).parameters[p].default is inspect.Parameter.empty]
            if missing:
                problems.append(f'{fid}: 断言缺必填参数 {missing}')
        if not any(any(h in p for h in UNIT_HINT) or p in ALLOW_PLAIN for p in sig):
            problems.append(f'{fid}: 参数名都没有单位后缀 {sig}')

n_ex = sum(len(f.examples) for f in F.REGISTRY.values())
n_parts = len([p for p in os.listdir(PARTS_DIR) if p.endswith(".py")]) if os.path.isdir(PARTS_DIR) else 0
print('公式 %d，断言 %d，分片 %d 个' % (len(F.REGISTRY), n_ex, n_parts))
if problems:
    print('问题 %d 条：' % len(problems))
    for p in problems[:40]:
        print('  -', p)
else:
    print('静态检查通过')
