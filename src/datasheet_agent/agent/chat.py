"""Build the demo-style tool-calling agent for LangGraph Server."""

import os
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

# 实验开关：默认关闭，保持与冻结基线同一提示词；开启后才收紧回答范围。
STRICT_ANSWER_SUFFIX = (
    "只回答被直接问到的参数；不要主动扩展无关参数，也不要给没有工具证据支撑的推论。"
    "确实需要补充上下文时，补充内容必须逐条给出 chunk_id 或章节号，否则宁可不写。"
)


def system_prompt() -> str:
    if os.getenv("DATASHEET_STRICT_ANSWER") == "1":
        return SYSTEM_PROMPT + STRICT_ANSWER_SUFFIX
    return SYSTEM_PROMPT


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
        extra_body=settings.llm_extra_body,
    )
    return create_agent(
        model=model,
        tools=tools,
        system_prompt=system_prompt(),
        middleware=[
            ToolInputRecoveryMiddleware(tools, max_corrections=settings.tool_input_max_corrections)
        ],
    )


async def answer_question(graph: Any, question: str) -> str:
    """Run one independent question through the same graph used by chat."""
    result = await graph.ainvoke({"messages": [HumanMessage(content=question)]})
    messages = result.get("messages", [])
    final = messages[-1] if messages else None
    if not isinstance(final, AIMessage) or final.tool_calls:
        raise ValueError("agent did not produce a final answer")
    answer = re.sub(r"<think>.*?</think>", "", final.text, flags=re.S).strip()
    if not answer:
        raise ValueError("agent final answer is empty")
    return answer
