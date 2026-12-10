# -*- coding: utf-8 -*-
"""进程内调用 MCP 工具，验证逻辑（不经过 stdio 传输）"""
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


def show(res):
    for block in res.content:
        txt = getattr(block, "text", "")
        if txt:
            return json.loads(txt)
    return None


async def main():
    tools = await S.server.list_tools()
    print("tools:", [t.name for t in tools])
    print("instructions:", len(S.INSTRUCTIONS), "字符\n")

    d = show(await S.server.call_tool("search_book", {"query": "离心泵汽蚀余量怎么计算", "top_k": 3}))
    print("search_book ->", d["count"], "条")
    for r in d["results"]:
        print("  %d. [%s | %s | p%s] %s"
              % (r["rank"], r["chapter"][:12], r["section"][:16], r["book_page"],
                 r["text"][:50].replace("\n", " ")))
    print("  父节长度:", [len(r["parent_excerpt"]) for r in d["results"]])
    assert d["books"] == ["modern-pump-design"], d["books"]
    # 书名一律 book_title：search 结果曾经用 title，与 calculate/lookup 的
    # book_title 冲突（lookup_table 的 title 还是表名），调用方只能靠规则猜
    assert "book_title" in d["results"][0], sorted(d["results"][0])
    assert "title" not in d["results"][0], sorted(d["results"][0])

    # ---------------- 回归：学科 scope ----------------
    sc = show(await S.server.call_tool(
        "search_book", {"query": "密封", "top_k": 2, "scope": "mechanical"}))
    print("scope=mechanical ->", sc["scope"], sc["books"], sc["count"], "条")
    assert sc["books"] == ["modern-pump-design"]

    bad_scope = show(await S.server.call_tool(
        "search_book", {"query": "腐蚀", "top_k": 2, "scope": "chemical"}))
    print("scope=chemical ->", bad_scope.get("error", "")[:40])
    assert "没有书匹配" in bad_scope["error"]

    d2 = show(await S.server.call_tool("read_page", {"book_page": 87}))
    print("\nread_page(87) ->", len(d2["text"]), "字, 截断:", d2["truncated"])
    print("  ", d2["text"][:80].replace("\n", " "))

    res3 = await S.server.call_tool("get_figure", {"fig_id": "图6—26"})
    d3 = show(res3)
    imgs = [b for b in res3.content if getattr(b, "type", "") == "image"]
    print("\nget_figure(图6—26) ->", d3.get("caption"), "| p", d3.get("book_page"),
          "|", d3.get("image"))
    assert imgs, "get_figure 必须内联图片：服务器部署时 path 对本机没有意义"
    assert base64.b64decode(imgs[0].data)[:4] == b"\x89PNG", "内联的应是真 PNG"
    assert d3["image"]["inlined"] is True and d3["image"]["bytes"] > 0

    only_text = await S.server.call_tool("get_figure", {"fig_id": "图6-26", "inline": False})
    assert not [b for b in only_text.content if getattr(b, "type", "") == "image"], \
        "inline=False 时不该带图片"
    print("get_figure(inline=False) -> 仅文本，", len(show(only_text)["caption"]), "字题注")

    d4 = show(await S.server.call_tool("get_figure", {"fig_id": "图99-99"}))
    print("get_figure(不存在) ->", d4)

    # ---------------- 计算类工具 ----------------
    idx = show(await S.server.call_tool("list_formulas", {}))
    print("\nlist_formulas() -> %s, %d 章" % (idx["mode"], len(idx["chapters"])))

    lst = show(await S.server.call_tool("list_formulas", {"query": "流速"}))
    print("list_formulas(流速) ->", [(f["id"], f["params"]) for f in lst["formulas"]])

    c = show(await S.server.call_tool(
        "calculate", {"formula_id": "pipeline_velocity", "params": {"q_m3s": 0.025, "d_m": 0.1}}))
    print("calculate(pipeline_velocity) ->", round(c["value"], 3), c["unit"], "|", c["cite"])
    assert c["kb_version"].startswith(S.VERSION + "+d-"), c["kb_version"]

    c2 = show(await S.server.call_tool(
        "calculate", {"formula_id": "shaft_power", "params": {"q_m3s": 0.025, "h_m": 30, "eta": 0.78}}))
    print("calculate(shaft_power) ->", round(c2["value"], 2), c2["unit"])

    bad = show(await S.server.call_tool("calculate", {"formula_id": "ns", "params": {"n_rpm": 2950}}))
    print("calculate(缺参) -> 被拒:", bad["error"][:50])

    tl = show(await S.server.call_tool("list_tables", {"query": "余量"}))
    print("\nlist_tables(余量) ->", [t["table_id"] for t in tl["tables"]])

    lk = show(await S.server.call_tool("lookup_table", {"table_id": "t8_9_k", "key": 90, "column": "电动机"}))
    print("lookup_table(t8_9_k, 90) ->", lk["value"], "|", lk["cite"])
    assert lk["kb_version"] == c["kb_version"], "同一进程内两个工具应报同一数据版本"

    lk2 = show(await S.server.call_tool("lookup_table", {"table_id": "t8_3_eff_single", "key": 45}))
    print("lookup_table(t8_3_eff_single, 45) ->", lk2["value"], "%")

    lk3 = show(await S.server.call_tool("lookup_table", {"table_id": "t8_3_eff_single", "key": 20000}))
    print("lookup_table(超范围) -> 被拒:", lk3["error"][:60])

    lk4 = show(await S.server.call_tool("lookup_table", {"table_id": "t8_14_kl2_multistage", "key": 190}))
    print("lookup_table(勘误格) ->", lk4["value"], "| warning:", (lk4["warning"] or "")[:40])

    # ---------------- 回归：内部查表系数必须回传 ----------------
    mp = show(await S.server.call_tool(
        "calculate", {"formula_id": "motor_power",
                      "params": {"P_kW": 16.24, "drive": "直联传动"}}))
    print("\ncalculate(motor_power) ->", round(mp["value"], 3), mp["unit"])
    assert mp["lookups"], "motor_power 必须回传内部查表结果"
    for lk in mp["lookups"]:
        print("   lookups:", lk["label"], lk["key"], "->", lk["value"], "| p%s" % lk["book_page"])
    assert [x["table_id"] for x in mp["lookups"]] == ["t8_9_k", "t8_10_eta_t"]

    plain = show(await S.server.call_tool(
        "calculate", {"formula_id": "ns", "params": {"n_rpm": 2900, "q_m3s": 0.025, "h_m": 50}}))
    assert plain["lookups"] == [], "不查表的公式应为空列表"
    print("calculate(ns) -> lookups 为空 ✓")

    # ---------------- 回归：多词查询 ----------------
    multi = show(await S.server.call_tool("list_formulas", {"query": "扬程 计算"}))
    ids = [f["id"] for f in multi["formulas"]]
    print("\nlist_formulas(扬程 计算) ->", multi["count"], ids)
    assert "impeller_d2_from_h" in ids, "泛词'计算'不该抢走选择权"

    m2 = show(await S.server.call_tool("list_formulas", {"query": "比转速 效率"}))
    print("list_formulas(比转速 效率) ->", [f["id"] for f in m2["formulas"]])
    assert "ns" in [f["id"] for f in m2["formulas"]]

    # ---------------- 回归：系数表内联 ----------------
    ef = show(await S.server.call_tool(
        "calculate", {"formula_id": "pump_efficiency",
                      "params": {"q_m3h": 90, "ns_cn": 89, "kind": "single"}}))
    print("\ncalculate(pump_efficiency) ->", ef["value"], ef["unit"])
    assert abs(ef["value"] - 75.5) < 0.01
    assert [x["table_id"] for x in ef["lookups"]] == ["t8_3_eff_single", "t8_6_deta_low"]
    print("   内联表:", [(x["label"], x["key"], x["value"]) for x in ef["lookups"]])

    ms = show(await S.server.call_tool(
        "calculate", {"formula_id": "motor_rated_speed", "params": {"poles": 4}}))
    print("calculate(motor_rated_speed, 4极) ->", ms["value"], ms["unit"])
    assert abs(ms["value"] - 1470) < 0.01, "4 极额定转速应为 1470，不是 2900"
    assert ms["lookups"][0]["table_id"] == "t8_2_sync"

    ap = show(await S.server.call_tool(
        "calculate", {"formula_id": "axial_pitch", "params": {"d_mm": 340.0, "ns_cn": 1000}}))
    print("calculate(axial_pitch, 由 n_s 查 z) ->", round(ap["value"], 2), ap["unit"])
    assert [x["table_id"] for x in ap["lookups"]] == ["t16_3_z_ns"]

    # ---------------- 回归：判据型（查表 + 比较 一步到位） ----------------
    pv = show(await S.server.call_tool("calculate", {
        "formula_id": "seal_pv_check",
        "params": {"p_mpa": 0.48, "v_mps": 9.6, "pair": "SiC-石墨"}}))   # 半角破折号
    print("\ncalculate(seal_pv_check) ->", pv["value"], pv["unit"], "|", pv["conclusion"])
    assert pv["verdict"] == "合格" and pv["allow_pv"] == 18
    assert pv["lookups"][0]["table_id"] == "t22_3_pv"

    pv2 = show(await S.server.call_tool("calculate", {
        "formula_id": "seal_pv_check",
        "params": {"p_mpa": 2.0, "v_mps": 9.6, "pair": "SiC—石墨"}}))
    assert pv2["verdict"] == "超限", "2.0×9.6=19.2 > 18 应判超限"

    sh = show(await S.server.call_tool("calculate", {
        "formula_id": "shaft_safety_check",
        "params": {"sigma_s_mpa": 736, "sigma_d_mpa": 56.7,
                   "sigma_ratio": 1.83, "section": "轴上/键槽"}}))
    print("calculate(shaft_safety_check) ->", sh["value"], "| [n]=", sh["allow_n"], "|", sh["conclusion"])
    assert sh["verdict"] == "不合格" and sh["allow_n"] == 17
    assert sh["lookups"][0]["key"] == "合金钢 1.8", "σs/σ-1=1.83 应就近吸附到 1.8 档"

    # ---------------- 回归：坏输入只该回人话，不该抛异常 ----------------
    # 键型不对：数值表收到 "abc"，曾经的实现会让 ValueError 冒到 MCP 层
    bk = show(await S.server.call_tool("lookup_table", {"table_id": "t8_9_k", "key": "abc"}))
    print("\nlookup_table(键非数值) ->", bk["error"][:44])
    assert "键是数值" in bk["error"]

    # book 会被拼进文件路径，必须在书目录登记里核实，不能穿出 books/
    np1 = show(await S.server.call_tool("read_page", {"book_page": 93, "book": "../../deploy"}))
    print("read_page(book=../../deploy) ->", np1["error"][:44])
    assert "未登记的书目" in np1["error"]

    np2 = show(await S.server.call_tool("get_figure", {"fig_id": "图6-26", "book": "nope"}))
    print("get_figure(book=nope) ->", np2["error"][:44])
    assert "未登记的书目" in np2["error"]

    # ---------------- 回归：书目拼错不该崩在错误分支里 ----------------
    # 曾经的实现把 compute.list_formulas() 的 dict 当 Formula 对象用（f["id"] 判条件、
    # f.id 取结果），于是「公式存在 + book 拼错」必然 AttributeError，MCP 层只剩
    # 一句 "Error executing tool calculate"。
    ub = show(await S.server.call_tool("calculate", {
        "formula_id": "ns", "params": {"n_rpm": 2950, "q_m3s": 0.02, "h_m": 50},
        "book": "no-such-book"}))
    print("\ncalculate(book=no-such-book) ->", ub.get("reason"), ub.get("books"))
    assert ub.get("reason") == "unknown_book", ub
    assert "modern-pump-design" in ub["books"], ub

    uf = show(await S.server.call_tool("calculate", {"formula_id": "zzz", "params": {}}))
    print("calculate(未知公式) ->", uf["reason"], uf["similar"])
    assert uf["reason"] == "unknown_formula" and "hint" in uf

    lt = show(await S.server.call_tool("list_tables", {"book": "no-such-book"}))
    print("list_tables(book=no-such-book) ->", lt.get("reason"))
    assert lt.get("reason") == "unknown_book", lt

    lf = show(await S.server.call_tool("list_formulas", {"book": "no-such-book"}))
    assert lf.get("reason") == "unknown_book", lf


if __name__ == "__main__":
    asyncio.run(main())
