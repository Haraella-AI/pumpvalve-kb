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

import compute as KB  # noqa: E402
from server.common import paths  # noqa: E402
from server.common.search import Searcher  # noqa: E402
from server.pump import server as S  # noqa: E402

TMP = Path(REPO) / "data" / "work" / "_test"
TMP.mkdir(parents=True, exist_ok=True)


def test_figure_never_matches_by_substring():
    """图3-2 不存在时必须报未找到，不能返回图3-20。"""
    d = S._figures("modern-pump-design")
    fig, candidates = S._fig_lookup(d, "图3-2")
    assert fig is None and not candidates, (fig, candidates)
    fig, _ = S._fig_lookup(d, "图3-20")
    assert fig and fig["fig_id"] == "图3-20"
    # 长破折号与空格仍要能命中
    fig, _ = S._fig_lookup(d, "图 6 — 26")
    assert fig and fig["fig_id"] == "图6-26"


def test_figure_tool_returns_error_not_wrong_image():
    res = S.get_figure("modern-pump-design", "图3-2")
    payload = json.loads(res[0].text)
    assert payload.get("error") == "未找到该图", payload
    assert not [b for b in res if getattr(b, "type", "") == "image"]


def test_table_negative_key_rejected():
    try:
        KB.lookup("modern-pump-design:t8_9_k", -5, "电动机")
    except ValueError:
        pass
    else:
        raise AssertionError("负轴功率不应落进第一档")


def test_table_column_prefix_ambiguous():
    try:
        KB.lookup("modern-pump-design:t8_1_inlet", 100, "单级")
    except KeyError as e:
        assert "不唯一" in str(e)
    else:
        raise AssertionError("'单级' 同时命中流速/流量，必须报歧义")
    assert KB.lookup("modern-pump-design:t8_1_inlet", 100, "单级流量")["value"] == 100


def test_deta_interpolation_boundary():
    """表8-8 的 120/210 锚点补上后，边界不再跨空档插值。"""
    assert KB.lookup("modern-pump-design:t8_8_deta", 115)["value"] == 0.3
    assert KB.lookup("modern-pump-design:t8_8_deta", 210.1)["value"] == 0.003
    assert KB.ENGINES["modern-pump-design"].efficiency(100, 115, "sub_lower")["delta_pct"] == 0.3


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
    out = json.loads(S.read_page("modern-pump-design", 87.9))
    assert "整数" in out["error"], out


def test_read_page_accepts_front_matter():
    """前置页在语料里是 0 或负数：检索结果给什么页码，read_page 就该能读什么。

    search_book 会命中前置页（book_page=-11…0），把它们一律当非法输入会让模型
    拿到一个死胡同；是否存在于语料由 pages.jsonl 决定，不由符号决定。
    """
    out = json.loads(S.read_page("modern-pump-design", -11))
    assert out["book_page"] == -11 and out["text"], out
    out0 = json.loads(S.read_page("modern-pump-design", 0))
    assert out0["book_page"] == 0 and out0["text"], out0


def test_section_text_reports_missing_chunks():
    """sections.jsonl 的 chunk_ids 指向不存在的块时，_section_text 必须记下来。

    静默跳过的后果是"这一节看起来只有这么长"，比报错更难查。
    """
    rec = {"section_id": "modern-pump-design:__missing__",
           "chunk_ids": ["modern-pump-design:nope:0000"]}
    s = S._section_text("modern-pump-design", rec)
    assert s["missing"] == ["modern-pump-design:nope:0000"], s
    assert s["text"] == "" and s["pages"] == [], s


def test_table_chapter_from_table_id():
    """章分组靠 local_id 的 t{章}_ 前缀，不再依赖本书的页段硬编码。"""
    got = S._list_tables("")
    by_ch = {(c["book"], c["chapter"]): c["count"] for c in got["chapters"]}
    assert by_ch[("modern-pump-design", "第22章")] == 9, by_ch


def test_corpus_formula_delimiters_balanced():
    chunks = [json.loads(line) for line in
              open(paths.chunks_path("modern-pump-design"), encoding="utf-8")]
    bad = [c["chunk_id"] for c in chunks if c["text"].count("$$") % 2]
    assert not bad, bad[:5]
    for cid in ("pump-guan-2011:13.3:0003", "pump-guan-2011:21.2.3:0006"):
        c = next(x for x in chunks if x["chunk_id"] == cid)
        assert c["text"].count("$$") % 2 == 0, cid


def test_velocity_nu_fixed_in_ch1_to_3():
    pages = {p["book_page"]: p["text"] for p in
             (json.loads(line) for line in
              open(paths.pages_path("modern-pump-design"), encoding="utf-8"))}
    for page in (7, 8, 9, 11, 46):
        assert r"\nu" not in pages[page], page
    # p10 只剩雷诺数分母的黏度
    p10 = pages[10]
    assert p10.count(r"\nu") == 1, p10.count(r"\nu")
    assert r"\frac { v D } { \nu }" in p10
    # 黏度定义页原样保留
    assert r"\nu" in pages[1] and r"\nu" in pages[2] and r"\nu" in pages[4]


def test_velocity_nu_fixed_after_chapter_3():
    chunks = [json.loads(line) for line in
              open(paths.chunks_path("modern-pump-design"), encoding="utf-8")]
    by_page = {}
    for c in chunks:
        by_page.setdefault(c["book_page"], []).append(c["text"])
    for page in (82, 228, 252, 277, 284, 285, 301, 302, 456, 500, 501, 528, 529, 586):
        assert all(r"\nu" not in t for t in by_page.get(page, [])), page
    # p54 的 Ne 公式：分子是运动黏度、分母是速度
    p54 = "\n".join(by_page[54])
    assert r"\frac { \nu } { v L }" in p54
    assert p54.count(r"\nu") == 1
    # 黏度/蒸汽/Re 页保留
    for page in (92, 107, 116, 197, 218, 250, 604, 612):
        assert any(r"\nu" in t for t in by_page.get(page, [])), page


def test_upsilon_and_eta_subscript_fixed():
    pages = {p["book_page"]: p["text"] for p in
             (json.loads(line) for line in
              open(paths.pages_path("modern-pump-design"), encoding="utf-8"))}
    for page, text in pages.items():
        assert r"\upsilon" not in text, page
        assert "\u03c5" not in text, page
        assert r"\eta _ { \nu }" not in text, page
    assert r"\eta _ { v }" in pages[515]
    # 温度变化时的效率换算：原书分子带撇号，OCR 丢失后已补回
    assert r"\frac{\nu'}{\nu}" in pages[833]


def test_close_checks_length():
    assert KB.kernel.checks._close([1.0, 2.0], [1.0, 2.0]) is True
    assert KB.kernel.checks._close([1.0, 2.0], [1.0, 2.0, 3.0]) is False


def test_scope_key_normalized():
    assert S._scope_key("pump, mechanical") == S._scope_key("Mechanical,PUMP")


def test_clip_keeps_formula_atomic():
    text = "a" * 10 + "$$x=1$$" + "b" * 20
    cut, truncated = S._clip(text, 15)
    assert truncated and "$$" not in cut


def test_clip_never_reopens_a_table():
    """裁到表格里之后又被"未闭合图片"把切点推回去，曾留下半张 <table>。"""
    text = "x" * 10 + "<table><tr><td>" + "y" * 20 + "![](" + "z" * 20
    cut, truncated = S._clip(text, 45)
    assert truncated
    assert "<table" not in cut, cut
    assert "![](" not in cut, cut
    assert cut == "x" * 10, cut


def test_http_refuses_open_listener_without_token():
    env = {k: v for k, v in os.environ.items() if k != "PUMP_KB_TOKEN"}
    # 子进程的 stderr 在中文 Windows 上默认是 cp936，下面按 UTF-8 断言中文
    env["PYTHONIOENCODING"] = "utf-8"
    cmd = [sys.executable, os.path.join(REPO, "server", "pump", "server.py"),
           "--http", "--host", "0.0.0.0", "--port", "8898"]
    r = subprocess.run(cmd, cwd=REPO, env=env, capture_output=True, timeout=180)
    assert r.returncode == 2, (r.returncode, r.stderr[-500:])
    assert "拒绝启动" in r.stderr.decode("utf-8", "replace")


def test_http_refuses_weak_token_on_open_listener():
    env = {k: v for k, v in os.environ.items() if k != "PUMP_KB_TOKEN"}
    env["PUMP_KB_TOKEN"] = "dev"
    env["PYTHONIOENCODING"] = "utf-8"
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
