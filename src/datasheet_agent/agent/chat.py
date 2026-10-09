"""Messages graph for the official Agent Chat UI / LangGraph Server.

The existing runs API remains the owner of agent execution and credentials.
This graph checkpoints only chat messages, the document selector and run ID.
"""

from __future__ import annotations

import asyncio
import hashlib
import os
from typing import Annotated, Any, TypedDict

import httpx
from langchain_core.messages import AIMessage, AnyMessage, HumanMessage
from langgraph.graph import END, START, StateGraph, add_messages

from datasheet_agent.agent.models import AgentRequest


class ChatState(TypedDict, total=False):
    messages: Annotated[list[AnyMessage], add_messages]
    selector: dict[str, str]
    run_id: str | None
    waiting_user: bool


_GUIDANCE = (
    "请指定手册，例如：\n```json\n"
    '{"document_id":"手册ID","question":"供电电压是多少？"}\n```\n'
    "也可以使用 component_code（12 位器件代码）和可选的 file_name。"
    "同一会话后续可直接输入问题。"
)


def _reply(message: HumanMessage, content: str) -> dict[str, Any]:
    # Stable IDs also make checkpoint replay replace, rather than duplicate, replies.
    return {"messages": [AIMessage(content=content, id=f"answer-{message.id}")]}


def _latest_question(state: ChatState) -> HumanMessage:
    for message in reversed(state.get("messages", [])):
        if isinstance(message, HumanMessage):
            return message
    raise ValueError("chat input must contain a human message")


def _request(text: str, selector: dict[str, str]) -> AgentRequest:
    if text.lstrip().startswith("{"):
        return AgentRequest.model_validate_json(text)
    return AgentRequest.model_validate({**selector, "question": text})


def build_chat_graph(
    *, api_url: str, transport: httpx.AsyncBaseTransport | None = None, checkpointer: Any = None
) -> Any:
    """Compile a standard messages graph; transport is injectable for API tests."""

    async def submit(state: ChatState) -> dict[str, Any]:
        message = _latest_question(state)
        content = message.content
        if isinstance(content, list):
            text_blocks: list[str] = []
            for block in content:
                if (
                    not isinstance(block, dict)
                    or block.get("type") != "text"
                    or not isinstance(block.get("text"), str)
                ):
                    return _reply(message, "目前只支持文本问题。") | {"run_id": None}
                text_blocks.append(block["text"])
            content = "\n".join(text_blocks)
        text = content.strip()
        async with httpx.AsyncClient(base_url=api_url, transport=transport, timeout=30) as client:
            if state.get("waiting_user") and state.get("run_id"):
                response = await client.post(
                    f"/v1/agent/runs/{state['run_id']}/messages",
                    json={"message": text},
                )
                selector = state.get("selector", {})
            else:
                try:
                    request = _request(text, state.get("selector", {}))
                except ValueError:
                    return _reply(message, _GUIDANCE) | {"run_id": None}
                selector = request.model_dump(exclude={"question"}, exclude_none=True)
                # add_messages supplies a unique ID when the caller omits it.
                request_id = hashlib.sha256(str(message.id).encode()).hexdigest()
                response = await client.post(
                    "/v1/agent/runs",
                    json={**request.model_dump(), "client_request_id": f"chat-{request_id}"},
                )
            response.raise_for_status()
            record = response.json()
        return {"run_id": record["run_id"], "selector": selector, "waiting_user": False}

    async def wait_result(state: ChatState) -> dict[str, Any]:
        message = _latest_question(state)
        run_id = state["run_id"]
        async with httpx.AsyncClient(base_url=api_url, transport=transport, timeout=30) as client:
            try:
                while True:
                    response = await client.get(f"/v1/agent/runs/{run_id}")
                    response.raise_for_status()
                    record = response.json()
                    status = record["status"]
                    if status == "waiting_user":
                        payload = record.get("interrupt") or {}
                        content = payload.get("message") or "请补充信息以继续。"
                        candidates = payload.get("candidates", [])
                        if candidates:
                            content += "\n\n请选择一个文件，直接回复完整文件名：\n"
                            content += "\n".join(f"- {item['file_name']}" for item in candidates)
                        return _reply(message, content) | {"waiting_user": True}
                    if status in {"completed", "partial", "failed", "cancelled"}:
                        answer = record.get("answer") or {}
                        error = record.get("error") or {}
                        content = (
                            answer.get("markdown")
                            or answer.get("conclusion")
                            or error.get("message")
                            or f"任务已结束：{status}"
                        )
                        document = record.get("document") or {}
                        selector = state.get("selector", {})
                        if document.get("document_id"):
                            selector = {"document_id": document["document_id"]}
                        return _reply(message, content) | {
                            "selector": selector,
                            "waiting_user": False,
                            "run_id": None,
                        }
                    await asyncio.sleep(0.5)
            except asyncio.CancelledError:
                # UI Stop must stop the underlying agent as well as the stream.
                await asyncio.shield(client.post(f"/v1/agent/runs/{run_id}/cancel", json={}))
                raise

    builder = StateGraph(ChatState)
    builder.add_node("submit", submit)
    builder.add_node("wait_result", wait_result)
    builder.add_edge(START, "submit")
    builder.add_conditional_edges(
        "submit", lambda state: "wait_result" if state.get("run_id") else END
    )
    builder.add_edge("wait_result", END)
    return builder.compile(checkpointer=checkpointer)


# The official server owns thread persistence, SSE and the SDK protocol.
graph = build_chat_graph(
    api_url=os.environ.get("DATASHEET_CHAT_AGENT_API_URL", "http://127.0.0.1:8001")
)
