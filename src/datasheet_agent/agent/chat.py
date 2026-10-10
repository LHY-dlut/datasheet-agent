"""Build the demo-style tool-calling agent for LangGraph Server."""

from typing import Any

from langchain.agents import create_agent
from langchain.chat_models import init_chat_model
from langchain.mcp import MCPAdapter

from datasheet_agent.config import get_settings

SYSTEM_PROMPT = (
    "你是一个器件手册问答 Agent，负责根据用户提供的器件代码下载手册，"
    "或使用用户指定的已入库手册回答问题。"
    "使用工具完成手册定位、下载、入库和检索；入库后确认状态为 ready 再检索。"
    "有多个候选手册时先询问用户选择，不擅自选择。"
    "严格忠实于工具查询到的手册内容，禁止自行发挥或胡编乱造；"
    "没有查到相关信息时直接回复未找到相关信息。"
    "回答参数时保留单位、Min/Typ/Max 和测试条件，并注明工具返回的页码或章节。"
)


async def create_graph() -> Any:
    """Let LangGraph Server own conversation checkpoints and streaming."""
    settings = get_settings()
    if not settings.llm_url or not settings.llm_model:
        raise ValueError("请配置 DATASHEET_LLM_URL 和 DATASHEET_LLM_MODEL")
    target: Any = (
        str(settings.agent_mcp_url)
        if settings.agent_mcp_url
        else {
            "mcpServers": {
                "datasheet": {"command": "uv", "args": ["run", "--frozen", "datasheet-agent-mcp"]}
            }
        }
    )
    async with MCPAdapter(target) as adapter:
        tools = await adapter.list_tools()
    model = init_chat_model(
        model=settings.llm_model,
        model_provider="openai",
        base_url=str(settings.llm_url).rstrip("/"),
        api_key=settings.llm_api_key.get_secret_value()
        if settings.llm_api_key
        else "not-configured",
        max_tokens=settings.llm_max_tokens,
        timeout=settings.llm_request_timeout_seconds,
        extra_body={"reasoning_split": True},
    )
    return create_agent(model=model, tools=tools, system_prompt=SYSTEM_PROMPT)
