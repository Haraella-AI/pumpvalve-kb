# -*- coding: utf-8 -*-
"""计算资产总入口：发现各书引擎，按全局 id 跨书解析。

一本书 = ``compute/<slug>/`` 一个目录，自带引擎实例与数据（见目录下的
``__init__.py``）。本模块不实现任何计算，只做三件事：

1. 发现在装的书目，逐一装载；某本书装载失败只把它记进 ``UNAVAILABLE``，
   不影响其他书。
2. 把表号 / 公式 id 统一成**全局 id** ``<book>:<local_id>``（如
   ``modern-pump-design:t8_9_k``），并据此解析到具体某本书。
3. 提供与具体书无关的统一入口（calculate / lookup / list_* / selftest）。

为什么 id 要带书目前缀
----------------------
表号与公式 id 只在书内唯一，页码也是。若对外只给短 id，调用方就必须额外
说明"是哪本书"，而派发层只能在几本书之间猜——那正是错的来源。把书目前缀
写进 id 之后，一个 id 自己就说明了归属：前缀缺失是明确的调用错误，前缀
不认识也是明确的错误，没有"挑一本"的余地。前缀就是 ``book.yaml`` 的
slug，和检索结果的 ``book`` 字段、``read_page`` 的 ``book`` 参数同名同值。

**调用方受限书目**：服务端只该看到 ``books/*/book.yaml`` 里 applies_to 覆盖的
书。计算层不读 book.yaml（那是 server 的事），所以每个入口都接受可选的
``books`` 白名单；给了就只在这些书里解析，没给就查全部在装的书。

服务端只与本模块打交道；工具签名与返回字段与书数无关。
"""
from __future__ import annotations

import importlib.util
import os

from .kernel import Engine  # noqa: F401  re-export 方便调用方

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


# ---------------------------------------------------------------- 全局 id
def gid(book: str, local: str) -> str:
    """<book>:<local_id>。"""
    return f"{book}:{local}"


def split_gid(value: str) -> tuple:
    """全局 id → (book, local_id)；没有前缀时 book 为空串。"""
    book, sep, local = str(value or "").partition(":")
    if not sep:
        return "", str(value or "")
    return book.strip(), local.strip()


def _no_prefix(value: str, kind: str) -> KeyError:
    example = next(iter(ENGINES), "<book>")
    return KeyError(
        f"{kind} id {value!r} 缺少书目前缀，应为 <book>:<id>（如 {example}:{value}）")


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


def resolve_table(table_id: str, books=None):
    """(引擎, 表) —— table_id 必须是 ``<book>:<local_id>``。"""
    book, local = split_gid(table_id)
    if not book:
        raise _no_prefix(table_id, "表")
    eng = _restricted(book, _pool(books), books)
    return eng, eng.table(local)


def resolve_formula(formula_id: str, books=None):
    """(引擎, 公式) —— formula_id 必须是 ``<book>:<local_id>``。"""
    book, local = split_gid(formula_id)
    if not book:
        raise _no_prefix(formula_id, "公式")
    eng = _restricted(book, _pool(books), books)
    return eng, eng.formula(local)


# ---------------------------------------------------------------- 统一入口
def globalize(out: dict, formula_id: str) -> dict:
    """把引擎结果里的 id 改写成全局 id：公式 id 与内部查表的表号。

    引擎只认本书短 id，对外一律 ``<book>:<local_id>``。服务端与本模块的
    :func:`calculate` 都走这里，避免各拼一遍后漂移。
    """
    out["formula_id"] = formula_id
    # 公式内部查表拿到的系数也要带全局 id，调用方才能脱离上下文复现
    out["lookups"] = [dict(l, table_id=gid(l["book"], l["table_id"]))
                      for l in out.get("lookups") or []]
    return out


def calculate(formula_id: str, books=None, **params) -> dict:
    eng, _ = resolve_formula(formula_id, books)
    return globalize(eng.calculate(split_gid(formula_id)[1], **params), formula_id)


def lookup(table_id: str, key, column=None, books=None) -> dict:
    eng, _ = resolve_table(table_id, books)
    out = eng.lookup(split_gid(table_id)[1], key, column)
    out["table_id"] = table_id
    return out


def list_formulas(books=None, with_params: bool = False) -> list:
    """所有书的公式摘要，条目带全局 id 与 local_id。

    ``with_params=True`` 时逐条附上参数签名（``q_m3s``、``n_rpm=2950``）。服务端
    的 scripted / search_formulas 需要它才能告诉模型怎么调。
    """
    out = []
    for eng in _pool(books):
        for f in eng.list_formulas():
            item = dict(f, book=eng.slug, local_id=f["id"], id=gid(eng.slug, f["id"]))
            if with_params:
                item["params"] = eng.signature(f["id"])
            out.append(item)
    return out


def list_tables(books=None) -> list:
    """所有书的表摘要，条目带全局 table_id 与 local_id。"""
    out = []
    for eng in _pool(books):
        for t in eng.list_tables():
            out.append(dict(t, book=eng.slug,
                            local_id=t["table_id"],
                            table_id=gid(eng.slug, t["table_id"])))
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
