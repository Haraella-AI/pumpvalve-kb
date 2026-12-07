# -*- coding: utf-8 -*-
"""book.yaml 契约测试：字段缺失要报错，标签筛选要准。

    python tests/test_catalog.py
"""
import os
import sys
import uuid
from pathlib import Path

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

from server.common import catalog  # noqa: E402

PUMP = "modern-pump-design"

# 临时目录放在仓库内且不删：系统 %TEMP% 在受限环境里连 chmod/删除都不允许，
# TemporaryDirectory 的清理会抛 WinError 5（3.12 的 ignore_cleanup_errors 也挡不住）。
TMP = Path(REPO) / "data" / "work" / "_test"
TMP.mkdir(parents=True, exist_ok=True)


def _tmpdir() -> Path:
    d = TMP / uuid.uuid4().hex[:8]
    d.mkdir(parents=True)
    return d


def test_missing_field_raises():
    d = _tmpdir() / "broken-book"
    d.mkdir()
    (d / "book.yaml").write_text(
        "slug: broken-book\ntitle: 缺字段的书\n", encoding="utf-8")
    try:
        catalog.load_book(d)
    except ValueError as e:
        assert "domains" in str(e) and "applies_to" in str(e)
    else:
        raise AssertionError("缺 domains/applies_to 必须报错，不能默默用目录名猜学科")


def test_string_domains_normalized():
    d = _tmpdir() / "x-book"
    d.mkdir()
    (d / "book.yaml").write_text(
        "slug: x-book\ntitle: X\ndomains: Mechanical, 化工\napplies_to: [pump, VALVE]\n",
        encoding="utf-8")
    b = catalog.load_book(d)
    assert b.domains == ("mechanical", "化工")
    assert b.applies_to == ("pump", "valve")


def test_pump_book_fields():
    b = catalog.get(PUMP)
    assert b.domains == ("pump", "mechanical"), b.domains
    assert b.applies_to == ("pump",), b.applies_to


def test_select_by_domain():
    assert PUMP in [b.slug for b in catalog.select(domains="mechanical")]
    assert PUMP in [b.slug for b in catalog.select(domains="pump")]
    assert catalog.select(domains="chemical") == [], "泵书没标 chemical，不该被选中"


def test_select_by_service():
    assert PUMP in [b.slug for b in catalog.select(applies_to="pump")]
    assert catalog.select(applies_to="valve") == [], "泵书没标 applies_to: valve"


def test_select_combines_domain_and_service():
    assert catalog.select(domains="mechanical", applies_to="pump")
    assert catalog.select(domains="chemical", applies_to="pump") == []


def test_missing_field_raises():
    d = _tmpdir() / "broken-book"
    d.mkdir()
    (d / "book.yaml").write_text(
        "slug: broken-book\ntitle: 缺字段的书\n", encoding="utf-8")
    try:
        catalog.load_book(d)
    except ValueError as e:
        assert "domains" in str(e) and "applies_to" in str(e)
    else:
        raise AssertionError("缺 domains/applies_to 必须报错，不能默默用目录名猜学科")


def test_string_domains_normalized():
    d = _tmpdir() / "x-book"
    d.mkdir()
    (d / "book.yaml").write_text(
        "slug: x-book\ntitle: X\ndomains: Mechanical, 化工\napplies_to: [pump, VALVE]\n",
        encoding="utf-8")
    b = catalog.load_book(d)
    assert b.domains == ("mechanical", "化工")
    assert b.applies_to == ("pump", "valve")


if __name__ == "__main__":
    failed = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"  ok   {name}")
            except Exception as e:  # noqa: BLE001
                failed += 1
                print(f"  FAIL {name}: {e}")
    print(f"\n{'通过' if not failed else str(failed) + ' 项失败'}")
    sys.exit(1 if failed else 0)
