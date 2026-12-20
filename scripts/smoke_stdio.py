"""Start the real server over stdio, connect an MCP client, list tools, and call one tool with a fake key.

    python scripts/smoke_stdio.py
The tool call is expected to fail with FlexiQuiz's 403 (fake key): that proves the request reached the real API.
"""
import asyncio
import os
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main() -> None:
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "flexiquiz_mcp.server"],
        env={**os.environ, "FLEXIQUIZ_API_KEY": "fake-key-for-smoke-test", "FLEXIQUIZ_ALLOW_WRITES": "1"},
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            init = await session.initialize()
            print("server:", init.server_info.name, init.server_info.version)
            tools = (await session.list_tools()).tools
            print(f"{len(tools)} tools:", ", ".join(sorted(t.name for t in tools)))
            result = await session.call_tool("list_quizzes", {})
            print("list_quizzes with a fake key ->", result.content[0].text[:160])


asyncio.run(main())
