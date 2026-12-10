# -*- coding: utf-8 -*-
"""《现代泵理论与设计》的引擎装配。

本目录即这本书的全部计算资产：表、公式、断言，以及这本书专属的组合逻辑。
引擎外壳在 ``compute/kernel``，这里只做组装与本书特有的事——换一本书就是
另一个目录，互不引用。
"""
from __future__ import annotations

import os

from compute.kernel import Engine, FormulaRegistry, TableSet, load_checks

SLUG = "modern-pump-design"
HERE = os.path.dirname(os.path.abspath(__file__))

# ---------------------------------------------------------------- 效率组合
# kind → (效率表, Δη 表或 None, Q 覆盖范围 m³/h)。这是这本书的表号，
# 换一本书就是别的表号，所以不进 kernel。
_EFF = {
    'single':    ('t8_3_eff_single',    None,         (5, 10000)),
    'multi':     ('t8_4_eff_multi',     None,         (5, 3000)),
    'oil':       ('t8_5_eff_oil',       None,         (5, 3000)),
    'deepwell':  ('t8_7_eff_deepwell',  't8_7_deta',  (5, 1500)),
    'sub_lower': ('t8_8_eff_sub_lower', 't8_8_deta',  (1.5, 160)),
    'sub_upper': ('t8_8_eff_sub_upper', 't8_8_deta',  (6, 250)),
}

_NS_REF = (120.0, 210.0)   # 表8-3~8-8 的基准比转速段


def efficiency(tables, q_m3h: float, ns: float, kind: str = 'single') -> dict:
    """总效率估算 = 查效率表 − 效率修正值 Δη。

    书 p243：表8-3~表8-8 的效率对应 n_s=120~210；n_s<120 或 >210 时
    须减去修正值 Δη（表8-6），Q、n_s 不在表内用插值。
    """
    if kind not in _EFF:
        raise KeyError(f'kind 只支持 {list(_EFF)}，收到 {kind!r}')
    eff_tid, deta_tid, (qlo, qhi) = _EFF[kind]
    if not (qlo <= q_m3h <= qhi):
        raise ValueError(f'{kind} 的 Q 只覆盖 [{qlo:g}, {qhi:g}] m³/h，收到 {q_m3h:g}')

    base = tables.lookup(eff_tid, q_m3h)['value']
    eff_t = tables.get(eff_tid)

    if _NS_REF[0] <= ns <= _NS_REF[1]:
        delta = 0.0
        used_deta = False
        delta_src = f'n_s={ns:g} 落在 120~210 基准段，不修正'
    else:
        if deta_tid is None:
            deta_tid = 't8_6_deta_low' if ns < _NS_REF[0] else 't8_6_deta_high'
        try:
            delta = tables.lookup(deta_tid, ns)['value']
        except ValueError as e:
            raise ValueError(f'比转速超出本表适用范围：{e}') from None
        used_deta = True
        deta_t = tables.get(deta_tid)
        delta_src = f"按 {deta_t['label']}（p{deta_t['book_page']}）取 Δη={delta}"

    return {
        'efficiency_pct': round(base - delta, 2),
        'base_pct': base, 'delta_pct': delta,
        'pump_kind': kind, 'Q': q_m3h, 'ns': ns,
        'source': f"{eff_t['label']}(p{eff_t['book_page']}) 查得 {base}%，{delta_src}",
        'book_pages': [eff_t['book_page']]
                      + ([deta_t['book_page']] if used_deta else []),
    }


# ---------------------------------------------------------------- 装配
def build() -> Engine:
    tables = TableSet.from_json(SLUG, os.path.join(HERE, 'tables.json'))
    formulas = FormulaRegistry(SLUG)
    formulas.load_dir(os.path.join(HERE, 'formulas'))
    engine = Engine(SLUG, tables, formulas, HERE, checks=load_checks(HERE))
    engine.efficiency = lambda q, ns, kind='single': efficiency(engine.tables, q, ns, kind)
    return engine


ENGINE = build()
