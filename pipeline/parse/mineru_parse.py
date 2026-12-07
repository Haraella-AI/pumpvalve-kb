# -*- coding: utf-8 -*-
"""全量 859 页分批解析，支持断点续跑与合并。"""
import json
import os
import sys
import time
import traceback

from pipeline.common import book_from_argv, ensure, mineru_dir, pdf

B = book_from_argv()
PDF = str(pdf(B.slug))
OUT = str(ensure(mineru_dir(B.slug)))
PROGRESS = os.path.join(OUT, "progress.log")

TOTAL = int(B.pages or 859)
BATCH = 150


def log(msg):
    line = "[%s] %s" % (time.strftime("%H:%M:%S"), msg)
    print(line, flush=True)
    with open(PROGRESS, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def main():
    import mineru

    batches = []
    for start in range(1, TOTAL + 1, BATCH):
        end = min(start + BATCH - 1, TOTAL)
        batches.append((start, end))

    log("总计 %d 页，分 %d 批：%s" % (TOTAL, len(batches), batches))

    for start, end in batches:
        tag = "%04d_%04d" % (start, end)
        md_path = os.path.join(OUT, "md_%s.md" % tag)
        js_path = os.path.join(OUT, "json_%s.json" % tag)
        if os.path.exists(js_path) and os.path.getsize(js_path) > 1000:
            log("跳过已完成批次 %s" % tag)
            continue

        log("开始批次 %s" % tag)
        t0 = time.time()
        try:
            res = mineru.parse(PDF, tier="basic",
                               page_range="%d-%d" % (start, end),
                               ocr_mode="ocr", image_analysis=True)
            raw = res.to_json()
            data = json.loads(raw) if isinstance(raw, str) else raw
            md = getattr(res, "markdown", None)
            if callable(md):
                md = md()

            with open(js_path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
            if isinstance(md, str):
                with open(md_path, "w", encoding="utf-8") as f:
                    f.write(md)

            npages = len(data.get("pages", []))
            nblk = sum(len(p.get("blocks", [])) for p in data.get("pages", []))
            log("完成批次 %s：%d 页 %d 块，用时 %.0fs"
                % (tag, npages, nblk, time.time() - t0))
        except Exception as e:
            log("批次 %s 失败：%s" % (tag, e))
            log(traceback.format_exc()[-800:])

    # 合并
    log("开始合并")
    all_pages = []
    md_parts = []
    meta = None
    for start, end in batches:
        tag = "%04d_%04d" % (start, end)
        js_path = os.path.join(OUT, "json_%s.json" % tag)
        md_path = os.path.join(OUT, "md_%s.md" % tag)
        if not os.path.exists(js_path):
            continue
        with open(js_path, encoding="utf-8") as f:
            d = json.load(f)
        if meta is None:
            meta = d.get("metadata")
        all_pages.extend(d.get("pages", []))
        if os.path.exists(md_path):
            with open(md_path, encoding="utf-8") as f:
                md_parts.append("<!-- ===== pages %d-%d ===== -->\n" % (start, end) + f.read())

    all_pages.sort(key=lambda p: p.get("page_idx", 0))
    full = {"metadata": meta, "pages": all_pages}
    with open(os.path.join(OUT, "full.json"), "w", encoding="utf-8") as f:
        json.dump(full, f, ensure_ascii=False)
    with open(os.path.join(OUT, "full.md"), "w", encoding="utf-8") as f:
        f.write("\n\n".join(md_parts))

    log("合并完成：%d 页，md %.1f MB"
        % (len(all_pages), os.path.getsize(os.path.join(OUT, "full.md")) / 1e6))
    log("ALL DONE")


if __name__ == "__main__":
    main()
