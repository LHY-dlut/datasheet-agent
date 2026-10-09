"""Native chat nodes and per-run dependency factory for LangGraph Server."""

from __future__ import annotations

import asyncio
import time
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage
from langgraph.types import Overwrite
from langgraph_sdk.runtime import ServerRuntime
from pydantic import SecretStr

from datasheet_agent.adapters.zte_sso import (
    LocalSSOError,
    LocalUDSSSOClient,
    credentials_from_environment,
)
from datasheet_agent.config import Settings, get_settings

from .graph import _runtime_context, build_agent_graph
from .llm import OpenAILikeAgentLLM
from .mcp_client import MCPAuthHeaders, StreamableHTTPKnowledgeBaseClient
from .models import AgentFlowError, AgentFlowErrorCode, AgentRequest
from .state import AgentGraphState, AgentRuntimeContext

_GUIDANCE = (
    "请指定手册，例如：\n```json\n"
    '{"document_id":"手册ID","question":"供电电压是多少？"}\n```\n'
    "也可以使用 component_code（12 位器件代码）和可选的 file_name。"
    "同一会话后续可直接输入问题。"
)


def _reply(message: HumanMessage, content: str) -> dict[str, Any]:
    return {"messages": [AIMessage(content=content, id=f"answer-{message.id}")]}


async def prepare_chat(state: AgentGraphState) -> dict[str, Any]:
    """Start one question, retaining only chat history and the document selector."""

    messages = state.get("messages", [])
    if not messages or not isinstance(messages[-1], HumanMessage):
        message = HumanMessage(content=state.get("question", ""))
    else:
        message = messages[-1]
    content = message.content
    if isinstance(content, list):
        text_blocks: list[str] = []
        for block in content:
            if (
                not isinstance(block, dict)
                or block.get("type") != "text"
                or not isinstance(block.get("text"), str)
            ):
                return _reply(message, "目前只支持文本问题。") | {"question": ""}
            text_blocks.append(block["text"])
        content = "\n".join(text_blocks)
    text = content.strip()
    document = state.get("document")
    document_id = document.document_id if document else state.get("document_id")
    selector = (
        {"document_id": document_id}
        if document_id
        else {"component_code": state.get("component_code"), "file_name": state.get("file_name")}
    )
    try:
        request = (
            AgentRequest.model_validate_json(text)
            if text.startswith("{")
            else AgentRequest.model_validate({**selector, "question": text})
        )
    except ValueError:
        return _reply(message, _GUIDANCE) | {"question": ""}
    return {
        **request.model_dump(),
        "messages": [message],
        "selected_file_name": None,
        "candidates": [],
        "ingestion_status": None,
        "ingestion_started_at": None,
        "error": None,
        "plan": None,
        "evidence": Overwrite([]),
        "requirement_assessments": [],
        "evidence_recommendation": "",
        "evidence_next": "",
        "retrieval_round": 0,
        "fallback_used": False,
        "outline_sections": [],
        "read_section_ids": [],
        "pending_chunk_ids": [],
        "pending_matches": {},
        "calculations": Overwrite([]),
        "tool_calls": Overwrite(0),
        "warnings": Overwrite([]),
        "answer": None,
        "document": None,
    }


async def wait_ingestion_native(state: AgentGraphState) -> dict[str, Any]:
    """Wait in a cancellable node; each status poll is a separate checkpointed step."""

    settings = _runtime_context().settings
    started = state.get("ingestion_started_at") or time.time()
    remaining = settings.agent_ingestion_timeout_seconds - (time.time() - started)
    if remaining > 0:
        await asyncio.sleep(min(settings.agent_ingestion_poll_interval_seconds, remaining))
    if time.time() - started >= settings.agent_ingestion_timeout_seconds:
        return {
            "error": AgentFlowError(
                code=AgentFlowErrorCode.DEPENDENCY_UNAVAILABLE,
                message="等待手册入库超时，请检查文档状态后重新提问。",
            )
        }
    return {}


async def render_answer(state: AgentGraphState) -> dict[str, Any]:
    message = next(item for item in reversed(state["messages"]) if isinstance(item, HumanMessage))
    answer = state.get("answer")
    error = state.get("error")
    content = (
        (answer.markdown or answer.conclusion)
        if answer
        else error.message
        if error
        else "未生成答案。"
    )
    # Emit only the guarded answer; intermediate structured LLM drafts stay private.
    return _reply(message, content)


def create_runtime(settings: Settings) -> AgentRuntimeContext:
    async def load_auth() -> MCPAuthHeaders:
        credentials = credentials_from_environment()
        if credentials is None:
            if settings.environment != "development":
                raise LocalSSOError("backend SRM credentials are not configured")
            client = LocalUDSSSOClient(
                settings.local_sso_url, timeout_seconds=settings.local_sso_timeout_seconds
            )
            try:
                credentials = await client.get_credentials()
            finally:
                await client.close()
        return MCPAuthHeaders(
            coclaw_empno=credentials.employee_number,
            coclaw_token=SecretStr(credentials.token),
            coclaw_appcode=credentials.app_code,
        )

    return AgentRuntimeContext(
        kb=StreamableHTTPKnowledgeBaseClient.from_settings(settings),
        llm=OpenAILikeAgentLLM.from_settings(settings),
        settings=settings,
        auth_loader=load_auth,
    )


async def create_graph(runtime: ServerRuntime[None]) -> Any:
    """The server owns threads, runs, cancellation, streaming and checkpoint storage."""

    context = None
    if runtime.execution_runtime is not None:
        # Settings and client construction can perform synchronous file I/O.
        context = await asyncio.to_thread(lambda: create_runtime(get_settings()))
    return build_agent_graph(chat=True, runtime_context=context).with_config(
        {"recursion_limit": 1000}
    )
