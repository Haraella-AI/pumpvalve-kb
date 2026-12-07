# -*- coding: utf-8 -*-
"""对远端 MCP 服务做连通性测试（服务器部署形态）。

    $env:PUMP_KB_URL='https://pump.example.com/mcp'
    $env:PUMP_KB_TOKEN='<token>'
    python tests/test_http.py

本机自测：
    python -m server.pump.server --http --port 8899 --token dev
    $env:PUMP_KB_URL='http://127.0.0.1:8899/mcp'; $env:PUMP_KB_TOKEN='dev'
"""
import asyncio
import json
import os
import sys
import urllib.error
import urllib.request

import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

URL = os.environ.get("PUMP_KB_URL", "http://127.0.0.1:8848/mcp")
TOKEN = os.environ.get("PUMP_KB_TOKEN", "")


def base() -> str:
    return URL.rsplit("/mcp", 1)[0]


def health() -> dict:
    with urllib.request.urlopen(base() + "/healthz", timeout=5) as r:
        return json.loads(r.read().decode("utf-8"))


def expect_401() -> int:
    req = urllib.request.Request(
        URL, data=b'{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}',
        headers={"Content-Type": "application/json"}, method="POST")
    try:
        urllib.request.urlopen(req, timeout=5)
    except urllib.error.HTTPError as e:
        return e.code
    return 200


async def main() -> int:
    print("health:", health())

    if TOKEN:
        code = expect_401()
        print("无 token 调用 ->", code, "（期望 401）")
        assert code == 401, "没有 token 也放行了"

    headers = {"Authorization": f"Bearer {TOKEN}"} if TOKEN else {}
    async with httpx2.AsyncClient(headers=headers, timeout=120) as http:
        async with streamable_http_client(URL, http_client=http) as (r, w):
            async with ClientSession(r, w) as s:
                init = await s.initialize()
                print("server:", init.server_info.name, init.server_info.version)
                tools = (await s.list_tools()).tools
                print("tools:", [t.name for t in tools])
                assert len(tools) == 7

                res = await s.call_tool("calculate", {
                    "formula_id": "pipeline_velocity",
                    "params": {"q_m3s": 0.025, "d_m": 0.1}})
                for block in res.content:
                    txt = getattr(block, "text", "")
                    if txt:
                        d = json.loads(txt)
                        print("calculate ->", round(d["value"], 3), d["unit"], "|", d["cite"])
                        break

                res = await s.call_tool("lookup_table", {
                    "table_id": "t8_9_k", "key": 90, "column": "电动机"})
                for block in res.content:
                    txt = getattr(block, "text", "")
                    if txt:
                        d = json.loads(txt)
                        print("lookup_table ->", d["value"], "|", d["cite"])
                        break
    print("通过")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
