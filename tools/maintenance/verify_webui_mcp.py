import asyncio
import os
from private_ai import core
core.init()
os.environ["WEBUI_SECRET_KEY"] = core.secret("webui")
os.environ["OFFLINE_MODE"] = "true"
from open_webui.utils.mcp.client import MCPClient


async def main():
    core.init()
    client = MCPClient(server_name="private-ai")
    try:
        await client.connect("http://127.0.0.1:8765/mcp",
                             headers={"Authorization": "Bearer " + core.secret("mcp")})
        specs = await client.list_tool_specs()
        print("Open WebUI MCP client discovered:", ", ".join(sorted(x["name"] for x in specs)))
        assert any(x["name"] == "change_tags" for x in specs)
    finally:
        await client.disconnect()


asyncio.run(main())
