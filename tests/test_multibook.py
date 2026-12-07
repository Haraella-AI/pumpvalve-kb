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


def _tok(text):
    return [t for t in jieba.cut(text) if t.strip()]


def _make_book(root, slug, domains, applies_to, docs):
    """docs: [(text, book_page), ...]"""
    bdir = root / "books" / slug
    for sub in ("chunks", "sections"):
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


if __name__ == "__main__":
    test_cross_book()
    print("通过")
