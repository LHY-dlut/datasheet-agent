"""Build the demo-style tool-calling agent for LangGraph Server."""

import re
from typing import Any

from langchain.agents import create_agent
from langchain.chat_models import init_chat_model
from langchain.mcp import MCPAdapter
from langchain_core.messages import AIMessage, HumanMessage

from datasheet_agent.agent.tool_input import ToolInputRecoveryMiddleware
from datasheet_agent.config import Settings, get_settings

SYSTEM_PROMPT = (
    "你是一个器件手册问答 Agent，负责根据用户提供的器件代码下载手册，"
    "或使用用户指定的已入库手册回答问题。"
    "使用工具完成手册定位、下载、入库和检索；入库后确认状态为 ready 再检索。"
    "有多个候选手册时先询问用户选择，不擅自选择。"
    "严格忠实于工具查询到的手册内容，禁止自行发挥或胡编乱造；"
    "没有查到相关信息时直接回复未找到相关信息。"
    "回答参数时保留单位、Min/Typ/Max 和测试条件，并注明工具返回的页码或章节。"
    "工具参数错误不代表手册没有相关内容，应根据错误提示修正调用参数。"
    "无法完成工具查询时如实说明失败，不得编造查询结果。"
)


async def create_graph() -> Any:
    """Let LangGraph Server own conversation checkpoints and streaming."""
    return await build_graph(get_settings())


async def build_graph(settings: Settings) -> Any:
    """Build the shared graph using the caller's application configuration."""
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
    return create_agent(
        model=model,
        tools=tools,
        system_prompt=SYSTEM_PROMPT,
        middleware=[ToolInputRecoveryMiddleware(tools)],
    )


async def answer_question(graph: Any, document_id: str, question: str) -> str:
    """Run one independent question through the same graph used by chat."""
    result = await graph.ainvoke(
        {
            "messages": [
                HumanMessage(
                    content=(
                        f"请仅使用已入库手册 document_id={document_id}，"
                        f"通过工具查询后回答：\n{question}"
                    )
                )
            ]
        }
    )
    messages = result.get("messages", [])
    final = messages[-1] if messages else None
    if not isinstance(final, AIMessage) or final.tool_calls:
        raise ValueError("agent did not produce a final answer")
    answer = re.sub(r"<think>.*?</think>", "", final.text, flags=re.S).strip()
    if not answer:
        raise ValueError("agent final answer is empty")
    return answer
