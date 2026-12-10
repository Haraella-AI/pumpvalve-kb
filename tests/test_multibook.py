# -*- coding: utf-8 -*-
"""跨书检索测试：用两本假书验证 RRF 合流与按书分索引。

不依赖真实语料与模型（light 模式），只验证结构：
  1. 每本书读自己的 data/index/<slug>/bm25.pkl
  2. 两本书的结果进同一个 RRF，按名次融合
  3. 结果带 book 字段，能区分出处
  4. catalog 按 domains / applies_to 选书
  5. read_page / get_figure 必须带 book；跨书不再替你猜

    python tests/test_multibook.py
"""
import json
import os
import pickle
import sys
from pathlib import Path

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

TMP = Path(REPO) / "data" / "work" / "_test"
TMP.mkdir(parents=True, exist_ok=True)


class _Tmp:
    """不清理的临时目录：受限环境下 TemporaryDirectory 的删除会抛 WinError 5。"""

    def __enter__(self):
        import uuid
        d = TMP / uuid.uuid4().hex[:8]
        d.mkdir(parents=True)
        return str(d)

    def __exit__(self, *exc):
        return False

import jieba  # noqa: E402
from rank_bm25 import BM25Okapi  # noqa: E402

from server.common import catalog, paths  # noqa: E402
from server.common.search import Searcher  # noqa: E402
from server.pump import server as S  # noqa: E402


def _tok(text):
    return [t for t in jieba.cut(text) if t.strip()]


def _make_book(root, slug, domains, applies_to, docs, figs=()):
    """docs: [(text, book_page), ...]  figs: [(fig_id, book_page, caption), ...]"""
    bdir = root / "books" / slug
    for sub in ("chunks", "sections", "pages", "figures"):
        (bdir / sub).mkdir(parents=True, exist_ok=True)
    (bdir / "book.yaml").write_text(
        f"slug: {slug}\ntitle: 测试书 {slug}\ndomains: {domains}\napplies_to: {applies_to}\n",
        encoding="utf-8")

    rows, secs = [], []
    for i, (text, page) in enumerate(docs):
        cid = f"{slug}:s1:{i:04d}"
        rows.append({
            "chunk_id": cid, "book_id": slug, "chapter": "第1章", "section": "1.1 测试",
            "book_page": page, "parent_id": f"{slug}:s1", "content_type": "mixed", "text": text,
        })
    secs.append({"section_id": f"{slug}:s1", "chapter": "第1章", "section": "1.1 测试",
                 "book_page": docs[0][1], "text": "\n".join(d[0] for d in docs),
                 "chunk_ids": [f"{slug}:s1:{i:04d}" for i in range(len(docs))]})

    with open(bdir / "chunks" / "chunks.jsonl", "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    with open(bdir / "sections" / "sections.jsonl", "w", encoding="utf-8") as f:
        for s in secs:
            f.write(json.dumps(s, ensure_ascii=False) + "\n")
    with open(bdir / "pages" / "pages.jsonl", "w", encoding="utf-8") as f:
        for text, page in docs:
            f.write(json.dumps({"book_page": page, "pdf_page": page + 12, "text": text},
                               ensure_ascii=False) + "\n")
    with open(bdir / "figures" / "figures.jsonl", "w", encoding="utf-8") as f:
        for fig_id, page, caption in figs:
            f.write(json.dumps({"fig_id": fig_id, "book_page": page, "pdf_page": page + 12,
                                "caption": caption, "path": f"figures/{fig_id}.png",
                                "width": 10, "height": 10, "bbox": [0, 0, 1, 1]},
                               ensure_ascii=False) + "\n")

    idx = root / "data" / "index" / slug
    idx.mkdir(parents=True, exist_ok=True)
    tokens = [_tok(r["text"]) for r in rows]
    with open(idx / "bm25.pkl", "wb") as f:
        pickle.dump({"bm25": BM25Okapi(tokens), "tokens": tokens}, f)


def test_cross_book():
    with _Tmp() as td:
        root = Path(td)
        _make_book(root, "book-a", "[pump]", "[pump]", [
            ("叶轮出口宽度按比转速确定，叶轮出口宽度越大流量越大", 100),
            ("汽蚀余量与叶轮进口直径有关", 101),
        ])
        _make_book(root, "book-b", "[mechanical]", "[pump]", [
            ("法兰密封垫片选型与介质压力温度有关", 200),
            ("螺栓预紧力按垫片密封比压计算", 201),
        ])

        old_books, old_data = paths.BOOKS_DIR, paths.DATA_DIR
        paths.BOOKS_DIR, paths.DATA_DIR = root / "books", root / "data"
        try:
            s = Searcher(["book-a", "book-b"], light=True)
            assert s.stats()["chunks"] == 4
            assert s.stats()["books"] == ["book-a", "book-b"]

            hits = s.search("叶轮", 4)
            assert hits[0]["book"] == "book-a", hits[0]["book"]
            assert "叶轮" in hits[0]["chunk"]["text"]

            hits2 = s.search("垫片 法兰", 4)
            assert hits2[0]["book"] == "book-b"

            # 两本书的 chunk 都带上了正确的 book
            assert {h["book"] for h in s.search("密封", 4)} <= {"book-a", "book-b"}

            # catalog 按标签筛选
            assert [b.slug for b in catalog.select(applies_to="pump")] == ["book-a", "book-b"]
            assert [b.slug for b in catalog.select(domains="mechanical")] == ["book-b"]
            assert catalog.select(domains="chemical") == []
        finally:
            paths.BOOKS_DIR, paths.DATA_DIR = old_books, old_data


def _text_of(res):
    """get_figure 返回 [TextContent | Image]，read_page 返回 str——两种都取 JSON。"""
    if isinstance(res, str):
        return json.loads(res)
    for block in res:
        if getattr(block, "type", "") == "text":
            return json.loads(block.text)
    raise AssertionError("没有文本块")


def test_server_multibook():
    """加书之后：开场白自动更新；read_page / get_figure 必须显式带书。"""
    with _Tmp() as td:
        root = Path(td)
        _make_book(root, "book-a", "[pump]", "[pump]",
                   [("单级泵扬程与叶轮直径有关", 100), ("密封腔压力平衡", 200)],
                   figs=[("图1-1", 100, "叶轮示意图")])
        _make_book(root, "book-b", "[pump]", "[pump]",
                   [("法兰垫片选型与介质压力温度有关", 300), ("螺栓预紧力按密封比压计算", 400)],
                   figs=[("图9-9_1", 300, "重复图号"), ("图9-9_2", 301, "重复图号二"),
                         ("图2-1", 400, "垫片结构")])
        _make_book(root, "book-c", "[pump]", "[pump]",
                   [("化工泵材料腐蚀裕量", 300), ("轴封冲洗方案", 600)],
                   figs=[("图9-9", 300, "重复图号")])

        old = (paths.BOOKS_DIR, paths.DATA_DIR)
        paths.BOOKS_DIR, paths.DATA_DIR = root / "books", root / "data"
        S._state.clear()
        try:
            # 1. 开场白按实际书目生成——加书不用改文案，也不用改客户端
            ins = S._instructions()
            assert "收录 3 本书" in ins, ins[:160]
            for slug in ("book-a", "book-b", "book-c"):
                assert f"测试书 {slug}" in ins, slug
            assert [b["slug"] for b in S._library_summary()] == ["book-a", "book-b", "book-c"]

            # 2. 页码只在书内唯一：给了书就只查这本，不再跨书兜底
            d = _text_of(S.read_page("book-b", 400))
            assert d["book"] == "book-b" and "预紧力" in d["text"], d
            assert d["book_title"] == "测试书 book-b"

            own = _text_of(S.read_page("book-a", 200))
            assert own["book"] == "book-a" and "密封腔" in own["text"]

            # 3. 这本书没有这一页：直接报未找到，不去别的书找
            miss = _text_of(S.read_page("book-a", 400))
            assert miss["error"] == "未找到该页" and miss["book"] == "book-a", miss

            # 4. 不带书：明确拒绝，并列出可用书目
            nob = _text_of(S.read_page("", 400))
            assert nob["reason"] == "unknown_book", nob
            assert {b["slug"] for b in nob["books"]} == {"book-a", "book-b", "book-c"}, nob

            # 5. 书名也认，返回规范 slug
            alias = _text_of(S.read_page("测试书 book-b", 300))
            assert alias["book"] == "book-b", alias

            # 6. 插图：同一图号在书内重复时仍要候选；跨书不再猜
            fig = _text_of(S.get_figure("book-b", "图2-1"))
            assert fig["book"] == "book-b" and fig["caption"] == "垫片结构", fig

            amb = _text_of(S.get_figure("book-b", "图9-9"))
            assert {c["fig_id"] for c in amb["candidates"]} == {"图9-9_1", "图9-9_2"}, amb
            assert all(c["book"] == "book-b" for c in amb["candidates"]), amb

            exact = _text_of(S.get_figure("book-b", "图9-9_2"))
            assert exact["fig_id"] == "图9-9_2" and exact["caption"] == "重复图号二", exact

            # 7. 书里没有这个图号时，不去别的书里找
            none = _text_of(S.get_figure("book-a", "图9-9"))
            assert none["error"] == "未找到该图" and none["book"] == "book-a", none
        finally:
            paths.BOOKS_DIR, paths.DATA_DIR = old
            S._state.clear()


def test_broken_book_is_skipped_not_fatal():
    """一本书缺索引只跳过它自己：其余书的 search_book 必须照常出结果。"""
    with _Tmp() as td:
        root = Path(td)
        _make_book(root, "book-a", "[pump]", "[pump]", [("叶轮出口宽度按比转速确定", 100)])
        _make_book(root, "book-b", "[pump]", "[pump]", [("法兰垫片密封比压", 200)])
        (root / "data" / "index" / "book-b" / "bm25.pkl").unlink()   # 登记了但没建完

        old = (paths.BOOKS_DIR, paths.DATA_DIR)
        paths.BOOKS_DIR, paths.DATA_DIR = root / "books", root / "data"
        S._state.clear()
        try:
            s = Searcher(["book-a", "book-b"], light=True)
            assert [u["slug"] for u in s.units] == ["book-a"], s.units
            assert "book-b" in s.unavailable, s.unavailable
            assert s.search("叶轮", 3), "好书不该被坏书拖死"

            d = json.loads(S.search_book("叶轮", 2))
            assert d["books"] == ["book-a"], d["books"]
            assert "book-b" in d.get("unavailable", {}), d
        finally:
            paths.BOOKS_DIR, paths.DATA_DIR = old
            S._state.clear()


def test_read_page_only_needs_pages():
    """read_page 只依赖 pages：页面在、插图索引缺，仍要能读；页面缺要回 JSON。"""
    with _Tmp() as td:
        root = Path(td)
        _make_book(root, "book-a", "[pump]", "[pump]", [("单级泵扬程与叶轮直径有关", 10)])
        _make_book(root, "book-b", "[pump]", "[pump]", [("垫片密封比压", 20)])
        (root / "books" / "book-a" / "figures" / "figures.jsonl").unlink()
        (root / "books" / "book-b" / "pages" / "pages.jsonl").unlink()

        old = (paths.BOOKS_DIR, paths.DATA_DIR)
        paths.BOOKS_DIR, paths.DATA_DIR = root / "books", root / "data"
        S._state.clear()
        try:
            ok = json.loads(S.read_page("book-a", 10))
            assert ok["book"] == "book-a" and "扬程" in ok["text"], ok
            # 没有脚本化资产也要显式给空数组
            assert ok["scripted"] == {"formulas": [], "tables": []}, ok["scripted"]

            bad = json.loads(S.read_page("book-b", 20))
            assert bad.get("reason") == "unreadable_book", bad
            assert "book-b" in bad["error"], bad
        finally:
            paths.BOOKS_DIR, paths.DATA_DIR = old
            S._state.clear()


def test_read_section_reports_unreadable_book():
    """read_section 唯一的语料依赖是 sections/chunks：读不出来只该回人话。

    以前这两个加载函数没包 `_book_or_error`，文件缺失会把 FileNotFoundError
    直接抛到 MCP 层，客户端只看到一句 "Error executing tool read_section"。
    """
    with _Tmp() as td:
        root = Path(td)
        _make_book(root, "book-x", "[pump]", "[pump]", [("密封腔压力由轴向力决定", 10)])
        (root / "books" / "book-x" / "sections" / "sections.jsonl").unlink()

        old = (paths.BOOKS_DIR, paths.DATA_DIR)
        paths.BOOKS_DIR, paths.DATA_DIR = root / "books", root / "data"
        S._state.clear()
        try:
            out = json.loads(S.read_section("book-x:s1"))
            assert out.get("reason") == "unreadable_book", out
            assert "book-x" in out["error"], out
        finally:
            paths.BOOKS_DIR, paths.DATA_DIR = old
            S._state.clear()


def test_read_section_joins_chunks():
    """整节由 chunk 拼全、按页标注；chunk_ids 与 chunks.jsonl 不同步要显式报出。"""
    with _Tmp() as td:
        root = Path(td)
        _make_book(root, "book-y", "[pump]", "[pump]",
                   [("第一节正文", 10), ("第二节正文", 11)])
        # 故意指向一个不存在的块：缺段必须报 missing_chunks，而不是静默变短
        sec_file = root / "books" / "book-y" / "sections" / "sections.jsonl"
        rec = json.loads(sec_file.read_text(encoding="utf-8"))
        rec["chunk_ids"].append("book-y:s1:9999")
        sec_file.write_text(json.dumps(rec, ensure_ascii=False) + "\n", encoding="utf-8")

        old = (paths.BOOKS_DIR, paths.DATA_DIR)
        paths.BOOKS_DIR, paths.DATA_DIR = root / "books", root / "data"
        S._state.clear()
        try:
            out = json.loads(S.read_section("book-y:s1"))
            assert "[第10页]" in out["text"] and "[第11页]" in out["text"], out["text"]
            assert "第一节正文" in out["text"] and "第二节正文" in out["text"], out["text"]
            assert out["pages"] == [10, 11], out["pages"]
            assert out["missing_chunks"] == ["book-y:s1:9999"], out
        finally:
            paths.BOOKS_DIR, paths.DATA_DIR = old
            S._state.clear()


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
