# -*- coding: utf-8 -*-
"""检索命中率评测：真实问题 → 期望章节。

    python -m pipeline.qa.eval_retrieval
结果写到 data/work/<slug>/retrieval_eval.json，供 eval_bm25_only 对照。
"""
import json
import sys

from pipeline.common import book_from_argv, ensure, work_dir
from server.common.search import Searcher

# (问题, 期望章节前缀)
CASES = [
    ("汽蚀余量怎么计算", "第5章"),
    ("比转速的计算公式是什么", "第4章"),
    ("离心泵叶轮出口宽度怎么确定", "第8章"),
    ("轴向力怎么平衡", "第19章"),
    ("机械密封的冲洗方案有哪几种", "第22章"),
    ("泵的性能曲线怎么试验测量", "第7章"),
    ("蜗壳压水室的水力设计", "第9章"),
    ("轴流泵叶片角度怎么调节", "第6章"),
    ("泵的相似定律是什么", "第4章"),
    ("轴的临界转速怎么计算", "第21章"),
    ("自吸泵的工作原理", "第12章"),
    ("泵用材料如何选择", "第24章"),
    ("多级泵平衡盘的设计", "第19章"),
    ("诱导轮有什么作用", "第14章"),
    ("泵振动大的原因", "第6章"),
]


def main():
    B = book_from_argv()
    k = 8
    hit5 = hit8 = 0
    rows = []
    s = Searcher([B.slug])
    print(f"[{s.stats()}]")
    for q, want in CASES:
        hits = s.search(q, k)
        chs = [h["chunk"]["chapter"] for h in hits[:k]]
        ok5 = any(c.startswith(want) for c in chs[:5])
        ok8 = any(c.startswith(want) for c in chs[:k])
        hit5 += ok5
        hit8 += ok8
        rows.append({"q": q, "want": want, "top_chapters": chs, "hit5": ok5, "hit8": ok8})
        print("%s %-22s 期望 %-5s | 前5章: %s" %
              ("OK " if ok5 else "MISS", q[:22], want, " / ".join(c[:8] for c in chs[:5])))

    n = len(CASES)
    print("\nRecall@5 = %d/%d = %.0f%%" % (hit5, n, 100 * hit5 / n))
    print("Recall@8 = %d/%d = %.0f%%" % (hit8, n, 100 * hit8 / n))

    out = ensure(work_dir(B.slug)) / "retrieval_eval.json"
    with open(out, "w", encoding="utf-8") as f:
        json.dump({"recall5": hit5 / n, "recall8": hit8 / n, "cases": rows},
                  f, ensure_ascii=False, indent=1)
    print("->", out)


if __name__ == "__main__":
    main()
