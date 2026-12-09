# -*- coding: utf-8 -*-
"""
系数表查询引擎
==============
数据在同目录的 tables.json，每条都对着 PDF 页图逐格核过。

为什么不能直接查 OCR 文本
------------------------
1. 表8-7 的 1000 与 1500 被粘成 "1 0001500"，少一格就整条曲线错位。
2. 表4-1 的德国列把 3.65 的乘除方向弄反，逐字搬运会把错误搬进知识库。
3. 表8-3 的值只在 n_s=120~210 成立，不减去 Δη 就直接用，高比转速泵效率会虚高 3 个点。

用法
----
    lookup('t8_9_k', 90)                      -> 1.10  (电动机)
    lookup('t8_2_sync', 4)                    -> 1500
    lookup('t8_3_eff_single', 45)             -> 74.35 (线性插值)
    efficiency(90, 150, 'multi')              -> 72.3   (Q=90, n_s=150 多级清水泵)

    python -m compute.tables --selftest
"""
from __future__ import annotations

import contextlib
import contextvars
import json
import os

_DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'tables.json')

with open(_DATA, encoding='utf-8') as fh:
    TABLES = {t['table_id']: t for t in json.load(fh)}

# 当前上下文里发生的查表，供 formulas.calculate 带出"系数是怎么来的"
_TRACE: contextvars.ContextVar = contextvars.ContextVar("pump_kb_table_trace", default=None)


@contextlib.contextmanager
def tracing():
    """with tracing() as t: ...  t 收集期间所有 lookup 的出处。"""
    t: list = []
    token = _TRACE.set(t)
    try:
        yield t
    finally:
        _TRACE.reset(token)


def _record(table_id: str, r: dict) -> None:
    t = _TRACE.get()
    if t is not None:
        t.append({
            "table_id": table_id, "label": r["label"], "book_page": r["book_page"],
            "key": r.get("key"), "column": r["column"],
            "value": r["value"], "unit": r["unit"],
        })


def list_tables() -> list[dict]:
    """列出所有可用表（给 MCP 的 list_tables 用）。"""
    return [
        {'table_id': t['table_id'], 'label': t['label'], 'title': t['title'],
         'book_page': t['book_page'], 'kind': t['kind'],
         'key': t['key']['name'] + ('/' + t['key']['unit'] if t['key']['unit'] != '—' else ''),
         'columns': [c['name'] for c in t['cols']]}
        for t in TABLES.values()
    ]


def _t(tid: str) -> dict:
    if tid not in TABLES:
        raise KeyError(f'未知表 {tid}，可用：{", ".join(TABLES)}')
    return TABLES[tid]


def _col_index(t: dict, column) -> int:
    if column is None:
        if len(t['cols']) == 1:
            return 0
        raise ValueError(f"{t['label']} 有 {len(t['cols'])} 列，请指定 column：{[c['name'] for c in t['cols']]}")
    if isinstance(column, int):
        return column
    for i, c in enumerate(t['cols']):
        if c['name'] == column:
            return i
    # 只有前缀唯一时才接受："单级" 同时命中"单级流速/单级流量"，不能替调用方选
    pref = [i for i, c in enumerate(t['cols']) if c['name'].startswith(column)]
    if len(pref) == 1:
        return pref[0]
    if len(pref) > 1:
        raise KeyError(f"{t['label']} 的列名 {column!r} 不唯一，候选："
                       f"{[t['cols'][i]['name'] for i in pref]}")
    raise KeyError(f"{t['label']} 无列 {column!r}，可选：{[c['name'] for c in t['cols']]}")


def _segments(xs: list) -> list[list[int]]:
    """按大间隔把键序列切成连续段（空档=两条独立曲线拼在一张表里）。

    判据与 ``_invariants`` 一致：相邻键的比值超过 1.6 视为断点。
    插值只能发生在段内，跨段插值会把两段之间的空档算成一条直线。
    """
    segs: list[list[int]] = [[0]]
    for i in range(len(xs) - 1):
        if xs[i + 1] > xs[i] * 1.6:
            segs.append([])
        segs[-1].append(i + 1)
    return segs


def _wrap(t: dict, ci: int, value) -> dict:
    return {
        'table_id': t['table_id'], 'label': t['label'], 'title': t['title'],
        'book_page': t['book_page'], 'column': t['cols'][ci]['name'],
        'value': value, 'unit': t['cols'][ci]['unit'],
        'is_range': isinstance(value, list), 'note': t.get('note', ''),
        'warning': t.get('warning'),
    }


def _do_lookup(table_id: str, key, column=None) -> dict:
    """按表类型分派：exact 精确匹配，interp 线性插值，range 区间取值。"""
    t = _t(table_id)
    ci = _col_index(t, column)
    kind = t['kind']

    if kind == 'exact':
        xs = t['xs']
        try:
            i = xs.index(key)
        except ValueError:
            raise ValueError(f"{t['label']} 无 {t['key']['name']}={key}；可选 {xs}") from None
        return _wrap(t, ci, t['data'][i][ci])

    if kind == 'interp':
        xs = [x for x, row in zip(t['xs'], t['data']) if row[ci] is not None]
        ys = [row[ci] for row in t['data'] if row[ci] is not None]
        if not (xs[0] <= key <= xs[-1]):
            raise ValueError(
                f"{t['label']} 只覆盖 {t['key']['name']} ∈ [{xs[0]}, {xs[-1]}]，收到 {key}。"
                f"超出范围应换公式或换表，不能外推。")
        if key in xs:
            return _wrap(t, ci, ys[xs.index(key)])
        for j in range(len(xs) - 1):
            if xs[j] < key < xs[j + 1]:
                # 跨段（空档）不能插值：110 与 220 之间是"不修正"平段，
                # 按直线连过去会把 210.1 算成 0.327（正确应≈0.003）。
                same_seg = any(j in seg and j + 1 in seg for seg in _segments(xs))
                if not same_seg:
                    raise ValueError(
                        f"{t['label']} 的 {t['key']['name']} 在 {xs[j]}~{xs[j + 1]} 之间是"
                        f"空档（不适用段），不能跨段插值；请落在表内的连续段上。")
                f = (key - xs[j]) / (xs[j + 1] - xs[j])
                return _wrap(t, ci, round(ys[j] + f * (ys[j + 1] - ys[j]), 4))
        raise AssertionError('unreachable')

    if kind == 'range':
        for (lo, hi), row in zip(t['ranges'], t['data']):
            upper_ok = (hi is None) or (key <= hi)
            # 区间含上界；lo==0 表示"从 0 起"，但仍要拒绝负值
            lower_ok = (lo is None) or (key > lo) or (lo == 0 and key >= 0)
            if lower_ok and upper_ok:
                return _wrap(t, ci, row[ci])
        raise ValueError(f"{t['label']} 未覆盖 {t['key']['name']}={key}")

    raise ValueError(f"{t['label']} 未知类型 {kind}")


def lookup(table_id: str, key, column=None) -> dict:
    """查表入口。所有查表都经过这里，以便 formulas.calculate 记录出处。"""
    r = _do_lookup(table_id, key, column)
    r["key"] = key
    _record(table_id, r)
    return r


# ---------------------------------------------------------------- 效率组合
_EFF = {    'single':    ('t8_3_eff_single',      None,        (5, 10000)),
    'multi':     ('t8_4_eff_multi',       None,        (5, 3000)),
    'oil':       ('t8_5_eff_oil',         None,        (5, 3000)),
    'deepwell':  ('t8_7_eff_deepwell',    't8_7_deta', (5, 1500)),
    'sub_lower': ('t8_8_eff_sub_lower',   't8_8_deta', (1.5, 160)),
    'sub_upper': ('t8_8_eff_sub_upper',   't8_8_deta', (6, 250)),
}

_NS_REF = (120.0, 210.0)  # 表8-3~8-8 的基准比转速段


def efficiency(q_m3h: float, ns: float, kind: str = 'single') -> dict:
    """
    总效率估算 = 查效率表 − 效率修正值 Δη。

    书 p243：表8-3~表8-8 的效率对应 n_s=120~210；n_s<120 或 >210 时
    须减去修正值 Δη（表8-6），Q、n_s 不在表内用插值。
    """
    if kind not in _EFF:
        raise KeyError(f'kind 只支持 {list(_EFF)}，收到 {kind!r}')
    eff_tid, deta_tid, (qlo, qhi) = _EFF[kind]
    if not (qlo <= q_m3h <= qhi):
        raise ValueError(f'{kind} 的 Q 只覆盖 [{qlo:g}, {qhi:g}] m³/h，收到 {q_m3h:g}')

    base = lookup(eff_tid, q_m3h)['value']

    if _NS_REF[0] <= ns <= _NS_REF[1]:
        delta = 0.0
        used_deta = False
        delta_src = f'n_s={ns:g} 落在 120~210 基准段，不修正'
    else:
        if deta_tid is None:
            deta_tid = 't8_6_deta_low' if ns < _NS_REF[0] else 't8_6_deta_high'
        try:
            delta = lookup(deta_tid, ns)['value']
        except ValueError as e:
            raise ValueError(f'比转速超出本表适用范围：{e}') from None
        used_deta = True
        delta_src = f"按 {TABLES[deta_tid]['label']}（p{TABLES[deta_tid]['book_page']}）取 Δη={delta}"

    return {
        'efficiency_pct': round(base - delta, 2),
        'base_pct': base, 'delta_pct': delta,
        'pump_kind': kind, 'Q': q_m3h, 'ns': ns,
        'source': f"{TABLES[eff_tid]['label']}(p{TABLES[eff_tid]['book_page']}) "
                  f"查得 {base}%，{delta_src}",
        'book_pages': [TABLES[eff_tid]['book_page']]
                      + ([TABLES[deta_tid]['book_page']] if used_deta else []),
    }


def render(table_id: str, max_rows: int = 40) -> str:
    """把表还原成文本网格，供回答里引用。"""
    t = _t(table_id)
    head = ' | '.join([t['key']['name']] + [f"{c['name']}({c['unit']})" if c['unit'] != '—' else c['name']
                                            for c in t['cols']])
    lines = [f"{t['label']} {t['title']}   p{t['book_page']}", head, '-' * len(head)]
    if t['kind'] == 'range':
        keys = []
        for lo, hi in t['ranges']:
            if hi is None:
                keys.append(f'>{lo:g}')
            elif lo in (None, 0):
                keys.append(f'≤{hi:g}')
            else:
                # 区间含上界、不含下界（书上写 ">20~30"）
                keys.append(f'>{lo:g}~{hi:g}')
    else:
        keys = [str(x) for x in t['xs']]
    for k, row in list(zip(keys, t['data']))[:max_rows]:
        lines.append(' | '.join([k] + ['—' if v is None else str(v) for v in row]))
    if t.get('note'):
        lines.append(f"注：{t['note']}")
    return '\n'.join(lines)


# ---------------------------------------------------------------- 自检
CHECKS = [
    # 表8-1 / 8-2
    ('t8_1_inlet', 100, '单级流速', 3.53),
    ('t8_1_inlet', 100, '多级流量', 85),
    ('t8_2_sync', 4, None, 1500),
    ('t8_2_sync', 12, None, 500),
    # 表8-3 端点 + 插值
    ('t8_3_eff_single', 5, None, 58.0),
    ('t8_3_eff_single', 100, None, 78.0),
    ('t8_3_eff_single', 10000, None, 90.0),
    ('t8_3_eff_single', 45, None, 74.35),
    # 表8-7 OCR 粘连处
    ('t8_7_eff_deepwell', 1000, None, 80.5),
    ('t8_7_eff_deepwell', 1500, None, 81.0),
    ('t8_7_deta', 250, None, 1.0),
    # 表8-5 / 表8-8 上泵：此前只有映射表引用，没有任何断言
    ('t8_5_eff_oil', 90, None, 72.5),
    ('t8_8_eff_sub_upper', 100, None, 74.5),
    # 表8-6 修正值
    ('t8_6_deta_low', 20, None, 32),
    ('t8_6_deta_low', 100, None, 1.0),
    ('t8_6_deta_low', 120, None, 0),
    ('t8_6_deta_high', 210, None, 0),
    ('t8_6_deta_high', 300, None, 3.0),
    # 表8-9 边界
    ('t8_9_k', 10, '电动机', 1.25),
    ('t8_9_k', 15, '电动机', 1.25),
    ('t8_9_k', 55, '电动机', 1.15),
    ('t8_9_k', 55.01, '电动机', 1.10),
    ('t8_9_k', 400, '汽轮机', 1.1),
    # 表8-10
    ('t8_10_eta_t', '直联传动', None, 1.0),
    ('t8_10_eta_t', '三角皮带传动', None, 0.92),
    ('t8_10_eta_t', '齿轮传动', None, [0.9, 0.97]),
    # 表4-1
    ('t4_1_ns', 'us', None, 14.16),
    ('t4_1_ns', 'de', None, 0.274),
]

EFF_CHECKS = [
    (90, 150, 'single', 77.6),
    (90, 60, 'single', 77.6 - 7.5),
    (90, 150, 'multi', 72.3),
    (50, 100, 'multi', 68.9 - 1.0),
    (200, 300, 'multi', 76.9 - 3.0),
    (100, 320, 'sub_lower', 78.5 - 4.0),
    (100, 115, 'sub_lower', 78.5 - 0.3),   # 表8-8 修正值在 110→120 的段内插值
    (90, 150, 'oil', 72.5),
    (100, 150, 'sub_upper', 74.5),
    (45, 150, 'single', 74.35),          # 插值后不再修正
    (5000, 150, 'sub_lower', None),      # Q 超表范围，应拒绝
    (90, 15, 'single', None),            # n_s 低于 20，无修正值可查，应拒绝
]


def _invariants() -> list[str]:
    """结构不变量：抓 OCR 掉格、错位、非单调。

    所有表型都要校验“键数与行数相等、每行宽度等于列数”；插值表再校验键严格
    递增与段内单调。注意 t8_8_deta 的 n_s 序列在 120→210 之间有空档（不修正段），
    是两条分支拼在一张表里，单调性只在各自连续段内成立。
    """
    bad = []
    for tid, t in TABLES.items():
        n = len(t.get('xs') or t.get('ranges') or [])
        if n != len(t['data']):
            bad.append(f'{tid}: 键数 {n} 与行数 {len(t["data"])} 不等')
        width = len(t['cols'])
        for i, row in enumerate(t['data']):
            if len(row) != width:
                bad.append(f'{tid}: 第 {i + 1} 行宽度 {len(row)} ≠ 列数 {width}')
                break
        if t['kind'] != 'interp':
            continue
        xs = t['xs']
        if any(xs[i] >= xs[i + 1] for i in range(len(xs) - 1)):
            bad.append(f'{tid}: 键值非严格递增')
        ys = [row[0] for row in t['data']]
        for seg in _segments(xs):
            if len(seg) < 3 or any(ys[i] is None for i in seg):
                continue
            v = [ys[i] for i in seg]
            inc = all(v[i] <= v[i + 1] for i in range(len(v) - 1))
            dec = all(v[i] >= v[i + 1] for i in range(len(v) - 1))
            if 'eff' in tid:
                if not inc:
                    bad.append(f'{tid}: 效率随 Q 非单调递增（段首 {xs[seg[0]]}）')
            elif 'deta' in tid and not (inc or dec):
                # Δη 是平滑修正曲线，段内必须单向；来回跳说明 OCR 掉了格或错位
                bad.append(f'{tid}: Δη 段内非单调（段首 {xs[seg[0]]}）')
    return bad


def _fmt(v) -> str:
    if isinstance(v, (list, tuple)):
        return "(" + ", ".join(f"{x:.4g}" for x in v) + ")"
    return f"{v:.4g}" if isinstance(v, float) else str(v)


def _extra_checks() -> list:
    """公式分片里各家写下的断言，落在同目录的 table_checks.json。"""
    path = os.path.join(os.path.dirname(_DATA), 'table_checks.json')
    if not os.path.exists(path):
        return []
    with open(path, encoding='utf-8') as fh:
        return [(c[0], c[1], c[2], c[3]) for c in json.load(fh)]


def selftest(verbose: bool = True) -> int:
    total = fail = 0
    bad = _invariants()
    for b in bad:
        fail += 1
        print(f'  FAIL 不变量 {b}')
    total += len(TABLES)

    for tid, key, col, want in CHECKS + _extra_checks():
        total += 1
        try:
            got = lookup(tid, key, col)['value']
        except Exception as e:  # noqa: BLE001
            fail += 1
            print(f'  ERR  {tid}({key}) {e}')
            continue
        if got != want:
            fail += 1
            print(f'  FAIL {tid}({key},{col}) got={got!r} want={want!r}')
        elif verbose:
            print(f'  ok   {tid:20s} {str(key):12s} -> {got}')

    for q, ns, kind, want in EFF_CHECKS:
        total += 1
        try:
            got = efficiency(q, ns, kind)['efficiency_pct']
        except ValueError:
            if want is None:
                if verbose:
                    print(f'  ok   efficiency({q},{ns},{kind}) 正确拒绝（超范围）')
                continue
            fail += 1
            print(f'  ERR  efficiency({q},{ns},{kind}) 不该报错')
            continue
        if want is None or abs(got - want) > 0.01:
            fail += 1
            print(f'  FAIL efficiency({q},{ns},{kind}) got={got} want={want}')
        elif verbose:
            print(f'  ok   efficiency({q},{ns},{kind}) -> {got}%')

    print(f'\n{total - fail}/{total} 通过（{len(TABLES)} 张表）')
    return fail


if __name__ == '__main__':
    import sys

    if '--selftest' in sys.argv:
        sys.exit(1 if selftest() else 0)
    for row in list_tables():
        print(f"{row['table_id']:22s} {row['label']:9s} p{row['book_page']:<4} {row['title']}")
