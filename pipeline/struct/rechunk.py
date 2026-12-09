# -*- coding: utf-8 -*-
"""结构感知 + 原子单元 + 父子块 的切块器

规则：
  1. 块不跨节；
  2. 句子 / $$公式$$ / <table> / 图片 是不可分割的原子单元；
  3. 按单元装箱到 500~700 字，只在单元边界收口；
  4. 重叠取最后一个完整单元（<=200 字），不再按字符硬切；
  5. 每个子块生成 embed_text（章节标题 + 正文），父块为整节。
"""
import json
import os
import re

from pipeline.common import book_from_argv, ensure, full_json
from server.common import paths

B = book_from_argv()
SRC = str(full_json(B.slug))
FIGIDX = str(paths.figures_index_path(B.slug))
CHUNKS = paths.chunks_path(B.slug)
SECTIONS = paths.sections_path(B.slug)
STATS = CHUNKS.parent / "chunk_stats_v2.json"
for _p in (CHUNKS, SECTIONS, STATS):
    ensure(_p.parent)

BOOK_ID = B.book_id
BOOK_TITLE = B.title
PAGE_OFFSET = B.page_offset

TARGET = 620          # 目标块长
MAX_UNIT = 1600       # 单个原子单元超过此长度则独占一块
OVERLAP_MAX = 200     # 重叠单元长度上限

CJK = re.compile(r"[\u4e00-\u9fff]")
CAPTION = re.compile(r"([图表])\s*(\d+)\s*[—–－一\-]\s*(\d+)")
BASE64 = re.compile(r"data:image/[\w.+-]+;base64,[A-Za-z0-9+/=\s]+")
BODY_TYPES = ("image_body", "chart_body")
CAP_TYPES = ("image_caption", "chart_caption")

TERM_FIX = {"厘迤": "厘沲", "又称泡": "又称沲", "粘性": "黏性", "粘滞": "黏滞"}

FIGMAP = {}
if os.path.exists(FIGIDX):
    with open(FIGIDX, encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            FIGMAP[(r["pdf_page"],) + tuple(round(v, 3) for v in r["bbox"])] = r


def fix_terms(s):
    for b, g in TERM_FIX.items():
        s = s.replace(b, g)
    return s


def norm_fig(s):
    return CAPTION.sub(lambda m: "%s%s-%s" % (m.group(1), m.group(2), m.group(3)), s)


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
    if t in ("image_body", "chart_body"):
        return ""
    if t == "table_body":
        return c if isinstance(c, str) else extract(c)
    return extract(c) if c is not None else ""


# ---------- 句子切分（保护公式/表格/图片不被切断） ----------
PROTECT = re.compile(r"\$\$.+?\$\$|<table[\s\S]*?</table>!?|!\[[^\]]*\]\([^)]*\)")
SENT_END = re.compile(r"(?<=[。！？；])")


def split_sentences(text):
    spans = []

    def mask(m):
        spans.append(m.group(0))
        return "\x00%d\x00" % (len(spans) - 1)

    masked = PROTECT.sub(mask, text)
    parts = []
    for seg in masked.split("\n"):
        seg = seg.strip()
        if not seg:
            continue
        for s in SENT_END.split(seg):
            s = s.strip()
            if s:
                parts.append(s)

    out = []
    for p in parts:
        def unmask(m):
            return spans[int(m.group(1))]
        out.append(re.sub(r"\x00(\d+)\x00", unmask, p))
    return out


def block_units(block, pdf_page):
    """把一个 block 转成若干原子单元"""
    bt = block.get("type")
    book_page = pdf_page - PAGE_OFFSET

    if bt in ("image", "chart"):
        body_bb, cap = None, ""
        for c in block.get("content", []):
            if not isinstance(c, dict):
                continue
            if c.get("type") in BODY_TYPES:
                body_bb = c.get("bbox")
            elif c.get("type") in CAP_TYPES:
                cap = extract(c).strip()
        bb = body_bb or block.get("bbox")
        rec = FIGMAP.get((pdf_page,) + tuple(round(float(v), 3) for v in bb)) if bb else None
        ref = "![](%s)" % rec["path"] if rec else "[图]"
        txt = fix_terms(norm_fig(ref + ("\n" + cap if cap else "")))
        return [{"kind": "figure", "text": txt, "page": book_page}]

    if bt == "equation":
        s = extract(block.get("content", "")).strip()
        s = BASE64.sub("[图]", s)
        if s and not s.startswith("$$"):
            s = "$$%s$$" % s
        return [{"kind": "formula", "text": fix_terms(s), "page": book_page}] if s else []

    if bt == "table":
        s = extract(block.get("content", ""))
        s = BASE64.sub("[图]", s).strip()
        if not s:
            return []
        # 表格整体作为一个单元；若带表题则一并保留
        return [{"kind": "table", "text": fix_terms(norm_fig(s)), "page": book_page}]

    s = extract(block.get("content", ""))
    s = BASE64.sub("[图]", s).strip()
    if not s:
        return []
    s = fix_terms(norm_fig(s))
    return [{"kind": "text", "text": t, "page": book_page} for t in split_sentences(s)]


def pack(units, chapter, section, sec_key):
    """把单元装箱成块"""
    out = []
    cur, cur_len = [], 0
    cur_page = None

    def emit():
        nonlocal cur, cur_len, cur_page
        if not cur:
            return
        text = "\n".join(u["text"] for u in cur).strip()
        if len(CJK.findall(text)) >= 15 or any(u["kind"] == "table" for u in cur):
            kinds = {u["kind"] for u in cur}
            ctype = ("table" if kinds == {"table"} else
                     "formula" if kinds == {"formula"} else "mixed")
            out.append({
                "chunk_id": "%s:%s:%04d" % (BOOK_ID, sec_key, len(out)),
                "book_id": BOOK_ID,
                "book_title": BOOK_TITLE,
                "chapter": chapter,
                "section": section,
                "book_page": cur[0]["page"],
                "pdf_page": cur[0]["page"] + PAGE_OFFSET,
                "content_type": ctype,
                "has_table": "table" in kinds,
                "has_formula": "formula" in kinds or "$$" in text,
                "has_figure": "figure" in kinds or "![](" in text,
                "text": text,
            })
        # 重叠：最后一个完整单元（且不过长）
        last = cur[-1] if cur and len(cur[-1]["text"]) <= OVERLAP_MAX else None
        cur = [last] if last else []
        cur_len = len(last["text"]) if last else 0

    for u in units:
        n = len(u["text"])
        if n > MAX_UNIT:
            # 超大原子单元（如大表格）独占一块
            if cur:
                emit_cur = cur[:]
                cur.clear()
                # 直接打包当前内容
                text = "\n".join(x["text"] for x in emit_cur).strip()
                if len(CJK.findall(text)) >= 15:
                    out.append({
                        "chunk_id": "%s:%s:%04d" % (BOOK_ID, sec_key, len(out)),
                        "book_id": BOOK_ID, "book_title": BOOK_TITLE,
                        "chapter": chapter, "section": section,
                        "book_page": emit_cur[0]["page"],
                        "pdf_page": emit_cur[0]["page"] + PAGE_OFFSET,
                        "content_type": "mixed", "has_table": False,
                        "has_formula": "$$" in text, "has_figure": "![](" in text,
                        "text": text,
                    })
                cur_len = 0
            out.append({
                "chunk_id": "%s:%s:%04d" % (BOOK_ID, sec_key, len(out)),
                "book_id": BOOK_ID, "book_title": BOOK_TITLE,
                "chapter": chapter, "section": section,
                "book_page": u["page"], "pdf_page": u["page"] + PAGE_OFFSET,
                "content_type": u["kind"] if u["kind"] in ("table",) else "mixed",
                "has_table": u["kind"] == "table", "has_formula": "$$" in u["text"],
                "has_figure": "![](" in u["text"],
                "text": u["text"],
            })
            continue

        if cur and cur_len + n > TARGET:
            emit()
        cur.append(u)
        cur_len += n
    emit()
    return out


def main():
    with open(SRC, encoding="utf-8") as f:
        data = json.load(f)
    pages = sorted(data["pages"], key=lambda p: p.get("page_idx", 0))

    # 1) 按节归组
    sections = []          # [(key, chapter, section, units)]
    chapter, section, sec_key = "", "", "front"
    cur_units = []
    used_keys = {}

    def close_section():
        nonlocal cur_units
        if cur_units:
            # 节号会重号：OCR 把 "3.6.2" 与 "3.6.2.1" 前半段识别成同一个号，
            # 直接拿节号当 id 会让两节的 chunk_id/父节 id 相撞。重号时加 ~n 后缀。
            key = sec_key
            n = used_keys.get(sec_key, 0) + 1
            used_keys[sec_key] = n
            if n > 1:
                key = "%s~%d" % (sec_key, n)
            sections.append((key, chapter, section, cur_units))
        cur_units = []

    for pg in pages:
        pdf_page = pg["page_idx"] + 1
        for b in pg.get("blocks", []):
            bt = b.get("type")
            if bt in ("header", "page_number", "footer", "doc_title", "index"):
                continue
            txt_probe = extract(b.get("content", ""))[:60]
            m = re.match(r"^第\s*(\d+)\s*章\s*(.+)", txt_probe.strip())
            if m and bt == "paragraph_title":
                close_section()
                chapter = "第%s章 %s" % (m.group(1), m.group(2).strip())
                section, sec_key = "", "ch%s" % m.group(1)
                continue
            m = re.match(r"^(\d+(?:\.\d+){1,2})\s*(.*)", txt_probe.strip())
            if m and bt == "paragraph_title":
                close_section()
                section = "%s %s" % (m.group(1), m.group(2).strip())
                sec_key = m.group(1)
                continue
            cur_units.extend(block_units(b, pdf_page))
    close_section()

    # 2) 装箱
    chunks, parents = [], []
    for key, ch, sec, units in sections:
        cs = pack(units, ch, sec, key)
        if not cs:
            continue
        pid = "%s:%s" % (BOOK_ID, key)
        body = "\n\n".join(c["text"] for c in cs)
        parents.append({
            "section_id": pid, "chapter": ch, "section": sec,
            "book_page": cs[0]["book_page"],
            "chunk_ids": [c["chunk_id"] for c in cs],
            "text": body[:3000],
            "truncated": len(body) > 3000,
        })
        for c in cs:
            c["parent_id"] = pid
            c["embed_text"] = ("%s %s\n%s" % (ch, sec, c["text"])).strip()
        chunks.extend(cs)

    # 身份唯一性：chunk_id 与 section_id 都会被引用、写进出处，重号必须在这里挡住
    chunk_ids = [c["chunk_id"] for c in chunks]
    section_ids = [p["section_id"] for p in parents]
    for label, ids in (("chunk_id", chunk_ids), ("section_id", section_ids)):
        if len(set(ids)) != len(ids):
            dup = sorted({x for x in ids if ids.count(x) > 1})[:5]
            raise SystemExit("生成结果有重复 %s：%s" % (label, dup))
    if not chunks:
        raise SystemExit("没有生成任何 chunk，检查 full.json 与切分规则")

    with open(CHUNKS, "w", encoding="utf-8", newline="\n") as f:
        for c in chunks:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")
    with open(SECTIONS, "w", encoding="utf-8", newline="\n") as f:
        for p in parents:
            f.write(json.dumps(p, ensure_ascii=False) + "\n")

    stats = {
        "chunks": len(chunks),
        "sections": len(parents),
        "cjk": sum(len(CJK.findall(c["text"])) for c in chunks),
        "broken_formula": sum(1 for c in chunks if c["text"].count("$$") % 2 == 1),
        "broken_table": sum(1 for c in chunks if c["text"].count("<table") != c["text"].count("</table>")),
        "end_punct": sum(1 for c in chunks if c["text"].rstrip().endswith(tuple("。！？；：!?;:”』」）)"))),
        "len_p50": sorted(len(c["text"]) for c in chunks)[len(chunks) // 2],
        "len_max": max(len(c["text"]) for c in chunks),
        "types": {},
    }
    for c in chunks:
        stats["types"][c["content_type"]] = stats["types"].get(c["content_type"], 0) + 1
    print(json.dumps(stats, ensure_ascii=False, indent=1))
    with open(STATS, "w", encoding="utf-8", newline="\n") as f:
        json.dump(stats, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
