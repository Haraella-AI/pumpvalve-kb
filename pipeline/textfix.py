# -*- coding: utf-8 -*-
"""语料文本清洗规则（MinerU 输出 → pages / chunks 共用）。

两条规则：

1. ``extract()``：MinerU 会把“整段文字 + 多个行内公式”误标成
   ``equation_inline``，其内容本身已带 ``$...$``。若再包一层，就会在块边界
   多出游离 ``$``，表现为 ``$$`` 不成对（13.3、21.2.3 等 6 处）。
   规则：内容里已有 ``$`` 时原样返回，不再包裹。

2. ``fix_velocity_nu()``：OCR 把速度符号 v 认成了希腊字母 ν（``\\nu``）。
   第 1–3 章（书页 1–53）中，p1–4 的 ν 是运动黏度定义，p10 的
   ``Re = vD/\\nu`` 分母也是黏度，必须保留；p7–11、p46 的 ``\\nu`` 是速度，
   统一改回 ``v``。第 4 章以后存在“同页既有速度又有黏度”的混合情况
   （如 p54 的 Ne 公式），需逐处复核，不在这里批量替换。
"""
from __future__ import annotations

import re

# 第 1–3 章：p1–4 是黏度定义；p7–11、p46 是速度符号。
# 第 4 章以后：p54 是混合页（单独处理），其余速度页列在下面；黏度/蒸汽/Re 页不在集合里。
NU_VELOCITY_PAGES = frozenset({
    7, 8, 9, 10, 11, 46,
    82, 228, 252, 277, 284, 285, 301, 302, 456, 500, 501, 528, 529, 586,
})

# p54 的 Ne 公式里，分子 ν 是运动黏度、分母 ν 是速度：
#   Ne = μωL/(ρL²v²) = ν/(vL) = 1/Re
# 只保留分子，其余 ν 都是速度。
_P54_NE = re.compile(r"\\frac\s*\{\s*\\nu\s*\}\s*\{\s*\\nu\s*L\s*\}")
# p10 的雷诺数分母是运动黏度，不能改成 v。
_RE_DENOM = re.compile(r"(\\frac\s*\{\s*v\s+D\s*\}\s*\{\s*)\\nu(\s*\})")


def fix_velocity_nu(text: str, book_page: int) -> str:
    """把指定页上误识为 ``\\nu`` 的速度符号改回 ``v``；其余页原样返回。"""
    if not text or r"\nu" not in text:
        return text
    if book_page == 54:
        text = _P54_NE.sub("\x00", text)
        text = text.replace(r"\nu", "v")
        return text.replace("\x00", r"\frac { \nu } { v L }")
    if book_page == 10:
        # 先保护 Re 分母，替换完成后再还原
        text = _RE_DENOM.sub(lambda m: m.group(1) + "\x00" + m.group(2), text)
        text = text.replace(r"\nu", "v")
        return text.replace("\x00", r"\nu")
    if book_page not in NU_VELOCITY_PAGES:
        return text
    return text.replace(r"\nu", "v")


def fix_other_symbols(text: str) -> str:
    """``\\upsilon``/字面 υ（OCR 把 v 认成 υ）与 ``η_ν``（容积效率下标）统一改 v。"""
    if not text:
        return text
    text = text.replace(r"\upsilon", "v").replace("\u03c5", "v")
    return re.sub(r"\\eta\s*_\s*\{\s*\\nu\s*\}", r"\\eta _ { v }", text)


def fix_symbols(text: str, book_page: int) -> str:
    """页/切块共用的符号修正入口。"""
    text = fix_other_symbols(fix_velocity_nu(text, book_page))
    if book_page == 833:
        # 温度变化时的效率换算：原书分子是 ν'（参考黏度），分母是 ν。
        # OCR 丢掉了分子上的撇号，比值会退化成 1。
        text = text.replace(r"\frac{\nu}{\nu}", r"\frac{\nu'}{\nu}")
    return text


def extract(node, *, skip_media: bool = False) -> str:
    """把 MinerU 的 content 节点转成纯文本；数学定界符只包一层。

    ``skip_media``：切块阶段跳过 image_body/chart_body（图片由 block_units
    单独处理）；页文本阶段保留原有行为。
    """
    if isinstance(node, str):
        return node
    if isinstance(node, list):
        return "".join(extract(x, skip_media=skip_media) for x in node)
    if not isinstance(node, dict):
        return ""
    t, c = node.get("type"), node.get("content")
    if t == "text":
        return c if isinstance(c, str) else extract(c, skip_media=skip_media)
    if skip_media and t in ("image_body", "chart_body"):
        return ""
    if t == "equation_inline":
        if not isinstance(c, str):
            return ""
        # 已带定界符（MinerU 误标为 equation_inline 的整段文字）不再二次包裹
        return c if "$" in c else "$%s$" % c
    if t == "equation":
        if not isinstance(c, str):
            return extract(c, skip_media=skip_media)
        if c.startswith("$$") and c.endswith("$$"):
            return c
        return "$$%s$$" % c
    if t == "table_body":
        return c if isinstance(c, str) else extract(c, skip_media=skip_media)
    return extract(c, skip_media=skip_media) if c is not None else ""
