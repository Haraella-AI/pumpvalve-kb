# -*- coding: utf-8 -*-
"""系数表引擎（通用，不含任何一本书的数据）。

一本书的表由 ``TableSet`` 实例承载：构造时给定书 slug 与表列表，之后只认
自己的表号。跨书重名不在这里处理——那是派发层的事。

表型
----
* ``exact``  离散键精确匹配
* ``interp`` 线性插值；键序列按大间隔切段，跨段不插值（两段之间是空档）
* ``range``  区间取值，区间含上界、不含下界

查表轨迹
--------
``tracing()`` 上下文内发生的每次查表都会记录到列表，供公式计算带出
"系数是怎么来的"；记录的 ``book`` 字段标明属于哪本书。
"""
from __future__ import annotations

import contextlib
import contextvars
import json

_TRACE: contextvars.ContextVar = contextvars.ContextVar("pump_kb_table_trace", default=None)


@contextlib.contextmanager
def tracing():
    """with tracing() as t: ...  t 收集期间所有查表的出处。"""
    t: list = []
    token = _TRACE.set(t)
    try:
        yield t
    finally:
        _TRACE.reset(token)


def _record(book: str, table_id: str, r: dict) -> None:
    t = _TRACE.get()
    if t is not None:
        t.append({
            "book": book, "table_id": table_id, "label": r["label"],
            "book_page": r["book_page"], "key": r.get("key"),
            "column": r["column"], "value": r["value"], "unit": r["unit"],
        })


def segments(xs: list) -> list[list[int]]:
    """按大间隔把键序列切成连续段（空档=两条独立曲线拼在一张表里）。

    判据与不变量检查一致：相邻键的比值超过 1.6 视为断点。
    插值只能发生在段内，跨段插值会把两段之间的空档算成一条直线。
    """
    segs: list[list[int]] = [[0]]
    for i in range(len(xs) - 1):
        if xs[i + 1] > xs[i] * 1.6:
            segs.append([])
        segs[-1].append(i + 1)
    return segs


def _col_index(t: dict, column) -> int:
    if column is None:
        if len(t['cols']) == 1:
            return 0
        raise ValueError(f"{t['label']} 有 {len(t['cols'])} 列，请指定 column："
                         f"{[c['name'] for c in t['cols']]}")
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


class TableSet:
    """一本书的全部系数表。"""

    def __init__(self, book: str, entries: list):
        self.book = book
        self._tables: dict = {}
        for t in entries:
            if t['table_id'] in self._tables:
                raise ValueError(f"{book} 内重复表号：{t['table_id']}")
            t = dict(t, book=book)
            self._tables[t['table_id']] = t

    # ---------------------------------------------------------------- 装载
    @classmethod
    def from_json(cls, book: str, path: str) -> "TableSet":
        with open(path, encoding='utf-8') as fh:
            return cls(book, json.load(fh))

    # ---------------------------------------------------------------- 查询
    def __len__(self) -> int:
        return len(self._tables)

    def __contains__(self, tid) -> bool:
        return tid in self._tables

    def get(self, tid: str) -> dict:
        if tid not in self._tables:
            raise KeyError(f'unknown table {tid}, available: {", ".join(self._tables)}')
        return self._tables[tid]

    def ids(self) -> list:
        return list(self._tables)

    def list(self) -> list[dict]:
        """一行摘要，给 MCP 的 search_tables 用。"""
        return [
            {'book': t['book'], 'table_id': t['table_id'], 'label': t['label'],
             'title': t['title'], 'book_page': t['book_page'], 'kind': t['kind'],
             'key': t['key']['name'] + ('/' + t['key']['unit']
                                        if t['key']['unit'] != '—' else ''),
             'columns': [c['name'] for c in t['cols']]}
            for t in self._tables.values()
        ]

    def lookup(self, table_id: str, key, column=None) -> dict:
        """查表入口。所有查表都经过这里，以便 calculate 记录出处。"""
        r = self._lookup(table_id, key, column)
        r['key'] = key
        _record(self.book, table_id, r)
        return r

    # ---------------------------------------------------------------- 内部
    def _wrap(self, t: dict, ci: int, value) -> dict:
        return {
            'book': t['book'], 'table_id': t['table_id'], 'label': t['label'],
            'title': t['title'], 'book_page': t['book_page'],
            'column': t['cols'][ci]['name'],
            'value': value, 'unit': t['cols'][ci]['unit'],
            'is_range': isinstance(value, list), 'note': t.get('note', ''),
            'warning': t.get('warning'),
        }

    def _lookup(self, table_id: str, key, column=None) -> dict:
        t = self.get(table_id)
        ci = _col_index(t, column)
        kind = t['kind']

        if kind == 'exact':
            xs = t['xs']
            try:
                i = xs.index(key)
            except ValueError:
                raise ValueError(f"{t['label']} 无 {t['key']['name']}={key}；可选 {xs}") from None
            return self._wrap(t, ci, t['data'][i][ci])

        if kind == 'interp':
            xs = [x for x, row in zip(t['xs'], t['data']) if row[ci] is not None]
            ys = [row[ci] for row in t['data'] if row[ci] is not None]
            if not (xs[0] <= key <= xs[-1]):
                raise ValueError(
                    f"{t['label']} 只覆盖 {t['key']['name']} ∈ [{xs[0]}, {xs[-1]}]，收到 {key}。"
                    f"超出范围应换公式或换表，不能外推。")
            if key in xs:
                return self._wrap(t, ci, ys[xs.index(key)])
            for j in range(len(xs) - 1):
                if xs[j] < key < xs[j + 1]:
                    # 跨段（空档）不能插值：110 与 220 之间是"不修正"平段，
                    # 按直线连过去会把 210.1 算成 0.327（正确应≈0.003）。
                    same_seg = any(j in seg and j + 1 in seg for seg in segments(xs))
                    if not same_seg:
                        raise ValueError(
                            f"{t['label']} 的 {t['key']['name']} 在 {xs[j]}~{xs[j + 1]} 之间是"
                            f"空档（不适用段），不能跨段插值；请落在表内的连续段上。")
                    f = (key - xs[j]) / (xs[j + 1] - xs[j])
                    return self._wrap(t, ci, round(ys[j] + f * (ys[j + 1] - ys[j]), 4))
            raise AssertionError('unreachable')

        if kind == 'range':
            for (lo, hi), row in zip(t['ranges'], t['data']):
                upper_ok = (hi is None) or (key <= hi)
                # 区间含上界；lo==0 表示"从 0 起"，但仍要拒绝负值
                lower_ok = (lo is None) or (key > lo) or (lo == 0 and key >= 0)
                if lower_ok and upper_ok:
                    return self._wrap(t, ci, row[ci])
            raise ValueError(f"{t['label']} 未覆盖 {t['key']['name']}={key}")

        raise ValueError(f"{t['label']} 未知类型 {kind}")

    # ---------------------------------------------------------------- 自检
    def invariants(self) -> list:
        """结构不变量：抓 OCR 掉格、错位、非单调。

        所有表型都要校验「键数与行数相等、每行宽度等于列数」；插值表再校验键
        严格递增与段内单调。注意 t8_8_deta 的 n_s 序列在 120→210 之间有空档
        （不修正段），是两条分支拼在一张表里，单调性只在各自连续段内成立。
        """
        bad = []
        for tid, t in self._tables.items():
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
            for seg in segments(xs):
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

    # ---------------------------------------------------------------- 文本
    def render(self, table_id: str, max_rows: int = 40) -> str:
        """把表还原成文本网格，供回答里引用。"""
        t = self.get(table_id)
        head = ' | '.join([t['key']['name']] + [
            f"{c['name']}({c['unit']})" if c['unit'] != '—' else c['name']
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
                    keys.append(f'>{lo:g}~{hi:g}')   # 区间含上界、不含下界
        else:
            keys = [str(x) for x in t['xs']]
        for k, row in list(zip(keys, t['data']))[:max_rows]:
            lines.append(' | '.join([k] + ['—' if v is None else str(v) for v in row]))
        if t.get('note'):
            lines.append(f"注：{t['note']}")
        return '\n'.join(lines)
