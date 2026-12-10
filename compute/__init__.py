# -*- coding: utf-8 -*-
"""计算资产总入口：发现各书引擎，按 id 跨书解析。

一本书 = ``compute/<slug>/`` 一个目录，自带引擎实例与数据（见目录下的
``__init__.py``）。本模块不实现任何计算，只做三件事：

1. 发现在装的书目，逐一装载；某本书装载失败只把它记进 ``UNAVAILABLE``，
   不影响其他书。
2. 按表号 / 公式 id 解析到具体某本书。两本书重名且没指定 book 时抛
   :class:`compute.kernel.Ambiguous`，附候选书目，绝不替调用方挑一本。
3. 提供与具体书无关的统一入口（calculate / lookup / list_* / selftest）。

**调用方受限书目**：服务端只该看到 ``books/*/book.yaml`` 里 applies_to 覆盖的
书。计算层不读 book.yaml（那是 server 的事），所以每个入口都接受可选的
``books`` 白名单；给了就只在这些书里解析，没给就查全部在装的书。

服务端只与本模块打交道；工具签名与返回字段与书数无关。
"""
from __future__ import annotations

import importlib.util
import os

from .kernel import Ambiguous, Engine  # noqa: F401  re-export 方便调用方

HERE = os.path.dirname(os.path.abspath(__file__))
RESERVED = {"kernel", "__pycache__"}

ENGINES: dict = {}
UNAVAILABLE: dict = {}


def _book_dirs() -> list:
    return sorted(
        d for d in os.listdir(HERE)
        if os.path.isdir(os.path.join(HERE, d))
        and d not in RESERVED and not d.startswith(('.', '_')))


def _load(slug: str) -> Engine:
    path = os.path.join(HERE, slug, "__init__.py")
    if not os.path.exists(path):
        raise FileNotFoundError(f"{slug} 缺 __init__.py")
    spec = importlib.util.spec_from_file_location(
        "compute_book_" + slug.replace('-', '_'), path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    engine = getattr(mod, "ENGINE", None)
    if engine is None:
        raise RuntimeError(f"{slug}/__init__.py 没有导出 ENGINE")
    return engine


def _discover() -> None:
    ENGINES.clear()
    UNAVAILABLE.clear()
    for slug in _book_dirs():
        try:
            ENGINES[slug] = _load(slug)
        except Exception as e:  # noqa: BLE001  一本书坏掉不牵连其他书
            UNAVAILABLE[slug] = f"{type(e).__name__}: {e}"


_discover()


def books() -> list:
    return list(ENGINES)


def engine(slug: str) -> Engine:
    if slug in ENGINES:
        return ENGINES[slug]
    raise KeyError(f"未装载的书目 {slug!r}，现有：{', '.join(ENGINES) or '（空）'}"
                   + (f"；装载失败：{UNAVAILABLE[slug]}" if slug in UNAVAILABLE else ""))


# ---------------------------------------------------------------- 解析
def _pool(books=None) -> list:
    """本次调用允许的书引擎。``books`` 为空表示不设限。"""
    if not books:
        return list(ENGINES.values())
    want = set(books)
    return [e for slug, e in ENGINES.items() if slug in want]


def _restricted(book: str, pool: list, books=None) -> Engine:
    """在给定白名单里取一本书；越界与未装载分开报，免得调用方以为只是拼错 id。"""
    if book not in ENGINES:
        raise KeyError(f"书目 {book!r} 没有可用的计算引擎（在装："
                       f"{', '.join(ENGINES) or '（空）'}）")
    allowed = {e.slug for e in pool}
    if books and book not in allowed:
        raise KeyError(f"书目 {book!r} 不在本次调用允许的范围内，可用："
                       f"{', '.join(sorted(allowed)) or '（空）'}")
    return ENGINES[book]


def _candidates(kind: str, name: str, hits: list):
    """多本命中：有 book 直取，否则抛歧义。"""
    if len(hits) == 1:
        return hits[0]
    raise Ambiguous(kind, name, [e.slug for e in hits])


def resolve_table(table_id: str, book: str = "", books=None):
    """(引擎, 表) —— 表号只在书内唯一。"""
    pool = _pool(books)
    if book:
        eng = _restricted(book, pool, books)
        return eng, eng.table(table_id)
    hits = [e for e in pool if table_id in e.tables]
    if not hits:
        raise KeyError(f"未知表 {table_id}，可用："
                       f"{', '.join(sorted({t['table_id'] for e in pool for t in e.tables.list()}))}")
    eng = _candidates("表", table_id, hits)
    return eng, eng.table(table_id)


def resolve_formula(formula_id: str, book: str = "", books=None):
    """(引擎, 公式) —— 公式 id 只在书内唯一。"""
    pool = _pool(books)
    if book:
        eng = _restricted(book, pool, books)
        return eng, eng.formula(formula_id)
    hits = [e for e in pool if formula_id in e.formulas]
    if not hits:
        raise KeyError(f"未知公式 {formula_id}")
    eng = _candidates("公式", formula_id, hits)
    return eng, eng.formula(formula_id)


# ---------------------------------------------------------------- 统一入口
def calculate(formula_id: str, book: str = "", books=None, **params) -> dict:
    eng, _ = resolve_formula(formula_id, book, books)
    return eng.calculate(formula_id, **params)


def lookup(table_id: str, key, column=None, book: str = "", books=None) -> dict:
    eng, _ = resolve_table(table_id, book, books)
    return eng.lookup(table_id, key, column)


def list_formulas(book: str = "", books=None, with_params: bool = False) -> list:
    """所有书的公式摘要，带 book；book 为空时列全部。

    ``with_params=True`` 时逐条附上参数签名（``q_m3s``、``n_rpm=2950``）。服务端
    的 list_formulas 需要它才能告诉模型怎么调；不给就只剩 id，模型只能猜参数名。
    """
    out = []
    for eng in _pool(books):
        if book and eng.slug != book:
            continue
        for f in eng.list_formulas():
            item = dict(f, book=eng.slug)
            if with_params:
                item["params"] = eng.signature(f["id"])
            out.append(item)
    return out


def list_tables(book: str = "", books=None) -> list:
    out = []
    for eng in _pool(books):
        if book and eng.slug != book:
            continue
        out.extend(eng.list_tables())
    return out


def selftest(verbose: bool = True) -> tuple:
    """逐书跑断言，返回 (总数, 失败数)。"""
    total = fail = 0
    for eng in ENGINES.values():
        t, f = eng.selftest(verbose)
        total += t
        fail += f
    print(f"\n{total - fail}/{total} 通过（{len(ENGINES)} 本书）")
    for slug, why in UNAVAILABLE.items():
        print(f"  !! {slug} 装载失败：{why}")
    return total, fail
