# -*- coding: utf-8 -*-
"""本次审查修复的回归用例：图号、索引布局、表插值、大小写、鉴权 fail-closed。

    python tests/test_regressions.py
"""
import json
import os
import subprocess
import sys
import uuid
from pathlib import Path

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

from compute import formulas, tables  # noqa: E402
from server.common import paths  # noqa: E402
from server.common.search import Searcher  # noqa: E402
from server.pump import server as S  # noqa: E402

TMP = Path(REPO) / "data" / "work" / "_test"
TMP.mkdir(parents=True, exist_ok=True)


def test_figure_never_matches_by_substring():
    """图3-2 不存在时必须报未找到，不能返回图3-20。"""
    d, err = S._book_or_error("")
    assert not err
    fig, candidates = S._fig_lookup(d, "图3-2")
    assert fig is None and not candidates, (fig, candidates)
    fig, _ = S._fig_lookup(d, "图3-20")
    assert fig and fig["fig_id"] == "图3-20"
    # 长破折号与空格仍要能命中
    fig, _ = S._fig_lookup(d, "图 6 — 26")
    assert fig and fig["fig_id"] == "图6-26"


def test_figure_tool_returns_error_not_wrong_image():
    res = S.get_figure("图3-2")
    payload = json.loads(res[0].text)
    assert payload.get("error") == "未找到该图", payload
    assert not [b for b in res if getattr(b, "type", "") == "image"]


def test_table_negative_key_rejected():
    try:
        tables.lookup("t8_9_k", -5, "电动机")
    except ValueError:
        pass
    else:
        raise AssertionError("负轴功率不应落进第一档")


def test_table_column_prefix_ambiguous():
    try:
        tables.lookup("t8_1_inlet", 100, "单级")
    except KeyError as e:
        assert "不唯一" in str(e)
    else:
        raise AssertionError("'单级' 同时命中流速/流量，必须报歧义")
    assert tables.lookup("t8_1_inlet", 100, "单级流量")["value"] == 100


def test_deta_interpolation_boundary():
    """表8-8 的 120/210 锚点补上后，边界不再跨空档插值。"""
    assert tables.lookup("t8_8_deta", 115)["value"] == 0.3
    assert tables.lookup("t8_8_deta", 210.1)["value"] == 0.003
    assert tables.efficiency(100, 115, "sub_lower")["delta_pct"] == 0.3


def test_search_is_case_insensitive():
    """NPSH / MPa 这类缩写在轻装（BM25）下也必须能查到。"""
    s = Searcher(light=True)
    for q in ("NPSH", "npsh", "MPa"):
        hits = s.search(q, 3)
        assert hits, f"{q} 在 BM25 下 0 条"


def test_corpus_ids_unique():
    chunks = [json.loads(line) for line in
              open(paths.chunks_path("modern-pump-design"), encoding="utf-8")]
    sections = [json.loads(line) for line in
                open(paths.sections_path("modern-pump-design"), encoding="utf-8")]
    assert len({c["chunk_id"] for c in chunks}) == len(chunks), "chunk_id 重号"
    assert len({s["section_id"] for s in sections}) == len(sections), "section_id 重号"
    ids = {s["section_id"] for s in sections}
    assert all(c["parent_id"] in ids for c in chunks), "chunk.parent_id 指向不存在的节"


def test_index_layout_per_book():
    root = TMP / ("idx-" + uuid.uuid4().hex[:8])
    base = root / "index"
    (base / "book-a").mkdir(parents=True)
    (base / "book-a" / "index_meta.json").write_text(
        json.dumps({"book": "book-a"}), encoding="utf-8")
    old = paths.DATA_DIR
    paths.DATA_DIR = root
    try:
        assert paths.index_dir("book-a") == base / "book-a"
        assert paths.index_dir("book-b") == base / "book-b"
        assert paths.index_write_dir("book-b") == base / "book-b"
    finally:
        paths.DATA_DIR = old


def test_index_legacy_flat_only_for_its_owner():
    root = TMP / ("legacy-" + uuid.uuid4().hex[:8])
    base = root / "index"
    base.mkdir(parents=True)
    (base / "index_meta.json").write_text(json.dumps({"book": "book-a"}), encoding="utf-8")
    old = paths.DATA_DIR
    paths.DATA_DIR = root
    try:
        assert paths.index_dir("book-a") == base          # 旧平铺布局只认自己的 meta
        assert paths.index_dir("book-b") == base / "book-b"
    finally:
        paths.DATA_DIR = old


def test_read_page_rejects_non_integer():
    out = json.loads(S.read_page(87.9))
    assert "整数" in out["error"], out


def test_table_chapter_from_table_id():
    """章节筛选靠 t{章}_ 前缀，不再依赖本书的页段硬编码。"""
    got = S._list_tables("", "第22章")
    assert got["count"] == 9, got["count"]


def test_close_checks_length():
    assert formulas._close([1.0, 2.0], [1.0, 2.0]) is True
    assert formulas._close([1.0, 2.0], [1.0, 2.0, 3.0]) is False


def test_scope_key_normalized():
    assert S._scope_key("pump, mechanical") == S._scope_key("Mechanical,PUMP")


def test_clip_keeps_formula_atomic():
    text = "a" * 10 + "$$x=1$$" + "b" * 20
    cut, truncated = S._clip(text, 15)
    assert truncated and "$$" not in cut


def test_http_refuses_open_listener_without_token():
    env = {k: v for k, v in os.environ.items() if k != "PUMP_KB_TOKEN"}
    cmd = [sys.executable, os.path.join(REPO, "server", "pump", "server.py"),
           "--http", "--host", "0.0.0.0", "--port", "8898"]
    r = subprocess.run(cmd, cwd=REPO, env=env, capture_output=True, timeout=180)
    assert r.returncode == 2, (r.returncode, r.stderr[-500:])
    assert "拒绝启动" in r.stderr.decode("utf-8", "replace")


def test_http_refuses_weak_token_on_open_listener():
    env = {k: v for k, v in os.environ.items() if k != "PUMP_KB_TOKEN"}
    env["PUMP_KB_TOKEN"] = "dev"
    cmd = [sys.executable, os.path.join(REPO, "server", "pump", "server.py"),
           "--http", "--host", "0.0.0.0", "--port", "8898"]
    r = subprocess.run(cmd, cwd=REPO, env=env, capture_output=True, timeout=180)
    assert r.returncode == 2, (r.returncode, r.stderr[-500:])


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
