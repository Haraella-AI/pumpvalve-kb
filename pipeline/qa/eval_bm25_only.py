# -*- coding: utf-8 -*-
"""对照实验：纯 BM25（无向量、无 torch）与混合检索的 Recall@5 差距。

用途：判断"轻装版"（只装 jieba + BM25，几十 MB）能不能替代"全装版"（+3.5GB 模型）。
需要先跑 eval_retrieval 生成 retrieval_eval.json。
"""
import json
import os
import pickle

import jieba

from pipeline.common import book_from_argv, work_dir
from server.common import paths

B = book_from_argv()
with open(paths.chunks_path(B.slug), encoding="utf-8") as f:
    rows = [json.loads(line) for line in f]
with open(paths.index_dir(B.slug) / "bm25.pkl", "rb") as f:
    d = pickle.load(f)
bm25 = d["bm25"]

jieba.initialize()
with open(work_dir(B.slug) / "retrieval_eval.json", encoding="utf-8") as f:
    _ref = json.load(f)
eval_set = _ref["cases"]

hit5 = hit8 = 0
for c in eval_set:
    toks = [t.lower() for t in jieba.lcut(c["q"].strip()) if t.strip()]
    scores = bm25.get_scores(toks)
    order = sorted(range(len(rows)), key=lambda i: -scores[i])[:8]
    chs = [rows[i]["chapter"] for i in order]
    h5 = any(c["want"] in ch for ch in chs[:5])
    h8 = any(c["want"] in ch for ch in chs[:8])
    hit5 += h5
    hit8 += h8
    if not h5:
        print("  漏: %-22s 期望 %s，前5=%s" % (c["q"], c["want"], [x[:4] for x in chs[:5]]))

n = len(eval_set)
print("BM25-only  Recall@5 = %d/%d = %.0f%%   Recall@8 = %d/%d = %.0f%%"
      % (hit5, n, 100 * hit5 / n, hit8, n, 100 * hit8 / n))
print("混合检索    Recall@5 = %.0f%%   Recall@8 = %.0f%%（读自 retrieval_eval.json）"
      % (100 * _ref["recall5"], 100 * _ref["recall8"]))
print("依赖对比    轻装：jieba + bm25.pkl(%.1fMB) ≈ 60MB；全装：+bge-m3(2.2GB) + torch ≈ 3.5GB"
      % (os.path.getsize(paths.index_dir(B.slug) / "bm25.pkl") / 1e6))
