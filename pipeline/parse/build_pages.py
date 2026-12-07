# -*- coding: utf-8 -*-
"""生成按书页码组织的整页文本，供 read_page 工具使用"""
import json
import os
import re

from pipeline.common import book_from_argv, ensure, full_json
from server.common import paths

B = book_from_argv()
SRC = str(full_json(B.slug))
DST = str(ensure(paths.pages_path(B.slug).parent) / "pages.jsonl")
PAGE_OFFSET = B.page_offset

BASE64 = re.compile(r"data:image/[\w.+-]+;base64,[A-Za-z0-9+/=\s]+")


def extract(node):
    if isinstance(node, str):
        return node
    if isinstance(node, list):
        return "".join(extract(x) for x in node)
    if not isinstance(node, dict):
        return ""
    t, c = node.get("type"), node.get("content")
    if t == "text":
        return c if isinstance(c, str) else extract(c)
    if t == "equation_inline":
        return "$%s$" % c if isinstance(c, str) else ""
    if t == "equation":
        return "$$%s$$" % c if isinstance(c, str) else extract(c)
    if t == "table_body":
        return c if isinstance(c, str) else extract(c)
    return extract(c) if c is not None else ""


def main():
    data = json.load(open(SRC, encoding="utf-8"))
    pages = sorted(data["pages"], key=lambda p: p.get("page_idx", 0))

    with open(DST, "w", encoding="utf-8") as f:
        for pg in pages:
            pdf_page = pg["page_idx"] + 1
            book_page = pdf_page - PAGE_OFFSET
            if book_page <= 0:
                chapter = "前置页"
            else:
                chapter = ""
            parts = []
            for b in pg.get("blocks", []):
                bt = b.get("type")
                if bt in ("header", "page_number", "footer"):
                    continue
                s = BASE64.sub("[图]", extract(b.get("content", ""))).strip()
                if s:
                    parts.append(s)
            f.write(json.dumps({
                "book_page": book_page,
                "pdf_page": pdf_page,
                "text": "\n\n".join(parts),
            }, ensure_ascii=False) + "\n")
    print("pages written:", len(pages))


if __name__ == "__main__":
    main()
