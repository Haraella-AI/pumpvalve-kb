# -*- coding: utf-8 -*-
"""断言执行器（通用）。

断言属于书的数据，存在 ``compute/<book>/table_checks.json``：

    {"lookup":     [[表号, 键, 列, 期望值], ...],
     "efficiency": [[Q, n_s, kind, 期望总效率或 null], ...]}

``lookup`` 段逐条查表比对；``efficiency`` 段调用该书的组合函数
（由书提供，签名 ``fn(q_m3h, ns, kind) -> dict``，返回含 ``efficiency_pct``）。
本模块只负责跑，不持有任何期望值。
"""
from __future__ import annotations

import json
import os


def load_checks(book_dir: str) -> dict:
    """读一本书的断言；兼容旧形状（扁平列表＝只有单表断言）。"""
    path = os.path.join(book_dir, 'table_checks.json')
    if not os.path.exists(path):
        return {"lookup": [], "efficiency": []}
    with open(path, encoding='utf-8') as fh:
        data = json.load(fh)
    if isinstance(data, dict):
        return {"lookup": list(data.get('lookup') or []),
                "efficiency": list(data.get('efficiency') or [])}
    return {"lookup": list(data), "efficiency": []}


def _close(got, want, rtol=0.005) -> bool:
    if isinstance(want, (list, tuple)):
        if not isinstance(got, (list, tuple)) or len(got) != len(want):
            return False
        return all(_close(g, w, rtol) for g, w in zip(got, want))
    return abs(got - want) <= abs(want) * rtol + 1e-9


def _fmt(v) -> str:
    if isinstance(v, (list, tuple)):
        return "(" + ", ".join(f"{x:.4g}" for x in v) + ")"
    return f"{v:.4g}"


def run_examples(engine, verbose: bool = True) -> tuple:
    """跑一本书的公式断言（原书印刷值回归），返回 ``(总数, 失败数)``。

    断言参数在本书的查表上下文中执行，公式内部 ``lookup`` 才会落到本书的表。
    """
    from .formula import use_engine  # noqa: PLC0415

    total = fail = 0
    for f in engine.formulas.values():
        for ex in f.examples:
            params, want = ex[0], ex[1]
            total += 1
            try:
                with use_engine(engine):
                    got = f.fn(**params)
            except Exception as e:  # noqa: BLE001
                fail += 1
                print(f'  ERR  {engine.slug}:{f.id:20s} {e}')
                continue
            if isinstance(got, dict):
                got = got.get("value")
            if not _close(got, want):
                fail += 1
                print(f'  FAIL {engine.slug}:{f.id:20s} p{f.book_page}  '
                      f'got={got!r}  want={want!r}  {params}')
            elif verbose:
                print(f'  ok   {engine.slug}:{f.id:20s} p{f.book_page}  '
                      f'{_fmt(got)} ≈ {_fmt(want)}')
    return total, fail


def run(engine, verbose: bool = True) -> tuple:
    """跑一本书的断言，返回 ``(总数, 失败数)``。"""
    total = fail = 0
    book = engine.slug
    checks = engine.checks

    for tid, key, col, want in checks["lookup"]:
        total += 1
        try:
            got = engine.lookup(tid, key, col)['value']
        except Exception as e:  # noqa: BLE001
            fail += 1
            print(f'  ERR  {book}:{tid}({key}) {e}')
            continue
        if got != want:
            fail += 1
            print(f'  FAIL {book}:{tid}({key},{col}) got={got!r} want={want!r}')
        elif verbose:
            print(f'  ok   {book}:{tid:20s} {str(key):12s} -> {got}')

    if checks["efficiency"] and engine.efficiency is None:
        fail += 1
        print(f'  FAIL {book} 有组合断言但未提供 efficiency()')
    else:
        for q, ns, kind, want in checks["efficiency"]:
            total += 1
            try:
                got = engine.efficiency(q, ns, kind)['efficiency_pct']
            except ValueError:
                if want is None:
                    if verbose:
                        print(f'  ok   {book}:efficiency({q},{ns},{kind}) 正确拒绝（超范围）')
                    continue
                fail += 1
                print(f'  ERR  {book}:efficiency({q},{ns},{kind}) 不该报错')
                continue
            if want is None or abs(got - want) > 0.01:
                fail += 1
                print(f'  FAIL {book}:efficiency({q},{ns},{kind}) got={got} want={want}')
            elif verbose:
                print(f'  ok   {book}:efficiency({q},{ns},{kind}) -> {got}%')
    return total, fail
