# -*- coding: utf-8 -*-
"""跨书检索测试：用两本假书验证 RRF 合流与按书分索引。

不依赖真实语料与模型（light 模式），只验证结构：
  1. 每本书读自己的 data/index/<slug>/bm25.pkl
  2. 两本书的结果进同一个 RRF，按名次融合
  3. 结果带 book 字段，能区分出处
  4. catalog 按 domains / applies_to 选书

    python tests/test_multibook.py
"""
import json
import os
import pickle
import sys
import tempfile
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
                 "book_page": docs[0][1], "text": "\n".join(d[0] for d in docs)})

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
    """加书之后：开场白自动更新，read_page / get_figure 不静默取错书。"""
    with _Tmp() as td:
        root = Path(td)
        _make_book(root, "book-a", "[pump]", "[pump]",
                   [("单级泵扬程与叶轮直径有关", 100), ("密封腔压力平衡", 200)],
                   figs=[("图1-1", 100, "叶轮示意图")])
        _make_book(root, "book-b", "[pump]", "[pump]",
                   [("法兰垫片选型与介质压力温度有关", 300), ("螺栓预紧力按密封比压计算", 400)],
                   figs=[("图9-9", 300, "重复图号"), ("图2-1", 400, "垫片结构")])
        _make_book(root, "book-c", "[pump]", "[pump]",
                   [("化工泵材料腐蚀裕量", 300), ("轴封冲洗方案", 600)],
                   figs=[("图9-9", 300, "重复图号")])

        old = (paths.BOOKS_DIR, paths.DATA_DIR, paths.DEFAULT_BOOK)
        paths.BOOKS_DIR, paths.DATA_DIR = root / "books", root / "data"
        paths.DEFAULT_BOOK = "book-a"
        S._state.clear()
        try:
            # 1. 开场白按实际书目生成——加书不用改文案，也不用改客户端
            ins = S._instructions()
            assert "收录 3 本书" in ins, ins[:160]
            for slug in ("book-a", "book-b", "book-c"):
                assert f"测试书 {slug}" in ins, slug
            assert [b["slug"] for b in S._library_summary()] == ["book-a", "book-b", "book-c"]

            # 2. 默认书没有、另一本唯一有时，自动定位
            d = _text_of(S.read_page(400))
            assert d["book"] == "book-b" and "预紧力" in d["text"], d
            assert d["book_title"] == "测试书 book-b"

            # 3. 唯一命中就直接给（页码只在书内唯一，不做默认书优先）
            own = _text_of(S.read_page(200))
            assert own["book"] == "book-a" and "密封腔" in own["text"]

            # 4. 两本都有 → 不替你选，给出候选
            amb = _text_of(S.read_page(300))
            assert "请用 book 指定" in amb["error"], amb
            assert {c["book"] for c in amb["candidates"]} == {"book-b", "book-c"}, amb

            # 5. 指定了书就不再跨书兜底
            miss = _text_of(S.read_page(400, book="book-a"))
            assert miss["error"] == "未找到该页" and miss["book"] == "book-a", miss

            # 6. 谁都没有 → 报出查过哪些书，别只说"没找到"
            none = _text_of(S.read_page(999))
            assert none["error"] == "未找到该页"
            assert none["books_checked"] == ["book-a", "book-b", "book-c"], none

            # 7. 插图同样：唯一命中自动定位，重复图号要人指定
            fig = _text_of(S.get_figure("图2-1"))
            assert fig["book"] == "book-b" and fig["caption"] == "垫片结构", fig
            fig_amb = _text_of(S.get_figure("图9-9"))
            assert {c["book"] for c in fig_amb["candidates"]} == {"book-b", "book-c"}, fig_amb
            fig_own = _text_of(S.get_figure("图1-1"))
            assert fig_own["book"] == "book-a", fig_own
        finally:
            paths.BOOKS_DIR, paths.DATA_DIR, paths.DEFAULT_BOOK = old
            S._state.clear()


def test_broken_book_is_skipped_not_fatal():
    """一本书缺索引只跳过它自己：其余书的 search_book 必须照常出结果。"""
    with _Tmp() as td:
        root = Path(td)
        _make_book(root, "book-a", "[pump]", "[pump]", [("叶轮出口宽度按比转速确定", 100)])
        _make_book(root, "book-b", "[pump]", "[pump]", [("法兰垫片密封比压", 200)])
        (root / "data" / "index" / "book-b" / "bm25.pkl").unlink()   # 登记了但没建完

        old = (paths.BOOKS_DIR, paths.DATA_DIR, paths.DEFAULT_BOOK)
        paths.BOOKS_DIR, paths.DATA_DIR, paths.DEFAULT_BOOK = (
            root / "books", root / "data", "book-a")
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
            paths.BOOKS_DIR, paths.DATA_DIR, paths.DEFAULT_BOOK = old
            S._state.clear()


def test_read_page_only_needs_pages():
    """read_page 只依赖 pages：页面在、插图索引缺，仍要能读；页面缺要回 JSON。"""
    with _Tmp() as td:
        root = Path(td)
        _make_book(root, "book-a", "[pump]", "[pump]", [("单级泵扬程与叶轮直径有关", 10)])
        _make_book(root, "book-b", "[pump]", "[pump]", [("垫片密封比压", 20)])
        (root / "books" / "book-a" / "figures" / "figures.jsonl").unlink()
        (root / "books" / "book-b" / "pages" / "pages.jsonl").unlink()

        old = (paths.BOOKS_DIR, paths.DATA_DIR, paths.DEFAULT_BOOK)
        paths.BOOKS_DIR, paths.DATA_DIR, paths.DEFAULT_BOOK = (
            root / "books", root / "data", "book-a")
        S._state.clear()
        try:
            ok = json.loads(S.read_page(10))
            assert ok["book"] == "book-a" and "扬程" in ok["text"], ok

            bad = json.loads(S.read_page(20, "book-b"))
            assert bad.get("reason") == "unreadable_book", bad
            assert "book-b" in bad["error"], bad
        finally:
            paths.BOOKS_DIR, paths.DATA_DIR, paths.DEFAULT_BOOK = old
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
