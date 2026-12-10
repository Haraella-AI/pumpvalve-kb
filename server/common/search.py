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
import threading

import numpy as np

from server.common import paths

# 向量模型进程内只加载一份：每个 Searcher 各建一个实例，在全装档就是每份 2 GB。
# 加载失败也缓存原因，避免每次换 scope 都重试一遍（OOM 场景下重试本身就很贵）。
_MODEL = None
_MODEL_NOTE = ""
_MODEL_READY = False
_MODEL_LOCK = threading.Lock()


def _reset_model_cache() -> None:
    """测试用：清掉进程级模型缓存。"""
    global _MODEL, _MODEL_NOTE, _MODEL_READY
    with _MODEL_LOCK:
        _MODEL, _MODEL_NOTE, _MODEL_READY = None, "", False


def _shared_model():
    """(model, note)。第一次调用时尝试加载，之后所有 Searcher 共用。"""
    global _MODEL, _MODEL_NOTE, _MODEL_READY
    with _MODEL_LOCK:
        if _MODEL_READY:
            return _MODEL, _MODEL_NOTE
        try:
            from sentence_transformers import SentenceTransformer  # noqa: PLC0415
        except ImportError as e:
            _MODEL_NOTE = f"未安装 sentence-transformers（{e}）"
        else:
            try:
                model = paths.model_path()
                _MODEL = SentenceTransformer(model, device="cpu") if model \
                    else SentenceTransformer("BAAI/bge-m3", device="cpu")
                _MODEL.max_seq_length = 512
            except Exception as e:  # noqa: BLE001  下不动/内存不足/权重损坏都在这里
                _MODEL = None
                _MODEL_NOTE = f"向量模型加载失败（{type(e).__name__}: {e}）"
        _MODEL_READY = True
        if _MODEL is None:
            print(f"[pump-kb] 检索降级为 BM25：{_MODEL_NOTE}", file=sys.stderr)
        return _MODEL, _MODEL_NOTE


def _bm25_docs(d: dict) -> int:
    """bm25 里的文档篇数。早期 pickle 可能只存了 tokens，两种都认。"""
    bm = d.get("bm25")
    n = len(getattr(bm, "doc_freqs", None) or [])
    return n or len(d.get("tokens") or [])


class Searcher:
    """一组书的检索器。进程内只建一次，server 按 scope 缓存。"""

    def __init__(self, books: list[str] = None, light: bool = False):
        self.slugs = list(books or [paths.DEFAULT_BOOK])
        self.units: list[dict] = []
        self.unavailable: dict = {}
        # 一本书的索引坏了只跳过它自己：检索是全库入口，不能让一本没建完的书
        # 把其余书的 search_book 一起拖死。
        for slug in self.slugs:
            try:
                self.units.append(self._load_unit(slug))
            except Exception as e:  # noqa: BLE001
                self.unavailable[slug] = f"{type(e).__name__}: {e}"
        if not self.units:
            detail = "；".join(f"{k}: {v}" for k, v in self.unavailable.items())
            raise FileNotFoundError(
                f"没有一本书的索引可用（{detail or '书目为空'}）。"
                "先跑 python -m pipeline.run --stages index")

        self.model = None
        self.model_note = ""
        if not light and any(u["emb"] is not None for u in self.units):
            self.model, self.model_note = _shared_model()
            if self.model is not None:
                self._drop_dim_mismatch()

    def _drop_dim_mismatch(self) -> None:
        """向量维度与模型不一致的书退回 BM25。

        否则 ``emb @ q_emb`` 要么直接抛形状错误，要么在两套向量空间里算余弦——
        后者不报错，只是答案变成噪声。这里宁可降级，并把原因留在 model_note。
        """
        dim_of = (getattr(self.model, "get_embedding_dimension", None)
                  or getattr(self.model, "get_sentence_embedding_dimension", None))
        want = dim_of() if dim_of else None
        notes = []
        for u in self.units:
            if u["emb"] is None:
                continue
            got = int(u["emb"].shape[1])
            if want and got != want:
                u["emb"] = None
                notes.append(f"{u['slug']}: 向量维度 {got} ≠ 模型 {want}，本书退回 BM25；"
                             "重跑 pipeline.run --stages index")
        if notes:
            self.model_note = "；".join(filter(None, [self.model_note, *notes]))

    # ---------------------------------------------------------------- 装载
    def _load_unit(self, slug: str) -> dict:
        chunks_file = paths.chunks_path(slug)
        if not chunks_file.exists():
            raise FileNotFoundError(
                f"书目 {slug!r} 缺 chunks：{chunks_file}\n"
                "先跑 pipeline/struct 生成分块，再跑 pipeline/index 建索引。"
            )

        idx = paths.index_dir(slug)
        meta: dict = {}
        meta_file = idx / "index_meta.json"
        if meta_file.exists():
            try:
                meta = json.loads(meta_file.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                meta = {}
            owner = meta.get("book")
            if owner and owner != slug:
                raise ValueError(f"{idx} 的 index_meta.json 属于 {owner!r}，不是 {slug!r}；"
                                 "索引目录被串用了，重建本书索引")
        bm25_file = idx / "bm25.pkl"
        if not bm25_file.exists():
            raise FileNotFoundError(
                f"书目 {slug!r} 缺索引：{bm25_file}\n"
                "跑 pipeline/index 重 build；或把 data/index/<slug>/ 放好。"
            )

        with open(chunks_file, encoding="utf-8") as f:
            rows = [json.loads(line) for line in f]

        # 索引与语料必须同步。行号是唯一的关联键：错位不会抛异常，只会把别的
        # 段落当成答案返回，所以三条对账（meta / bm25 / chunk_ids）都要做。
        meta_rows = meta.get("chunks")
        if meta_rows is not None and int(meta_rows) != len(rows):
            raise ValueError(
                f"{slug}: index_meta 记 {meta_rows} 块 ≠ chunks {len(rows)} 行，"
                "索引与语料不同步，重跑 pipeline.run --stages index")

        parents = {}
        sp = paths.sections_path(slug)
        if sp.exists():
            with open(sp, encoding="utf-8") as f:
                for line in f:
                    p = json.loads(line)
                    parents[p["section_id"]] = p

        with open(bm25_file, "rb") as f:
            d = pickle.load(f)

        n_bm = _bm25_docs(d)
        if n_bm != len(rows):
            raise ValueError(
                f"{slug}: bm25 索引 {n_bm} 篇 ≠ chunks {len(rows)} 行，"
                "索引与语料不同步，重跑 pipeline.run --stages index")

        cid_file = idx / "chunk_ids.json"
        if cid_file.exists():
            try:
                ids = json.loads(cid_file.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                ids = None
            if ids is not None and ids != [r["chunk_id"] for r in rows]:
                raise ValueError(
                    f"{slug}: chunk_ids.json 与 chunks 的块顺序不同步，"
                    "重跑 pipeline.run --stages index")

        emb = None
        emb_file = idx / "embeddings.npy"
        if emb_file.exists():
            emb = np.load(emb_file)
            if emb.shape[0] != len(rows):
                raise ValueError(
                    f"{slug}: embeddings 行数 {emb.shape[0]} ≠ chunks {len(rows)}，索引与语料不同步"
                )
            dim = meta.get("dim")
            if dim and int(dim) != int(emb.shape[1]):
                raise ValueError(
                    f"{slug}: embeddings 维度 {emb.shape[1]} ≠ index_meta 记的 {dim}")

        return {"slug": slug, "rows": rows, "parents": parents,
                "bm25": d["bm25"], "tokens": d.get("tokens"), "emb": emb,
                "model": meta.get("model") or ""}

    # ---------------------------------------------------------------- 检索
    @property
    def mode(self) -> str:
        dense = self.model is not None and any(u["emb"] is not None for u in self.units)
        return "hybrid" if dense else "bm25"

    def search(self, query: str, topk: int = 5, cand: int = 50) -> list[dict]:
        import jieba  # noqa: PLC0415  分词器首次调用较慢，延迟导入

        # 与建索引端保持一致的小写切词：NPSH / MPa / DN 这类缩写在书里大小写混用
        toks = [t.lower() for t in jieba.cut(query) if t.strip()]
        q_set = set(toks)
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
        out = {
            "books": self.slugs,
            "available": [u["slug"] for u in self.units],
            "mode": self.mode,
            "chunks": sum(len(u["rows"]) for u in self.units),
            "sections": sum(len(u["parents"]) for u in self.units),
        }
        if self.unavailable:
            out["unavailable"] = dict(self.unavailable)
        return out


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
