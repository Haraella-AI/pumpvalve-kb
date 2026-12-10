# -*- coding: utf-8 -*-
"""构建索引：bge-m3 向量 + BM25。

    python -m pipeline.index.build_index                # 全装：向量 + BM25
    python -m pipeline.index.build_index --bm25-only    # 只建词法索引（秒级）

BM25 与向量都写在 ``data/index/<slug>/``，与书绑定：多书时各建各的，检索层再按名次融合。
模型位置由 ``PUMP_KB_MODEL`` 或已有 ``index_meta.json`` 决定，不写死路径。
"""
import json
import os
import pickle
import sys
import time

import numpy as np

from pipeline.common import book_from_argv, ensure
from server.common import paths


def main():
    B = book_from_argv()
    chunks_file = paths.chunks_path(B.slug)
    with open(chunks_file, encoding="utf-8") as f:
        rows = [json.loads(line) for line in f]
    out = ensure(paths.index_write_dir(B.slug))
    print("book:", B.slug, "| chunks:", len(rows), "| out:", out)

    bm25_only = "--bm25-only" in sys.argv

    # 只重建 BM25 时，沿用已有 meta 里的模型信息，否则会把混合检索的模型路径冲掉
    meta_file = os.path.join(out, "index_meta.json")
    old = {}
    if os.path.exists(meta_file):
        with open(meta_file, encoding="utf-8") as f:
            old = json.load(f)

    dim = int(old.get("dim") or 0)
    model_name = old.get("model") or ""
    if not bm25_only:
        from sentence_transformers import SentenceTransformer  # noqa: PLC0415

        model_ref = paths.model_path(B.slug) or "BAAI/bge-m3"
        print("model:", model_ref)
        t0 = time.time()
        model = SentenceTransformer(model_ref, device="cpu")
        model.max_seq_length = 512

        texts = [(r.get("embed_text") or r["text"])[:2000] for r in rows]
        emb = model.encode(texts, batch_size=8, normalize_embeddings=True,
                           show_progress_bar=True, convert_to_numpy=True)
        print("encode %.1fs -> %s" % (time.time() - t0, emb.shape))
        np.save(os.path.join(out, "embeddings.npy"), emb.astype(np.float32))
        dim = int(emb.shape[1])
        # 记模型 ID 而不是本机路径：同一份索引换机器/进容器仍然可用。
        # 显式设了 PUMP_KB_MODEL 时按原样记，那是使用者的明确选择。
        model_name = os.environ.get("PUMP_KB_MODEL") or "BAAI/bge-m3"

    # BM25：jieba 分词并与检索端统一小写，否则查 "NPSH"/"MPa" 时词表对不上
    import jieba  # noqa: PLC0415

    tokenized = []
    for r in rows:
        tokenized.append([t.lower() for t in jieba.cut(r.get("embed_text") or r["text"])
                          if t.strip()])
    from rank_bm25 import BM25Okapi  # noqa: PLC0415

    bm25 = BM25Okapi(tokenized)
    with open(os.path.join(out, "bm25.pkl"), "wb") as f:
        pickle.dump({"bm25": bm25, "tokens": tokenized}, f)

    with open(os.path.join(out, "chunk_ids.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump([r["chunk_id"] for r in rows], f, ensure_ascii=False)

    with open(os.path.join(out, "index_meta.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump({"book": B.slug, "chunks": len(rows), "dim": dim,
                   "model": model_name, "tokenizer": "jieba-lower"}, f,
                  ensure_ascii=False, indent=1)
    print("done:", out)


if __name__ == "__main__":
    main()
