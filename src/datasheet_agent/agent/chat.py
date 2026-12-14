"""Build the demo-style tool-calling agent for LangGraph Server."""

import os
import re
from typing import Any

from langchain.agents import create_agent
from langchain.agents.middleware import ModelRequest, dynamic_prompt
from langchain.chat_models import init_chat_model
from langchain.mcp import MCPAdapter
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from datasheet_agent.agent.review_synthesis import ANSWER_FORMAT_PROMPT
from datasheet_agent.agent.source_policy import (
    INPUT_CLASSIFICATION_POLICY,
    INPUT_STRUCTURE_EVIDENCE_POLICY,
    SOURCE_MAPPING_POLICY,
)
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

# 严格回答后缀：2026-12-07 起默认启用（citation 3.500→3.844，90/90 不掉分）；
# 需要复现旧口径时设置 DATASHEET_STRICT_ANSWER=0。
STRICT_ANSWER_SUFFIX = (
    "只回答被直接问到的参数；不要主动扩展无关参数，也不要给没有工具证据支撑的推论。"
    "确实需要补充上下文时，补充内容必须逐条给出 chunk_id 或章节号，否则宁可不写。"
)

# 只明确引用输出协议，不改数值、工况或答案范围；默认关闭以保留原90题提示词。
ID_CITATION_SUFFIX = (
    "本次引用要求：上述页码、章节仅作辅助定位，不能替代原始 chunk_id。"
    "每项有依据的事实结论后必须附工具真实返回的原始ID，如 [chunk-实际ID]；"
    "只引用支持该结论的片段，不得编造或改写ID。"
    "未找到所需信息可以明确拒答且不附引用，不得为凑引用附上无关片段。"
)

# 复用现有Review里“只答所问属性、未描述不等于不具备”的业务约束；不指定答案数值。
SINGLE_PARAM_GUARD_SUFFIX = (
    "只回答问题点名的数值属性；只问典型值就不展开最大/最小值，只问最大值就不展开典型/最小值。"
    "用户未指定测试条件时，必须先核对表头默认条件和同参数各条件行，"
    "不能把特殊工况行的值当成默认值；需要时补读对应参数表与表头条件。"
    "还要核对会改变数值含义的表格脚注，如脉冲宽度、占空比等测试限制，不能只看独立数值行。"
    "验证候选值时不要把该数值作为后续检索的必需前提，以免只找到支持先入结论的片段。"
    "字段未提供或不适用时只说明未提供或不适用；"
    "不得根据器件类别、图中未画出某模块等推断数量为零或功能不存在。"
) + SOURCE_MAPPING_POLICY


def system_prompt() -> str:
    """默认启用严格后缀；显式设置 DATASHEET_STRICT_ANSWER=0 可回到旧口径。"""
    prompt = SYSTEM_PROMPT
    if os.getenv("DATASHEET_STRICT_ANSWER", "1") != "0":
        prompt += STRICT_ANSWER_SUFFIX
    if os.getenv("DATASHEET_REQUIRE_CHUNK_IDS", "0") == "1":
        prompt += ID_CITATION_SUFFIX
    if os.getenv("DATASHEET_SINGLE_PARAM_GUARD", "0") == "1":
        prompt += SINGLE_PARAM_GUARD_SUFFIX
    return prompt


def requires_input_classification_policy(text: str) -> bool:
    """仅对明确的管脚输入分类任务共享既有业务规则，不改变一般参数问答口径。"""
    return bool(
        re.search(r"引脚|管脚|\bpin\b|\binput\b", text, re.I)
        and re.search(r"分类|classif|categor", text, re.I)
        and re.search(r"CMOS|TTL|上拉|下拉|高阻|pull.?up|pull.?down|impedance", text, re.I)
    )


@dynamic_prompt
def answer_format_prompt(request: ModelRequest) -> str:
    """只在当前轮已确认多册后增加展示约束，保留原单册90题提示词指纹。"""
    from datasheet_agent.agent.review import decode_tool_result

    ids: set[str] = set()
    classification = False
    for message in request.messages:
        if isinstance(message, HumanMessage):
            ids = set(re.findall(r"document_id\s*=\s*([A-Za-z0-9_:-]+)", message.text))
            classification = requires_input_classification_policy(message.text)
        elif isinstance(message, ToolMessage):
            try:
                payload = decode_tool_result(message)
            except (ValueError, TypeError):
                continue
            if payload.get("document_id"):
                ids.add(payload["document_id"])
    return (
        system_prompt()
        + (ANSWER_FORMAT_PROMPT if len(ids) > 1 else "")
        + (INPUT_STRUCTURE_EVIDENCE_POLICY + INPUT_CLASSIFICATION_POLICY if classification else "")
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
    graph = create_agent(
        model=model,
        tools=tools,
        system_prompt=system_prompt(),
        middleware=[
            answer_format_prompt,
            ToolInputRecoveryMiddleware(tools, max_corrections=settings.tool_input_max_corrections),
        ],
    )
    if settings.field_workflow_enabled:
        from datasheet_agent.agent.field_workflow import build_field_graph

        return build_field_graph(settings, model, tools, system_prompt(), graph)
    return graph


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
