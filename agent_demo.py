import asyncio
from pathlib import Path

from langchain.mcp import MCPAdapter
from langchain.agents import create_agent
from langchain.chat_models import init_chat_model
from langchain_core.runnables import RunnableConfig
from langchain_core.utils.uuid import uuid7
from langgraph.checkpoint.memory import InMemorySaver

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


async def main() -> None:
    agent_config: RunnableConfig = {
        "configurable": {"thread_id": str(uuid7())}
    }
    async with MCPAdapter(config) as adapter:
        tools = await adapter.list_tools()
        model = init_chat_model(
            model="yjq-minimax-m3-openai",
            base_url="https://llm-gateway.internal/v1",
            api_key="your-api-key",
            model_provider="openai"
        )

        agent = create_agent(
            model=model,
            system_prompt="你是一个器件手册解析Agent，负责根据用户提供的器件代码下载手册，或直接提供的手册，回答用户问题。你应该使用工具完成手册下载、入库、检索并回答问题，严格忠实于查询到的手册内容，禁止自行发挥，禁止胡编乱造，如果手册中没有查到相关信息，则直接回复未找到相关信息",
            tools=tools,
            checkpointer=InMemorySaver()
        )
        while True:
            try:
                question = await asyncio.to_thread(input, "Q：")
            except EOFError:
                break
            if not question.strip():
                continue
            result = await agent.ainvoke(
                {"messages": [{"role": "user", "content": question}]},
                config=agent_config,
            )
            print(f"A: {result['messages'][-1].text}")


if __name__ == "__main__":
    asyncio.run(main())
