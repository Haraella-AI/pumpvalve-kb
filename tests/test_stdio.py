# -*- coding: utf-8 -*-
"""按 bundle 的启动方式，用 stdio 真连一次，确认 8 个工具对外可用。"""
import asyncio
import base64
import json
import os
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

W = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # 仓库根
PY = sys.executable                                              # 跑测试的解释器（需装好依赖）
SERVER = os.path.join(W, "server", "pump", "server.py")


def payload(res):
    for block in res.content:
        txt = getattr(block, "text", "")
        if txt:
            return json.loads(txt)
    return None


async def main():
    params = StdioServerParameters(
        command=PY, args=[SERVER], cwd=W,
        env={**os.environ, "PYTHONIOENCODING": "utf-8", "HF_HUB_OFFLINE": "1"},
    )
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w) as s:
            init = await s.initialize()
            print("server:", init.server_info.name, init.server_info.version)
            tools = (await s.list_tools()).tools
            print("tools:", [t.name for t in tools])
            print("instructions:", len(init.instructions or ""), "字符")

            d = payload(await s.call_tool("search_formulas", {}))
            print("\nsearch_formulas() ->", d["mode"], d["total"], "个公式,",
                  len(d["chapters"]), "章")

            d = payload(await s.call_tool("search_formulas", {"query": "轴径"}))
            print("search_formulas(轴径) ->", [f["id"] for f in d["formulas"]][:4])

            d = payload(await s.call_tool("read_page", {
                "book": "modern-pump-design", "book_page": 247}))
            print("read_page(p247) -> scripted:",
                  [f["id"] for f in d["scripted"]["formulas"]],
                  [t["id"] for t in d["scripted"]["tables"]])

            d = payload(await s.call_tool("read_section", {
                "section_id": "modern-pump-design:8.1.6", "limit": 1200}))
            print("read_section(8.1.6) ->", d["section"], "| pages", d["pages"])

            d = payload(await s.call_tool("calculate", {
                "formula_id": "modern-pump-design:shaft_power",
                "params": {"q_m3s": 0.025, "h_m": 30.33, "eta": 0.776}}))
            print("calculate(shaft_power) -> %.2f %s | %s" % (d["value"], d["unit"], d["cite"]))

            d = payload(await s.call_tool("search_tables", {"query": "余量"}))
            print("search_tables(余量) ->", [t["table_id"] for t in d["tables"]])

            d = payload(await s.call_tool("calculate", {
                "formula_id": "modern-pump-design:motor_power",
                "params": {"P_kW": 16.24, "drive": "直联传动"}}))
            print("calculate(motor_power) -> %.3f %s | lookups: %s"
                  % (d["value"], d["unit"],
                     [(x["label"], x["key"], x["value"]) for x in d["lookups"]]))

            d = payload(await s.call_tool("search_formulas", {"query": "扬程 计算"}))
            print("search_formulas(扬程 计算) ->", [f["id"] for f in d["formulas"]][:4])

            d = payload(await s.call_tool("lookup_table", {
                "table_id": "modern-pump-design:t22_12_flush", "key": 100}))
            print("lookup_table(t22_12_flush, 100) -> %s %s | %s"
                  % (d["value"], d["unit"], d["cite"]))

            res = await s.call_tool("get_figure", {
                "book": "modern-pump-design", "fig_id": "图5-17"})
            d = payload(res)
            imgs = [b for b in res.content if getattr(b, "type", "") == "image"]
            print("get_figure(图5-17) ->", d.get("caption"))
            print("   图片:", [f"{len(base64.b64decode(b.data))} B {b.mime_type}" for b in imgs])
            assert imgs, "stdio 下 get_figure 也应内联图片"
            assert base64.b64decode(imgs[0].data)[:4] == b"\x89PNG"


if __name__ == "__main__":
    asyncio.run(main())
