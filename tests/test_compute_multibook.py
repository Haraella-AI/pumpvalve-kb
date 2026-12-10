# -*- coding: utf-8 -*-
"""跨书计算测试：全局 id 的解析、白名单与 cite 归属。

库里现在只有一本书，所以这里把同一份引擎以另一个 slug 注册进派发层，测试结束
还原，不落盘、不改真实数据。

    1. 全局 id <book>:<id> 解析到对应引擎；短 id 直接报错
    2. books 白名单：泵服务不该算出阀书的数
    3. cite 与书名来自资产自身所属的书
    4. list_* / search_* 跨书时每条都带 book 与全局 id

    python tests/test_compute_multibook.py
"""
import json
import os
import sys
from dataclasses import replace

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

import compute as KB  # noqa: E402
from compute.kernel import Engine, FormulaRegistry, TableSet  # noqa: E402
from compute.kernel import lookup as kb_lookup  # noqa: E402
from server.common import catalog  # noqa: E402
from server.pump import server as S  # noqa: E402

BOOK = "modern-pump-design"
FAKE = "fixture-book"


def _fake_engine() -> Engine:
    """把本书的资产复制一份、改挂到另一个 slug 上——模拟两本书有同名表号。"""
    real = KB.ENGINES[BOOK]
    tables = TableSet(FAKE, [dict(t) for t in real.tables._tables.values()])
    formulas = FormulaRegistry(FAKE)
    for f in real.formulas.values():
        formulas.add(replace(f, book=FAKE))
    eng = Engine(FAKE, tables, formulas, real.book_dir, checks=real.checks,
                 efficiency=real.efficiency)
    return eng


def _fake_book() -> catalog.Book:
    real = catalog.get(BOOK)
    return catalog.Book(slug=FAKE, title="测试用第二本书",
                        domains=("pump",), applies_to=("pump",),
                        path=real.path, pages=real.pages)


class _restore:
    """临时改派发层与书目，退出时还原。"""

    def __init__(self):
        self.engines = dict(KB.ENGINES)
        self.library = S._library

    def __enter__(self):
        KB.ENGINES[FAKE] = _fake_engine()
        S._library = lambda: [catalog.get(BOOK), _fake_book()]
        S._state.clear()          # 页面资产索引按书缓存，换书必须失效
        return self

    def __exit__(self, *exc):
        KB.ENGINES.clear()
        KB.ENGINES.update(self.engines)
        S._library = self.library
        S._state.clear()
        return False


def test_global_id_dispatch():
    with _restore():
        out = KB.calculate(f"{BOOK}:ns", n_rpm=2950, q_m3s=0.025, h_m=80)
        assert out["book"] == BOOK and out["formula_id"] == f"{BOOK}:ns"

        out = KB.calculate(f"{FAKE}:ns", n_rpm=2950, q_m3s=0.025, h_m=80)
        assert out["book"] == FAKE and out["formula_id"] == f"{FAKE}:ns"

        # 同名短 id 不再被"挑一本"：缺前缀就是调用错误
        try:
            KB.calculate("ns", n_rpm=2950, q_m3s=0.025, h_m=80)
        except KeyError as e:
            assert "前缀" in str(e), e
        else:
            raise AssertionError("短 id 不该被解析")

        # 表同理
        assert KB.lookup(f"{FAKE}:t8_9_k", 90, "电动机 k")["book"] == FAKE
        assert KB.lookup(f"{BOOK}:t8_9_k", 90, "电动机 k")["book"] == BOOK


def test_kernel_lookup_cross_book():
    """公式内跨书查表：book= 与全局 id 两种写法都要落到那本书，不许越界。

    公式源码里写的是短 id，book= 负责补前缀；写全局 id 时前缀说了算。
    两种写法曾因派发层改签名而同时失效，且没有测试盯着。
    """
    with _restore():
        r = kb_lookup("t8_9_k", 90, "电动机 k", book=FAKE)
        assert r["book"] == FAKE and r["table_id"] == "t8_9_k", r

        r = kb_lookup(f"{FAKE}:t8_9_k", 90, "电动机 k")
        assert r["book"] == FAKE, r

        # 未登记的书：派发层直接报错，不能退化成"当前书"或别书
        try:
            kb_lookup("t8_9_k", 90, "电动机 k", book="no-such-book")
        except KeyError as e:
            assert "no-such-book" in str(e), e
        else:
            raise AssertionError("未登记的书仍被查表")


def test_cite_names_asset_book():
    """两本书在库里时，公式与表的 cite 仍带自己那本书的书名。"""
    with _restore():
        c = json.loads(S.calculate(f"{FAKE}:motor_power", {"P_kW": 35.2}))
        assert c["book"] == FAKE
        assert c["book_title"] == "测试用第二本书"
        assert "《测试用第二本书》" in c["cite"], c["cite"]

        lk = json.loads(S.lookup_table(f"{FAKE}:t8_9_k", 90, "电动机 k"))
        assert lk["book"] == FAKE
        assert "table_title" in lk and "title" not in lk, sorted(lk)
        assert "《测试用第二本书》" in lk["cite"], lk["cite"]


def test_cross_book_listing():
    with _restore():
        idx = json.loads(S.search_formulas())
        assert idx["mode"] == "章节索引"
        assert set(idx["books"]) == {BOOK, FAKE}, idx["books"]

        idx = json.loads(S.search_tables())
        assert idx["total"] == 108, idx["total"]
        assert set(idx["books"]) == {BOOK, FAKE}, idx["books"]

        # 重名时两本都列出来，每条带全局 id，而不是替调用方挑一本
        tl = json.loads(S.search_tables("余量"))
        assert tl["count"] == 2, tl["count"]
        assert {t["book"] for t in tl["tables"]} == {BOOK, FAKE}
        assert {t["table_id"] for t in tl["tables"]} == {
            f"{BOOK}:t8_9_k", f"{FAKE}:t8_9_k"}, tl["tables"]


def test_books_whitelist_is_enforced():
    """计算层的 books 白名单：泵服务不该算出阀书的数。

    白名单由 server 按 book.yaml 的 applies_to 生成；compute 不认识 book.yaml，
    但必须尊重传进来的范围——越界与"没装引擎"是两种错，不能混成一句未知公式。
    """
    with _restore():
        try:
            KB.calculate(f"{FAKE}:ns", books=[BOOK], n_rpm=2950, q_m3s=0.02, h_m=50)
        except KeyError as e:
            assert FAKE in str(e), e
        else:
            raise AssertionError("白名单外的书仍被用来计算")

        assert {f["book"] for f in KB.list_formulas(books=[BOOK])} == {BOOK}
        assert {t["book"] for t in KB.list_tables(books=[BOOK])} == {BOOK}


def test_server_rejects_unregistered_prefix():
    with _restore():
        out = json.loads(S.calculate(f"{FAKE}:ns", {"n_rpm": 2950, "q_m3s": 0.02, "h_m": 50}))
        assert out["book"] == FAKE          # 已登记，能算

    # 还原后同一前缀应报 unknown_book，并列出可用书目
    out = json.loads(S.calculate(f"{FAKE}:ns", {"n_rpm": 2950, "q_m3s": 0.02, "h_m": 50}))
    assert out["reason"] == "unknown_book", out
    assert BOOK in [b["slug"] for b in out["books"]], out


if __name__ == "__main__":
    failed = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print("  ok   %s" % name)
            except Exception as e:  # noqa: BLE001
                failed += 1
                print("  FAIL %s: %s" % (name, e))
    print("\n%s" % ("通过" if not failed else "%d 项失败" % failed))
    sys.exit(1 if failed else 0)
