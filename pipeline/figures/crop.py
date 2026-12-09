# -*- coding: utf-8 -*-
"""按元素级 bbox 从原页裁剪插图，并用 image_caption 配对图注。

用法:
  python -m pipeline.figures.crop --pages 141,230      # 指定页试跑
  python -m pipeline.figures.crop --all                # 全书
"""
import json
import os
import re
import sys

from PIL import Image
import pypdf

from pipeline.common import book_from_argv, ensure, full_json, pdf
from server.common import paths

B = book_from_argv()
PDF = str(pdf(B.slug))
FULL = str(full_json(B.slug))
FIGDIR = str(ensure(paths.figures_path(B.slug)))
os.makedirs(FIGDIR, exist_ok=True)

PAGE_OFFSET = B.page_offset
MARGIN = 0.004
MIN_SIDE = 40
CAP_RE = re.compile(r"^图\s*(\d+)\s*[-—–－一]\s*(\d+)")
BODY_TYPES = ("image_body", "chart_body")
CAP_TYPES = ("image_caption", "chart_caption")


def plain(node):
    out = []

    def rec(n):
        if isinstance(n, str):
            out.append(n)
        elif isinstance(n, list):
            for x in n:
                rec(x)
        elif isinstance(n, dict):
            rec(n.get("content"))
    rec(node)
    return "".join(out).strip()


def main():
    with open(FULL, encoding="utf-8") as f:
        data = json.load(f)
    pages = {p["page_idx"] + 1: p for p in data["pages"]}

    if "--all" in sys.argv:
        targets = sorted(pages)
    else:
        i = sys.argv.index("--pages")
        targets = [int(x) for x in sys.argv[i + 1].split(",")]

    reader = pypdf.PdfReader(PDF)
    records = []
    seen_ids = {}

    for pdf_page in targets:
        pg = pages.get(pdf_page)
        if not pg:
            continue
        blocks = [b for b in pg.get("blocks", []) if b.get("type") in ("image", "chart")]
        if not blocks:
            continue

        page_img = None
        for n, blk in enumerate(blocks):
            body = None
            caption = ""
            for c in blk.get("content", []):
                if not isinstance(c, dict):
                    continue
                if c.get("type") in BODY_TYPES:
                    body = c
                elif c.get("type") in CAP_TYPES:
                    caption = plain(c)

            bb = (body or blk).get("bbox") or blk.get("bbox")
            if not bb:
                continue

            if page_img is None:
                try:
                    page_img = reader.pages[pdf_page - 1].images[0].image.convert("RGB")
                except Exception as e:
                    print("p%-4d 取页面图失败: %s" % (pdf_page, e))
                    break
            Wp, Hp = page_img.size

            x0 = max(0, int((bb[0] - MARGIN) * Wp))
            y0 = max(0, int((bb[1] - MARGIN) * Hp))
            x1 = min(Wp, int((bb[2] + MARGIN) * Wp))
            y1 = min(Hp, int((bb[3] + MARGIN) * Hp))
            if x1 - x0 < MIN_SIDE or y1 - y0 < MIN_SIDE:
                continue

            m = CAP_RE.match(caption) if caption else None
            if m:
                fig_id = "图%s-%s" % (m.group(1), m.group(2))
            else:
                fig_id = "p%03d-f%02d" % (pdf_page, n + 1)

            # 同一页可能出现重复图号，加后缀避免覆盖
            if fig_id in seen_ids:
                seen_ids[fig_id] += 1
                fig_id = "%s_%d" % (fig_id, seen_ids[fig_id])
            else:
                seen_ids[fig_id] = 1

            crop = page_img.crop((x0, y0, x1, y1))
            fname = "%s.png" % fig_id
            crop.save(os.path.join(FIGDIR, fname))

            records.append({
                "fig_id": fig_id,
                "pdf_page": pdf_page,
                "book_page": pdf_page - PAGE_OFFSET,
                "caption": caption,
                "bbox": [round(v, 4) for v in bb],
                "width": crop.width,
                "height": crop.height,
                "path": "figures/" + fname,
            })
        print("p%-4d 图块=%d 累计=%d" % (pdf_page, len(blocks), len(records)))

    suffix = "figures.jsonl" if "--all" in sys.argv else "figures_test.jsonl"
    out = os.path.join(FIGDIR, suffix)
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    named = sum(1 for r in records if CAP_RE.match(r["caption"]))
    print("写入 %s：%d 张，其中有图号 %d 张（%.0f%%）"
          % (suffix, len(records), named, 100 * named / max(1, len(records))))


if __name__ == "__main__":
    main()

