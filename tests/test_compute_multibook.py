# -*- coding: utf-8 -*-
"""跨书计算测试：两本引擎里都有同一个表号 / 公式 id 时的行为。

`test_multibook.py` 用两本假书验证检索与取页；本文件验证计算资产的派发：
  1. 表号跨书重名 → 不带 book 抛歧义并附候选，给了 book 精确命中
  2. 公式 id 跨书重名 → 同上
  3. calculate / lookup_table 的 cite 与书名来自资产自身，而不是「库里只有一本」的特判
  4. list_formulas / list_tables 带 book，且能按 book 过滤

库里现在只有一本书，所以这里把同一份引擎以另一个 slug 注册进派发层，
测试结束还原，不落盘、不改真实数据。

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
        return self

    def __exit__(self, *exc):
        KB.ENGINES.clear()
        KB.ENGINES.update(self.engines)
        S._library = self.library
        return False


def test_table_ambiguity():
    with _restore():
        try:
            KB.lookup("t8_9_k", 90, "电动机 k")
            raise AssertionError("跨书重名却直接取到了值")
        except KB.Ambiguous as e:
            assert sorted(e.candidates) == sorted([BOOK, FAKE]), e.candidates
        r = KB.lookup("t8_9_k", 90, "电动机 k", book=BOOK)
        assert r["value"] == 1.1 and r["book"] == BOOK


def test_formula_ambiguity():
    with _restore():
        try:
            KB.calculate("ns", n_rpm=2950, q_m3s=0.025, h_m=80)
            raise AssertionError("跨书重名却直接算出了值")
        except KB.Ambiguous as e:
            assert FAKE in e.candidates, e.candidates
        out = KB.calculate("ns", book=BOOK, n_rpm=2950, q_m3s=0.025, h_m=80)
        assert out["book"] == BOOK


def test_cite_names_asset_book():
    """两本书在库里时，公式与表的 cite 仍带自己那本书的书名。"""
    with _restore():
        c = json.loads(S.calculate("motor_power", {"P_kW": 35.2}, BOOK))
        assert c["book"] == BOOK
        assert c["book_title"] == "现代泵理论与设计"
        assert "《现代泵理论与设计》" in c["cite"], c["cite"]

        lk = json.loads(S.lookup_table("t8_9_k", 90, "电动机 k", BOOK))
        assert lk["book"] == BOOK
        assert "table_title" in lk and "title" not in lk, sorted(lk)
        assert "《现代泵理论与设计》" in lk["cite"], lk["cite"]


def test_list_filter_by_book():
    with _restore():
        fl = json.loads(S.list_formulas("", "", FAKE))
        assert fl["mode"] == "章节索引", fl
        assert {c["book"] for c in fl["chapters"]} == {FAKE}
        fl = json.loads(S.list_formulas("", "", BOOK))
        assert {c["book"] for c in fl["chapters"]} == {BOOK}

        tl = json.loads(S.list_tables("", "", FAKE))
        assert tl["count"] == 54, tl["count"]
        assert {t["book"] for t in tl["tables"]} == {FAKE}

        # 重名时两本都列出来，让调用方看得到，而不是替他挑一本
        tl = json.loads(S.list_tables("余量", ""))
        assert tl["count"] == 2, tl["count"]
        assert {t["book"] for t in tl["tables"]} == {BOOK, FAKE}


def test_books_whitelist_is_enforced():
    """计算层的 books 白名单：泵服务不该算出阀书的数。

    白名单由 server 按 book.yaml 的 applies_to 生成；compute 不认识 book.yaml，
    但必须尊重传进来的范围——越界与"没装引擎"是两种错，不能混成一句未知公式。
    """
    with _restore():
        try:
            KB.calculate("ns", book=FAKE, books=[BOOK], n_rpm=2950, q_m3s=0.02, h_m=50)
        except KeyError as e:
            assert FAKE in str(e), e
        else:
            raise AssertionError("白名单外的书仍被用来计算")

        assert {f["book"] for f in KB.list_formulas(books=[BOOK])} == {BOOK}
        assert {t["book"] for t in KB.list_tables(books=[BOOK])} == {BOOK}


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
