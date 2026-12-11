# -*- coding: utf-8 -*-
"""提示词回归：体积上限 + 点名的工具 / 公式 / 表必须真实存在。

这两件事都会静默坏掉：提示词超出 DSH 的上限，整个连接起不来（不是截断，
8 个工具一起消失）；提示词里写错一个 formula_id，模型会照着调，然后失败。
所以它们必须在提交时就被测出来，而不是等用户报「工具怎么没了」。

不需要向量模型，秒级完成：

    python tests/test_prompt.py
"""
import asyncio
import inspect
import json
import os
import re
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

import compute as KB  # noqa: E402
from server.common import catalog, paths  # noqa: E402
from server.pump import server as S  # noqa: E402

# DSH mcp-client 的默认上限是 32768 字节（maxInstructionBytes），超了会让整个
# 连接启动失败。这里卡一半：留出加规则的余量，也提醒别把提示词当文档写。
LIMIT = 16 * 1024

# 提示词里以「字段名」出现、既不是工具也不是公式 / 表 id 的标识符。
FIELDS = {"formula_id", "table_id", "book_page", "book_title", "table_title",
          "fig_id", "lookups", "scope", "params", "next_offset", "total_chars",
          "by_book", "local_id", "section_id", "note"}

_TOOLS = None


def tool_names() -> set:
    global _TOOLS
    if _TOOLS is None:
        _TOOLS = {t.name for t in asyncio.run(S.server.list_tools())}
    return _TOOLS


def test_size():
    n = len(S.INSTRUCTIONS.encode("utf-8"))
    print("instructions: %d 字符, %d 字节, 上限 %d" % (len(S.INSTRUCTIONS), n, LIMIT))
    assert n < LIMIT, (
        "服务端提示词 %d 字节，超出 %d：删重复，别往 _RULES 里加规则" % (n, LIMIT))


def test_gate_comes_first():
    """「适用性」必须在「一、检索」之前——它是唯一决定要不要动手的段落。"""
    text = S.INSTRUCTIONS
    assert "适用性" in text, "缺少适用性段落"
    assert text.index("适用性") < text.index("一、检索"), "适用性被排到了规则中间"


def test_named_ids_exist():
    """提示词点名的每个 x_y 形式标识符，必须是真工具、真公式或真表。"""
    text = S.INSTRUCTIONS
    known = (tool_names()
             | {f["id"] for f in KB.list_formulas()}
             | {f["local_id"] for f in KB.list_formulas()}
             | {t["table_id"] for t in KB.list_tables()}
             | {t["local_id"] for t in KB.list_tables()})
    for name in re.findall(r"\b([a-z][a-z0-9]*(?:_[a-z0-9]+)+)\b", text):
        if name in FIELDS:
            continue
        assert name in known, "提示词点名了不存在的工具 / 公式 / 表：%s" % name


def test_criteria_go_through_calculate():
    """seal_pv_check / shaft_safety_check 是公式 id，不是工具，只能经 calculate 调。"""
    text = S.INSTRUCTIONS
    for name in ("seal_pv_check", "shaft_safety_check"):
        assert name not in tool_names(), "%s 不该是工具名" % name
    assert 'formula_id="<book>:seal_pv_check"' in text, "判据公式必须写明经 calculate 调"


def test_no_short_codes():
    """出处已改为随文括注：提示词与返回值都不再保留短码。"""
    text = S.INSTRUCTIONS
    assert "## 出处" not in text, "仍在要求文末出处清单"
    assert not re.search(r"\[\s*(?:p\d|表|图)", text), "仍残留短码写法"
    assert '"short"' not in inspect.getsource(S), "工具返回不应再带 short 字段"


def test_figure_refs_exist():
    """图6-26 这类引用必须能在插图索引里找到。"""
    for label in sorted(set(re.findall(r"图\s*\d+\s*-\s*\d+", S.INSTRUCTIONS))):
        assert S._norm_fig_id(label) in _figure_ids(), "图号不存在：%s" % label


def test_table_refs_exist():
    """表8-2 这类引用：要么可查（tX_Y_*），要么书里真有这张表。"""
    for ch, no in sorted(set(re.findall(r"表\s*(\d+)\s*-\s*(\d+)", S.INSTRUCTIONS))):
        if any(t.startswith("t%s_%s_" % (ch, no)) for t in {x["local_id"] for x in KB.list_tables()}):
            continue
        assert _book_has(ch, no), "表%s-%s 既不可查，书里也没有" % (ch, no)


def _figure_ids() -> set:
    ids = set()
    for b in catalog.select(applies_to="pump"):
        try:
            f = open(paths.figures_index_path(b.slug), encoding="utf-8")
        except OSError:
            continue
        with f:
            for line in f:
                try:
                    ids.add(S._norm_fig_id(json.loads(line)["fig_id"]))
                except (ValueError, KeyError):
                    continue
    return ids


def _book_has(ch: str, no: str) -> bool:
    """在书目页文里找一条表注：容忍「表 8-11」这种空格和全角破折号。"""
    pat = re.compile(r"表\s*" + re.escape(ch) + r"\s*[-—–]\s*" + re.escape(no))
    for b in catalog.select(applies_to="pump"):
        try:
            f = open(paths.pages_path(b.slug), encoding="utf-8")
        except OSError:
            continue
        with f:
            for line in f:
                if pat.search(line):
                    return True
    return False


if __name__ == "__main__":
    failed = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print("  ok   %s" % name)
            except Exception as e:  # noqa: BLE001
                failed += 1
                print("  FAIL %s: %s" % (name, e))
    print("\n%s" % ("通过" if not failed else "%d 项失败" % failed))
    sys.exit(1 if failed else 0)
