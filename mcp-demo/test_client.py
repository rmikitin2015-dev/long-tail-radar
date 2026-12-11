import asyncio

from fastmcp import Client

from server import mcp


async def main():
    async with Client(mcp) as client:
        tools = await client.list_tools()
        print("TOOLS:", [t.name for t in tools])
        stats = await client.call_tool("pipeline_stats", {})
        print("STATS:", getattr(stats, "data", None) or stats.content)
        found = await client.call_tool("search_tokens", {"query": "curr", "limit": 3})
        print("SEARCH:", getattr(found, "data", None) or found.content)
        risk = await client.call_tool("get_token_risk", {"symbol": "curr"})
        print("RISK:", getattr(risk, "data", None) or risk.content)
        top = await client.call_tool("top_risky", {"limit": 3})
        print("TOP_RISKY:", getattr(top, "data", None) or top.content)


if __name__ == "__main__":
    asyncio.run(main())
