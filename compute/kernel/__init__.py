# -*- coding: utf-8 -*-
"""公用内核，不含任何一本书的数据。

只放通用机制：表集、插值、区间、查表轨迹、公式注册与装载、断言执行、
引擎外壳与跨书歧义。一本书的全部数值与专属逻辑都在 ``compute/<slug>/``。
"""
from __future__ import annotations

G = 9.81          # 书内统一取值 m/s²
RHO_W = 1000.0    # 常温清水 kg/m³

from .checks import load_checks, run as run_checks  # noqa: E402
from .engine import Engine  # noqa: E402
from .errors import Ambiguous  # noqa: E402
from .formula import (  # noqa: E402
    Formula,
    FormulaRegistry,
    current_engine,
    formula,
    use_engine,
)
from .tables import TableSet, tracing  # noqa: E402


def tables() -> TableSet:
    """当前计算所属书的表集。公式源码里用它取列名、键等元信息。"""
    eng = current_engine()
    if eng is None:
        raise RuntimeError("不在任何书的计算上下文中：公式里的 tables() 只能经 calculate 调用")
    return eng.tables


def lookup(table_id: str, key, column=None, book: str = ""):
    """公式内部查表。

    默认落到"当前计算所属的书"。表号可写本书短 id，也可写全局 id
    （``<book>:<local_id>``）：前缀是本册时直接查，指向别册时由派发层解析，
    并限定在该册内（越界即报错，不会悄悄落到别的书）。

    显式给 ``book`` 等价于给短 id 补前缀：短 id 补成 ``book:table_id``，全局 id
    则原样使用。它同时用于"当前不在任何计算上下文、只想取某书某表"的场合。
    """
    from compute import gid, resolve_table, split_gid  # noqa: PLC0415  延迟导入避免环

    eng = current_engine()
    owner, local = split_gid(table_id)
    if book and not owner:
        owner = book
    if not owner:
        if eng is None:
            raise RuntimeError("不在任何书的计算上下文中：lookup() 只能经 calculate 调用")
        return eng.lookup(table_id, key, column)
    if eng is not None and owner == eng.slug:
        return eng.lookup(local, key, column)
    target, _ = resolve_table(gid(owner, local), books=[owner])
    return target.lookup(local, key, column)


__all__ = [
    "G", "RHO_W",
    "Ambiguous", "Engine", "Formula", "FormulaRegistry", "TableSet",
    "current_engine", "formula", "load_checks", "lookup", "run_checks",
    "tables", "tracing", "use_engine",
]
