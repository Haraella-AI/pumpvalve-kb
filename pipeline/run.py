# -*- coding: utf-8 -*-
"""建库总入口：按顺序跑 stage。

    python -m pipeline.run --list
    python -m pipeline.run                      # 默认 pages → struct → chapters → index
    python -m pipeline.run --stages tables,curate
    python -m pipeline.run --stages index --bm25-only
    python -m pipeline.run --stages parse       # 全量 OCR，几小时，GPU

其余参数原样转给各 stage（如 --book、--bm25-only、--all）。
"""
from __future__ import annotations

import runpy
import sys

STAGES = {
    "parse":    ("pipeline.parse.mineru_parse",     "全书 OCR 解析（MinerU，GPU，可断点续跑）"),
    "pages":    ("pipeline.parse.build_pages",      "full.json → pages.jsonl"),
    "struct":   ("pipeline.struct.rechunk",         "full.json + figures → chunks + sections"),
    "chapters": ("pipeline.struct.gen_chapters",    "chunks → sections/chapters.txt"),
    "figures":  ("pipeline.figures.crop",           "PDF → 插图 PNG（需 --all 或 --pages）"),
    "tables":   ("pipeline.tables.extract_tables",  "pages → tables_raw.json"),
    "curate":   ("pipeline.tables.build_tables",    "parts + 勘误 → compute/<slug>/"),
    "index":    ("pipeline.index.build_index",      "chunks → embeddings + bm25"),
}

FAST = ["pages", "struct", "chapters", "index"]


def main():
    args = sys.argv[1:]
    stages, rest, i = None, [], 0
    while i < len(args):
        if args[i] == "--stages" and i + 1 < len(args):
            stages = [s.strip() for s in args[i + 1].split(",") if s.strip()]
            i += 2
        elif args[i] in ("--list", "-l"):
            for k, (_, desc) in STAGES.items():
                print(f"  {k:9s} {desc}")
            return
        else:
            rest.append(args[i])
            i += 1

    chosen = stages or FAST
    unknown = [s for s in chosen if s not in STAGES]
    if unknown:
        raise SystemExit(f"未知 stage: {unknown}，可用：{', '.join(STAGES)}")

    for s in chosen:
        mod, desc = STAGES[s]
        print(f"\n=== {s}: {desc} ===", flush=True)
        sys.argv = [mod] + rest
        runpy.run_module(mod, run_name="__main__")


if __name__ == "__main__":
    main()
