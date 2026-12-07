# -*- coding: utf-8 -*-
"""混合检索：BM25 + 向量，RRF 融合，可跨多本书。

两档形态，由数据是否齐全自动决定：

- **全装**（默认）：向量 + BM25，RRF 融合，召回最好，但要加载 bge-m3（约 2 GB 内存、冷启动数十秒）。
- **轻装**（``light=True`` 或向量文件缺失）：只用 BM25，依赖约 80 MB，召回率实测 93%，
  把 ``top_k`` 从 5 提到 8 即为 100%。对“查公式/查表”为主的用法完全够。

**跨书**：每本书各有自己的 chunks 与索引（``data/index/<slug>/``）。不同书的 BM25 分数量纲
不可比，所以不在分数层面合并，而是把每本书的排名列表一起丢进 RRF——RRF 只看名次，
天然支持异构来源。向量分虽可比，也走同一套，省得两套规则。

命令行走轻装，用来验证索引没有损坏：
    python -m server.common.search "离心泵汽蚀余量怎么计算" [topk]
"""
from __future__ import annotations

import json
import pickle
import sys

import numpy as np

from server.common import paths


class Searcher:
    """一组书的检索器。进程内只建一次，server 按 scope 缓存。"""

    def __init__(self, books: list[str] = None, light: bool = False):
        self.slugs = list(books or [paths.DEFAULT_BOOK])
        self.units = [self._load_unit(slug) for slug in self.slugs]
        self.model = None
        self.model_note = ""
        if not light and any(u["emb"] is not None for u in self.units):
            self._load_model()

    # ---------------------------------------------------------------- 装载
    def _load_unit(self, slug: str) -> dict:
        chunks_file = paths.chunks_path(slug)
        if not chunks_file.exists():
            raise FileNotFoundError(
                f"书目 {slug!r} 缺 chunks：{chunks_file}\n"
                "先跑 pipeline/struct 生成分块，再跑 pipeline/index 建索引。"
            )

        idx = paths.index_dir(slug)
        bm25_file = idx / "bm25.pkl"
        if not bm25_file.exists():
            raise FileNotFoundError(
                f"书目 {slug!r} 缺索引：{bm25_file}\n"
                "跑 pipeline/index 重 build；或把 data/index/<slug>/ 放好。"
            )

        rows = [json.loads(line) for line in open(chunks_file, encoding="utf-8")]

        parents = {}
        sp = paths.sections_path(slug)
        if sp.exists():
            for line in open(sp, encoding="utf-8"):
                p = json.loads(line)
                parents[p["section_id"]] = p

        with open(bm25_file, "rb") as f:
            d = pickle.load(f)

        emb = None
        emb_file = idx / "embeddings.npy"
        if emb_file.exists():
            emb = np.load(emb_file)
            if emb.shape[0] != len(rows):
                raise ValueError(
                    f"{slug}: embeddings 行数 {emb.shape[0]} ≠ chunks {len(rows)}，索引与语料不同步"
                )

        return {"slug": slug, "rows": rows, "parents": parents,
                "bm25": d["bm25"], "tokens": d.get("tokens"), "emb": emb}

    def _load_model(self):
        """装载向量模型；装不上就退回 BM25，不让整台服务起不来。

        轻装（没装 sentence-transformers）、没下模型、内存不够——三种都可能发生，
        而且都发生在 _searcher() 第一次调用的线程里：抛出去就是工具报错，
        用户只看到 “Error executing tool search_book”。降级要显式留痕。
        """
        try:
            from sentence_transformers import SentenceTransformer  # noqa: PLC0415
        except ImportError as e:
            self._degrade(f"未安装 sentence-transformers（{e}）")
            return

        try:
            model = paths.model_path()
            self.model = SentenceTransformer(model, device="cpu") if model \
                else SentenceTransformer("BAAI/bge-m3", device="cpu")
            self.model.max_seq_length = 512
        except Exception as e:  # noqa: BLE001  下不动/内存不足/权重损坏都在这里
            self.model = None
            self._degrade(f"向量模型加载失败（{type(e).__name__}: {e}）")

    def _degrade(self, why: str) -> None:
        self.model = None
        self.model_note = why
        print(f"[pump-kb] 检索降级为 BM25：{why}", file=sys.stderr)

    # ---------------------------------------------------------------- 检索
    @property
    def mode(self) -> str:
        return "hybrid" if self.model is not None else "bm25"

    def search(self, query: str, topk: int = 5, cand: int = 50) -> list[dict]:
        import jieba  # noqa: PLC0415  分词器首次调用较慢，延迟导入

        toks = [t for t in jieba.cut(query) if t.strip()]
        q_set = {t.lower() for t in toks}
        rank_lists = []
        bm_all = {}

        q_emb = None
        if self.model is not None:
            q_emb = self.model.encode([query], normalize_embeddings=True,
                                      convert_to_numpy=True)[0]

        for u in self.units:
            slug = u["slug"]
            bm = u["bm25"].get_scores(toks)
            bm_all[slug] = bm
            # 零命中的书不参与融合：否则它的文档会以“0 分的名次”占掉 RRF 名额，
            # 把真正命中的书挤下去。判据是“词真的出现在这本书里”，不是“分数 > 0”：
            # 小语料里 IDF 可能正好为 0（词出现在一半文档中），此时正命中也会得 0 分。
            if _has_terms(u["bm25"], q_set, bm):
                bm_idx = np.argsort(-bm)[:cand].tolist()
                rank_lists.append([(slug, i) for i in bm_idx])

            if q_emb is not None and u["emb"] is not None:
                dense = u["emb"] @ q_emb
                d_idx = np.argsort(-dense)[:cand].tolist()
                rank_lists.append([(slug, i) for i in d_idx])
                bm_all[(slug, "dense")] = dense

        if not rank_lists:
            return []
        fused = _rrf(rank_lists)[:topk]
        return [self._hit(key, score, bm_all) for key, score in fused]

    def _hit(self, key, score: float, bm_all: dict) -> dict:
        slug, idx = key
        u = next(x for x in self.units if x["slug"] == slug)
        r = u["rows"][idx]
        pid = r.get("parent_id")
        parent = u["parents"].get(pid) if pid else None
        dense = bm_all.get((slug, "dense"))
        return {
            "book": slug,
            "chunk_id": r["chunk_id"],
            "chunk": r,
            "score": round(float(score), 4),
            "dense": round(float(dense[idx]), 4) if dense is not None else None,
            "bm25": round(float(bm_all[slug][idx]), 2),
            "parent_text": parent["text"] if parent else "",
        }

    def stats(self) -> dict:
        return {
            "books": self.slugs,
            "mode": self.mode,
            "chunks": sum(len(u["rows"]) for u in self.units),
            "sections": sum(len(u["parents"]) for u in self.units),
        }


def _has_terms(bm25, q_set: set, scores) -> bool:
    """这本书里是否真的出现了查询词（任一文档命中即可）。"""
    doc_freqs = getattr(bm25, "doc_freqs", None)
    if doc_freqs:
        return any(t in df for df in doc_freqs for t in q_set)
    # 极老的 pickle 没有 doc_freqs：退回分数判断，宁可多带一本书也不漏
    return bool(np.any(scores != 0))


def _rrf(rank_lists, k: int = 60):
    score = {}
    for ranks in rank_lists:
        for pos, key in enumerate(ranks):
            score[key] = score.get(key, 0.0) + 1.0 / (k + pos + 1)
    return sorted(score.items(), key=lambda x: -x[1])


def main():
    import sys

    q = sys.argv[1] if len(sys.argv) > 1 else "离心泵汽蚀余量怎么计算"
    k = int(sys.argv[2]) if len(sys.argv) > 2 else 8
    s = Searcher(light=True)
    print(f"[{s.stats()}]")
    for i, h in enumerate(s.search(q, k), 1):
        c = h["chunk"]
        print("%d. [%s | %s | %s | p%s]  rrf=%.4f bm25=%.1f"
              % (i, h["book"], c["chapter"], c["section"], c["book_page"], h["score"], h["bm25"]))
        print("   " + c["text"][:110].replace("\n", " ") + "\n")


if __name__ == "__main__":
    main()
