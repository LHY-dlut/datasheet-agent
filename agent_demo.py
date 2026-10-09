import asyncio

from langchain.mcp import MCPAdapter

config = {
    "mcpServers": {
        "math": {
            "command": "uv", "args": [
                "run",
                "datasheet-agent-mcp"
            ]
        }
    }
}


async def main():
    async with MCPAdapter(config) as adapter:
        tools = await adapter.list_tools()
        print(tools)


if __name__ == "__main__":
    asyncio.run(main())
