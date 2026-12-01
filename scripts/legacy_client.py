"""Run from separate MCP v1 environment: python legacy_client.py /path/to/server/python."""
import asyncio,sys
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client
async def main():
    async with stdio_client(StdioServerParameters(command=sys.argv[1],args=['-m','pywebview_driver_mcp'])) as (r,w):
        async with ClientSession(r,w) as c:
            await c.initialize();assert len((await c.list_tools()).tools)==21
            assert not (await c.call_tool('get_guide',{'topic':'development'})).isError
asyncio.run(main())
