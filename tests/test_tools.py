# -*- coding: utf-8 -*-
"""进程内调用 MCP 工具，验证逻辑（不经过 stdio 传输）

    python tests/test_tools.py
"""
import asyncio
import base64
import json
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

# 中文 Windows 控制台默认 GBK：脚本里的 ✓/→ 会让测试在打印处 UnicodeEncodeError
# 中断，后面的断言全部跑不到。输出统一成 UTF-8。
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass

from server.pump import server as S  # noqa: E402

BOOK = "modern-pump-design"


def show(res):
    for block in res.content:
        txt = getattr(block, "text", "")
        if txt:
            return json.loads(txt)
    return None


def gid(local):
    return f"{BOOK}:{local}"


async def main():
    tools = await S.server.list_tools()
    print("tools:", [t.name for t in tools])
    assert {t.name for t in tools} == {
        "search_book", "read_page", "read_section", "get_figure", "search_formulas",
        "calculate", "search_tables", "lookup_table"}, [t.name for t in tools]
    # 页码/图号只在书内唯一：这两个工具必须把 book 钉成必填
    for name in ("read_page", "get_figure"):
        tool = next(t for t in tools if t.name == name)
        assert "book" in tool.input_schema.get("required", []), tool.input_schema
    print("instructions:", len(S.INSTRUCTIONS), "字符\n")

    d = show(await S.server.call_tool("search_book", {"query": "离心泵汽蚀余量怎么计算", "top_k": 3}))
    print("search_book ->", d["count"], "条")
    for r in d["results"]:
        print("  %d. [%s | %s | p%s] %s"
              % (r["rank"], r["chapter"][:12], r["section"][:16], r["book_page"],
                 r["text"][:50].replace("\n", " ")))
    assert d["books"] == [BOOK], d["books"]
    # 书名一律 book_title：search 结果曾经用 title，与 calculate/lookup 的
    # book_title 冲突（lookup_table 的 title 还是表名），调用方只能靠规则猜
    assert "book_title" in d["results"][0], sorted(d["results"][0])
    assert "title" not in d["results"][0], sorted(d["results"][0])
    # 每条命中带可用的节 id，供 read_section 直接取整节
    assert d["results"][0]["section_id"].startswith(BOOK + ":"), d["results"][0]
    # 检索只回片段：父节文本不再随结果返回（整页通过 read_page 取）
    assert "parent_excerpt" not in d["results"][0], sorted(d["results"][0])
    assert all(len(r["text"]) <= 900 for r in d["results"]), \
        [len(r["text"]) for r in d["results"]]
    # 每条命中都带该页的已脚本化资产（空数组表示查过、没有）
    assert all("scripted" in r for r in d["results"]), sorted(d["results"][0])

    # ---------------- 回归：学科 scope ----------------
    sc = show(await S.server.call_tool(
        "search_book", {"query": "密封", "top_k": 2, "scope": "mechanical"}))
    print("scope=mechanical ->", sc["scope"], sc["books"], sc["count"], "条")
    assert sc["books"] == [BOOK]

    bad_scope = show(await S.server.call_tool(
        "search_book", {"query": "腐蚀", "top_k": 2, "scope": "chemical"}))
    print("scope=chemical ->", bad_scope.get("error", "")[:40])
    assert "没有书匹配" in bad_scope["error"]

    # ---------------- read_page：book 必填 + 分页 + scripted ----------------
    d2 = show(await S.server.call_tool("read_page", {"book": BOOK, "book_page": 87}))
    print("\nread_page(87) ->", len(d2["text"]), "字, 截断:", d2["truncated"],
          "| scripted:", len(d2["scripted"]["formulas"]), "公式")
    print("  ", d2["text"][:80].replace("\n", " "))
    assert d2["book"] == BOOK and d2["total_chars"] >= len(d2["text"])

    # 书名也认：模型从正文里拿到书名是常事
    alias = show(await S.server.call_tool(
        "read_page", {"book": "现代泵理论与设计", "book_page": 87}))
    assert alias["book"] == BOOK, alias["book"]

    # p247 是计算最密的一页：4 条公式 + 2 张表，scripted 必须一次给全
    d247 = show(await S.server.call_tool("read_page", {"book": BOOK, "book_page": 247}))
    ids = {f["id"] for f in d247["scripted"]["formulas"]}
    tabs = {t["id"] for t in d247["scripted"]["tables"]}
    print("p247 scripted ->", sorted(ids), sorted(tabs))
    assert gid("shaft_power") in ids and gid("motor_power") in ids, ids
    assert gid("t8_9_k") in tabs and gid("t8_10_eta_t") in tabs, tabs
    for f in d247["scripted"]["formulas"]:
        assert f["params"], f        # 不带签名等于让模型猜参数名
        # note 是“怎么用”的唯一线索：书上算例的代人数值、易错点、与相邻公式的关系
        assert f["note"].strip(), f"脚本化公式缺 note，模型只能猜用途：{f['id']}"
    for t in d247["scripted"]["tables"]:
        assert t["columns"] and t["key"], t

    # 无资产页明确回空数组，模型据此停止尝试 calculate
    d129 = show(await S.server.call_tool("read_page", {"book": BOOK, "book_page": 129}))
    assert d129["scripted"] == {"formulas": [], "tables": []}, d129["scripted"]

    # 6000 字截断的页面必须能续读（p571 共 14680 字）
    p1 = show(await S.server.call_tool("read_page", {"book": BOOK, "book_page": 571}))
    assert p1["truncated"] and p1["next_offset"], p1
    p2 = show(await S.server.call_tool(
        "read_page", {"book": BOOK, "book_page": 571, "offset": p1["next_offset"]}))
    print("p571 续读 ->", len(p1["text"]), "+", len(p2["text"]), "字 / 共", p1["total_chars"])
    assert p2["offset"] == p1["next_offset"] and len(p2["text"]) > 0

    # ---------------- read_section：整节全文 + 页标记 ----------------
    sec = show(await S.server.call_tool(
        "read_section", {"section_id": gid("8.1.6"), "limit": 4000}))
    print("\nread_section(8.1.6) ->", sec["section"], "| pages", sec["pages"],
          "| 共", sec["total_chars"], "字")
    assert "[第247页]" in sec["text"], sec["text"][:80]
    assert 247 in sec["pages"], sec["pages"]
    sf = [x for x in sec["scripted"] if x["book_page"] == 247][0]
    assert {f["id"] for f in sf["formulas"]} >= {gid("shaft_power"), gid("motor_power")}, sf
    assert {t["id"] for t in sf["tables"]} >= {gid("t8_9_k")}, sf

    # 长节按 limit 续读，next_offset 接得上
    s1 = show(await S.server.call_tool(
        "read_section", {"section_id": gid("8.1.6"), "limit": 800}))
    assert s1["truncated"] and s1["next_offset"], s1
    s2 = show(await S.server.call_tool(
        "read_section", {"section_id": gid("8.1.6"),
                         "offset": s1["next_offset"], "limit": 800}))
    assert s2["offset"] == s1["next_offset"] and s2["text"], s2
    print("read_section 续读 ->", len(s1["text"]), "+", len(s2["text"]), "字")

    us = show(await S.server.call_tool("read_section", {"section_id": gid("9.9.9")}))
    print("read_section(不存在) ->", us["reason"])
    assert us["reason"] == "unknown_section", us

    # ---------------- get_figure：book 必填 ----------------
    res3 = await S.server.call_tool("get_figure", {"book": BOOK, "fig_id": "图6—26"})
    d3 = show(res3)
    imgs = [b for b in res3.content if getattr(b, "type", "") == "image"]
    print("\nget_figure(图6—26) ->", d3.get("caption"), "| p", d3.get("book_page"),
          "|", d3.get("image"))
    assert imgs, "get_figure 必须内联图片：服务器部署时 path 对本机没有意义"
    assert base64.b64decode(imgs[0].data)[:4] == b"\x89PNG", "内联的应是真 PNG"
    assert d3["image"]["inlined"] is True and d3["image"]["bytes"] > 0

    only_text = await S.server.call_tool(
        "get_figure", {"book": BOOK, "fig_id": "图6-26", "inline": False})
    assert not [b for b in only_text.content if getattr(b, "type", "") == "image"], \
        "inline=False 时不该带图片"
    print("get_figure(inline=False) -> 仅文本，", len(show(only_text)["caption"]), "字题注")

    d4 = show(await S.server.call_tool("get_figure", {"book": BOOK, "fig_id": "图99-99"}))
    print("get_figure(不存在) ->", d4)

    # ---------------- search_formulas / search_tables ----------------
    idx = show(await S.server.call_tool("search_formulas", {}))
    print("\nsearch_formulas() -> %s, %d 条公式, %d 章"
          % (idx["mode"], idx["total"], len(idx["chapters"])))
    assert idx["total"] == 94 and idx["mode"] == "章节索引"

    lst = show(await S.server.call_tool("search_formulas", {"query": "流速"}))
    print("search_formulas(流速) ->", [(f["id"], f["params"]) for f in lst["formulas"]])
    assert all(f["id"].startswith(BOOK + ":") for f in lst["formulas"]), lst["formulas"]
    assert lst["books"] == [BOOK]

    tidx = show(await S.server.call_tool("search_tables", {}))
    print("search_tables() -> %s, %d 张表, %d 章"
          % (tidx["mode"], tidx["total"], len(tidx["chapters"])))
    assert tidx["total"] == 54 and tidx["mode"] == "章节索引"

    tl = show(await S.server.call_tool("search_tables", {"query": "余量"}))
    print("search_tables(余量) ->", [t["table_id"] for t in tl["tables"]])
    assert [t["table_id"] for t in tl["tables"]] == [gid("t8_9_k")]

    # 与 search_formulas 同名的 query 必须同义：多词取"与"，不是整串子串
    both = show(await S.server.call_tool("search_tables", {"query": "效率 余量"}))
    print("search_tables(效率 余量) ->", both["count"], "张")
    assert both["count"] >= 1, both

    # ---------------- calculate：全局 id ----------------
    c = show(await S.server.call_tool(
        "calculate", {"formula_id": gid("pipeline_velocity"),
                      "params": {"q_m3s": 0.025, "d_m": 0.1}}))
    print("\ncalculate(pipeline_velocity) ->", round(c["value"], 3), c["unit"], "|", c["cite"])
    assert c["formula_id"] == gid("pipeline_velocity")
    assert c["kb_version"].startswith(S.VERSION + "+d-"), c["kb_version"]
    # 算完要给书上算例的口径，模型才能自查是否与书一致
    assert c["note"].strip(), "calculate 未回 note"

    c2 = show(await S.server.call_tool(
        "calculate", {"formula_id": gid("shaft_power"),
                      "params": {"q_m3s": 0.025, "h_m": 30, "eta": 0.78}}))
    print("calculate(shaft_power) ->", round(c2["value"], 2), c2["unit"])

    bad = show(await S.server.call_tool(
        "calculate", {"formula_id": gid("ns"), "params": {"n_rpm": 2950}}))
    print("calculate(缺参) -> 被拒:", bad["error"][:50])
    assert "参数不对" in bad["error"] and bad["params"]
    # 报错也要能自纠：签名 + 原式 + 书上算例，缺一样就得再查一遍页面
    assert bad["latex"] and bad["note"], sorted(bad)

    # ---------------- lookup_table：全局 id ----------------
    lk = show(await S.server.call_tool(
        "lookup_table", {"table_id": gid("t8_9_k"), "key": 90, "column": "电动机"}))
    print("\nlookup_table(t8_9_k, 90) ->", lk["value"], "|", lk["cite"])
    assert lk["table_id"] == gid("t8_9_k")
    assert lk["kb_version"] == c["kb_version"], "同一进程内两个工具应报同一数据版本"
    # key 的 schema 是 str|float：字符串数字也要能落到数值表
    lk_s = show(await S.server.call_tool(
        "lookup_table", {"table_id": gid("t8_9_k"), "key": "90", "column": "电动机"}))
    assert lk_s["value"] == lk["value"], lk_s

    lk2 = show(await S.server.call_tool(
        "lookup_table", {"table_id": gid("t8_3_eff_single"), "key": 45}))
    print("lookup_table(t8_3_eff_single, 45) ->", lk2["value"], "%")

    lk3 = show(await S.server.call_tool(
        "lookup_table", {"table_id": gid("t8_3_eff_single"), "key": 20000}))
    print("lookup_table(超范围) -> 被拒:", lk3["error"][:60])

    lk4 = show(await S.server.call_tool(
        "lookup_table", {"table_id": gid("t8_14_kl2_multistage"), "key": 190}))
    print("lookup_table(勘误格) ->", lk4["value"], "| warning:", (lk4["warning"] or "")[:40])

    # ---------------- 回归：内部查表系数必须回传（且带全局 id） ----------------
    mp = show(await S.server.call_tool(
        "calculate", {"formula_id": gid("motor_power"),
                      "params": {"P_kW": 16.24, "drive": "直联传动"}}))
    print("\ncalculate(motor_power) ->", round(mp["value"], 3), mp["unit"])
    assert mp["lookups"], "motor_power 必须回传内部查表结果"
    for item in mp["lookups"]:
        print("   lookups:", item["label"], item["key"], "->", item["value"],
              "| p%s" % item["book_page"])
    assert [x["table_id"] for x in mp["lookups"]] == [
        gid("t8_9_k"), gid("t8_10_eta_t")], mp["lookups"]

    plain = show(await S.server.call_tool(
        "calculate", {"formula_id": gid("ns"),
                      "params": {"n_rpm": 2900, "q_m3s": 0.025, "h_m": 50}}))
    assert plain["lookups"] == [], "不查表的公式应为空列表"
    print("calculate(ns) -> lookups 为空 ✓")

    # ---------------- 回归：多词查询 ----------------
    multi = show(await S.server.call_tool("search_formulas", {"query": "扬程 计算"}))
    ids = [f["id"] for f in multi["formulas"]]
    print("\nsearch_formulas(扬程 计算) ->", multi["count"], ids)
    assert gid("impeller_d2_from_h") in ids, "泛词'计算'不该抢走选择权"

    m2 = show(await S.server.call_tool("search_formulas", {"query": "比转速 效率"}))
    print("search_formulas(比转速 效率) ->", [f["id"] for f in m2["formulas"]])
    assert gid("ns") in [f["id"] for f in m2["formulas"]]

    # ---------------- 回归：系数表内联 ----------------
    ef = show(await S.server.call_tool(
        "calculate", {"formula_id": gid("pump_efficiency"),
                      "params": {"q_m3h": 90, "ns_cn": 89, "kind": "single"}}))
    print("\ncalculate(pump_efficiency) ->", ef["value"], ef["unit"])
    assert abs(ef["value"] - 75.5) < 0.01
    assert [x["table_id"] for x in ef["lookups"]] == [
        gid("t8_3_eff_single"), gid("t8_6_deta_low")]
    print("   内联表:", [(x["label"], x["key"], x["value"]) for x in ef["lookups"]])

    ms = show(await S.server.call_tool(
        "calculate", {"formula_id": gid("motor_rated_speed"), "params": {"poles": 4}}))
    print("calculate(motor_rated_speed, 4极) ->", ms["value"], ms["unit"])
    assert abs(ms["value"] - 1470) < 0.01, "4 极额定转速应为 1470，不是 2900"
    assert ms["lookups"][0]["table_id"] == gid("t8_2_sync")

    ap = show(await S.server.call_tool(
        "calculate", {"formula_id": gid("axial_pitch"),
                      "params": {"d_mm": 340.0, "ns_cn": 1000}}))
    print("calculate(axial_pitch, 由 n_s 查 z) ->", round(ap["value"], 2), ap["unit"])
    assert [x["table_id"] for x in ap["lookups"]] == [gid("t16_3_z_ns")]

    # ---------------- 回归：判据型（查表 + 比较 一步到位） ----------------
    pv = show(await S.server.call_tool("calculate", {
        "formula_id": gid("seal_pv_check"),
        "params": {"p_mpa": 0.48, "v_mps": 9.6, "pair": "SiC-石墨"}}))   # 半角破折号
    print("\ncalculate(seal_pv_check) ->", pv["value"], pv["unit"], "|", pv["conclusion"])
    assert pv["verdict"] == "合格" and pv["allow_pv"] == 18
    assert pv["lookups"][0]["table_id"] == gid("t22_3_pv")

    pv2 = show(await S.server.call_tool("calculate", {
        "formula_id": gid("seal_pv_check"),
        "params": {"p_mpa": 2.0, "v_mps": 9.6, "pair": "SiC—石墨"}}))
    assert pv2["verdict"] == "超限", "2.0×9.6=19.2 > 18 应判超限"

    sh = show(await S.server.call_tool("calculate", {
        "formula_id": gid("shaft_safety_check"),
        "params": {"sigma_s_mpa": 736, "sigma_d_mpa": 56.7,
                   "sigma_ratio": 1.83, "section": "轴上/键槽"}}))
    print("calculate(shaft_safety_check) ->", sh["value"], "| [n]=", sh["allow_n"],
          "|", sh["conclusion"])
    assert sh["verdict"] == "不合格" and sh["allow_n"] == 17
    assert sh["lookups"][0]["key"] == "合金钢 1.8", "σs/σ-1=1.83 应就近吸附到 1.8 档"

    # ---------------- 回归：坏输入只该回人话，不该抛异常 ----------------
    # 键型不对：数值表收到 "abc"，曾经的实现会让 ValueError 冒到 MCP 层
    bk = show(await S.server.call_tool(
        "lookup_table", {"table_id": gid("t8_9_k"), "key": "abc"}))
    print("\nlookup_table(键非数值) ->", bk["error"][:44])
    assert "键是数值" in bk["error"]

    # book 会被拼进文件路径，必须在书目录登记里核实，不能穿出 books/
    np1 = show(await S.server.call_tool(
        "read_page", {"book": "../../deploy", "book_page": 93}))
    print("read_page(book=../../deploy) ->", np1["error"][:44])
    assert "未登记的书目" in np1["error"]

    np2 = show(await S.server.call_tool(
        "get_figure", {"book": "nope", "fig_id": "图6-26"}))
    print("get_figure(book=nope) ->", np2["error"][:44])
    assert "未登记的书目" in np2["error"]

    # ---------------- 回归：全局 id 的两种写错方式 ----------------
    # 1) 漏了书目前缀：不能悄悄按短 id 解析（那就要在几本书之间猜）
    np3 = show(await S.server.call_tool("calculate", {
        "formula_id": "ns", "params": {"n_rpm": 2950, "q_m3s": 0.02, "h_m": 50}}))
    print("\ncalculate(短 id) ->", np3.get("reason"), np3.get("example"))
    assert np3.get("reason") == "missing_book_prefix", np3

    np4 = show(await S.server.call_tool("lookup_table", {
        "table_id": "t8_9_k", "key": 90, "column": "电动机"}))
    assert np4.get("reason") == "missing_book_prefix", np4

    # 2) 前缀不认识：报可用书目，不要让调用方去猜是不是拼错
    ub = show(await S.server.call_tool("calculate", {
        "formula_id": "no-such-book:ns",
        "params": {"n_rpm": 2950, "q_m3s": 0.02, "h_m": 50}}))
    print("calculate(book=no-such-book) ->", ub.get("reason"),
          [b["slug"] for b in ub.get("books", [])])
    assert ub.get("reason") == "unknown_book", ub
    assert BOOK in [b["slug"] for b in ub["books"]], ub

    uf = show(await S.server.call_tool("calculate", {
        "formula_id": gid("zzz"), "params": {}}))
    print("calculate(未知公式) ->", uf["reason"], uf["similar"])
    assert uf["reason"] == "unknown_formula" and "hint" in uf

    ut = show(await S.server.call_tool("lookup_table", {
        "table_id": gid("tz_zz"), "key": 1}))
    assert ut["reason"] == "unknown_table", ut


if __name__ == "__main__":
    asyncio.run(main())
