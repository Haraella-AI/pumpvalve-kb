# -*- coding: utf-8 -*-
"""输出章节清单：chunks.jsonl → sections/chapters.txt（给人看的目录树）。"""
import json
from collections import OrderedDict

from pipeline.common import book_from_argv, ensure
from server.common import paths

B = book_from_argv()
CHUNKS = paths.chunks_path(B.slug)
OUT = ensure(paths.sections_path(B.slug).parent) / "chapters.txt"

rows = []
with open(CHUNKS, encoding="utf-8") as f:
    for line in f:
        rows.append(json.loads(line))

ch = OrderedDict()
for r in rows:
    ch.setdefault(r["chapter"], [0, set()])
    ch[r["chapter"]][0] += 1
    ch[r["chapter"]][1].add(r["section"])

lines = ["# 章节结构（%d 块 / %d 节）" % (len(rows), sum(len(v[1]) for v in ch.values())), ""]
for k, (n, secs) in ch.items():
    lines.append("- %-42s %4d 块  %3d 节" % (k or "前置页", n, len(secs)))

with open(OUT, "w", encoding="utf-8", newline="\n") as f:
    f.write("\n".join(lines))
print("\n".join(lines))
