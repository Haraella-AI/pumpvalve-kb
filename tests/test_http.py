# -*- coding: utf-8 -*-
"""通过 streamable-http 连接，验证 MCP 协议层"""
import asyncio

URL = "http://127.0.0.1:8848/mcp"

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


async def main():
    async with streamable_http_client(URL) as streams:
        read, write = streams[0], streams[1]
        async with ClientSession(read, write) as session:
            init = await session.initialize()
            print("connected:", init.server_info.name, init.server_info.version)
            tools = await session.list_tools()
            for t in tools.tools:
                print("  tool:", t.name)
            r = await session.call_tool("search_book", {"query": "机械密封冲洗方案", "top_k": 2})
            print("call ok, content blocks:", len(r.content))


if __name__ == "__main__":
    asyncio.run(main())

