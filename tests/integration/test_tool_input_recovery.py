"""Exercise parameter feedback and bounded model corrections with real agent graphs."""

import asyncio
import copy
from typing import Annotated, Any

import httpx
import pytest
from fastapi import FastAPI
from fastmcp import FastMCP
from langchain.agents import create_agent
from langchain.mcp import MCPAdapter
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.tools import StructuredTool
from langgraph.checkpoint.memory import InMemorySaver
from mcp.shared.exceptions import MCPError
from pydantic import BaseModel, ConfigDict, Field

from datasheet_agent.agent import chat
from datasheet_agent.agent.tool_input import (
    ToolInputRecoveryExhaustedError,
    ToolInputRecoveryMiddleware,
    invalid_input_rounds,
)
from datasheet_agent.config import Settings


class ToolCallingModel(FakeMessagesListChatModel):
    def bind_tools(self, tools: Any, **kwargs: Any) -> Any:
        return self


class Query(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query_id: str
    query: str


def call(name: str, args: dict[str, Any], call_id: str = "call-1") -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": call_id}])


VALID = {"document_id": "doc", "queries": [{"query_id": "q1", "query": "VIH"}]}


async def build(
    monkeypatch: pytest.MonkeyPatch,
    responses: list[AIMessage],
    *,
    settings: Settings | None = None,
) -> tuple[Any, list[Any]]:
    server = FastMCP("recovery-test")
    calls: list[Any] = []

    @server.tool
    def search_evidence(document_id: str, queries: list[Query]) -> str:
        calls.append(("search", document_id, [q.model_dump() for q in queries]))
        return "VIH min 1.2 V"

    @server.tool
    def get_evidence(chunk_id: str) -> str:
        calls.append(("evidence", chunk_id))
        return "原文证据"

    @server.tool
    def read_document_sections(
        document_id: str,
        section_ids: Annotated[list[str], Field(json_schema_extra={"uniqueItems": True})],
    ) -> str:
        calls.append(("sections", document_id, section_ids))
        return "章节原文"

    model = ToolCallingModel(responses=responses)
    monkeypatch.setattr(chat, "MCPAdapter", lambda target: MCPAdapter(server))
    monkeypatch.setattr(chat, "init_chat_model", lambda **kwargs: model)
    graph = await chat.build_graph(
        settings or Settings(_env_file=None, llm_url="http://model.test/v1", llm_model="test")
    )
    return graph, calls


@pytest.mark.parametrize(
    ("name", "bad", "fixed_name", "fixed", "hint"),
    [
        (
            "search_evidence",
            {**VALID, "queries": '[{"query_id":"q1","query":"VIH"}]'},
            "search_evidence",
            VALID,
            "queries 应为JSON 数组",
        ),
        (
            "search_evidence",
            {**VALID, "queries": [{"query": "VIH"}]},
            "search_evidence",
            VALID,
            "query_id",
        ),
        (
            "search_evidence",
            {"chunk_id": "chunk"},
            "get_evidence",
            {"chunk_id": "chunk"},
            "get_evidence",
        ),
        (
            "read_document_sections",
            {"document_id": "doc", "section_ids": ["s1", "s1"]},
            "read_document_sections",
            {"document_id": "doc", "section_ids": ["s1"]},
            "不允许重复",
        ),
    ],
)
async def test_invalid_arguments_are_feedback_and_only_corrected_call_reaches_server(
    monkeypatch: pytest.MonkeyPatch,
    name: str,
    bad: dict[str, Any],
    fixed_name: str,
    fixed: dict[str, Any],
    hint: str,
) -> None:
    original = copy.deepcopy(bad)
    graph, calls = await build(
        monkeypatch,
        [
            call(name, bad),
            call(fixed_name, fixed, "corrected"),
            AIMessage(content="根据工具原文回答"),
        ],
    )
    result = await graph.ainvoke({"messages": [HumanMessage(content="查询手册")]})
    feedback = [m for m in result["messages"] if isinstance(m, ToolMessage) and m.status == "error"]
    assert len(feedback) == 1 and hint in feedback[0].text
    assert feedback[0].tool_call_id == "call-1" and feedback[0].name == name
    assert result["messages"][-1].text == "根据工具原文回答"
    assert len(calls) == 1
    assert bad == original  # Middleware must never repair or mutate input arguments.


async def test_two_corrections_are_allowed_then_next_question_resets_budget(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bad = {**VALID, "queries": "[]"}
    graph, calls = await build(
        monkeypatch,
        [
            call("search_evidence", bad),
            call("search_evidence", bad, "bad-2"),
            call("search_evidence", VALID, "fixed"),
            AIMessage(content="第一次完成"),
            call("search_evidence", bad, "next-bad"),
            call("search_evidence", VALID, "next-fixed"),
            AIMessage(content="第二次完成"),
        ],
    )
    graph = graph.copy(update={"checkpointer": InMemorySaver()})
    config = {"configurable": {"thread_id": "same-thread"}}
    first = await graph.ainvoke({"messages": [HumanMessage(content="第一问")]}, config)
    assert first["messages"][-1].text == "第一次完成"
    assert invalid_input_rounds(first["messages"]) == 2
    second = await graph.ainvoke({"messages": [HumanMessage(content="第二问")]}, config)
    assert second["messages"][-1].text == "第二次完成"
    assert invalid_input_rounds(second["messages"]) == 1 and len(calls) == 2


async def test_third_invalid_round_stops_without_another_model_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bad = {**VALID, "queries": "[]"}
    graph, calls = await build(
        monkeypatch,
        [call("search_evidence", bad, f"bad-{i}") for i in range(5)]
        + [AIMessage(content="不应返回")],
    )
    with pytest.raises(ToolInputRecoveryExhaustedError, match="4轮纠正"):
        await graph.ainvoke({"messages": [HumanMessage(content="查询手册")]})
    assert calls == []


async def test_parallel_invalid_calls_consume_one_round_and_shared_graph_is_isolated(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bad = {**VALID, "queries": "[]"}
    batch = AIMessage(
        content="",
        tool_calls=[{"name": "search_evidence", "args": bad, "id": f"bad-{i}"} for i in range(4)],
    )
    graph, calls = await build(
        monkeypatch,
        [
            batch,
            call("search_evidence", bad, "second-round"),
            call("search_evidence", VALID, "fixed"),
            AIMessage(content="完成"),
        ],
    )
    graph = graph.copy(update={"checkpointer": InMemorySaver()})
    first = await graph.ainvoke(
        {"messages": [HumanMessage(content="第一会话")]}, {"configurable": {"thread_id": "one"}}
    )
    second = await graph.ainvoke(
        {"messages": [HumanMessage(content="第二会话")]}, {"configurable": {"thread_id": "two"}}
    )
    assert first["messages"][-1].text == second["messages"][-1].text == "完成"
    assert invalid_input_rounds(first["messages"]) == invalid_input_rounds(second["messages"]) == 2
    assert len(calls) == 2


async def test_remote_invalid_params_are_feedback_without_repeating_the_handler() -> None:
    attempts = []

    async def remote(value: str) -> str:
        attempts.append(value)
        if value == "bad":
            raise MCPError(-32602, "query_id values must be unique")
        return "remote evidence"

    tool = StructuredTool.from_function(coroutine=remote, name="remote", description="Remote query")
    model = ToolCallingModel(
        responses=[
            call("remote", {"value": "bad"}),
            call("remote", {"value": "fixed"}, "corrected"),
            AIMessage(content="回答"),
        ]
    )
    graph = create_agent(
        model=model, tools=[tool], middleware=[ToolInputRecoveryMiddleware([tool])]
    )
    result = await graph.ainvoke({"messages": [HumanMessage(content="查询")]})
    assert attempts == ["bad", "fixed"]
    assert invalid_input_rounds(result["messages"]) == 1


@pytest.mark.parametrize(
    "error",
    [
        MCPError(-32001, "unauthorized"),
        httpx.ConnectError("connection failed"),
        RuntimeError("backend"),
    ],
)
async def test_other_failures_are_propagated_without_retry(error: Exception) -> None:
    attempts = []

    async def remote(value: str) -> str:
        attempts.append(value)
        raise error

    tool = StructuredTool.from_function(coroutine=remote, name="remote", description="Remote query")
    model = ToolCallingModel(responses=[call("remote", {"value": "value"})])
    graph = create_agent(
        model=model, tools=[tool], middleware=[ToolInputRecoveryMiddleware([tool])]
    )
    with pytest.raises(type(error)):
        await graph.ainvoke({"messages": [HumanMessage(content="查询")]})
    assert attempts == ["value"]


async def test_error_feedback_does_not_echo_argument_values(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    graph, _ = await build(
        monkeypatch,
        [
            call("search_evidence", {"document_id": "private-doc", "queries": "private-question"}),
            AIMessage(content="无法完成工具查询"),
        ],
    )
    result = await graph.ainvoke({"messages": [HumanMessage(content="查询")]})
    feedback = next(m for m in result["messages"] if isinstance(m, ToolMessage))
    assert "private-doc" not in feedback.text and "private-question" not in feedback.text


async def test_exhausted_recovery_keeps_existing_http_502(monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    from datasheet_agent.api.ask import router
    from datasheet_agent.domain import DocumentStatus
    from datasheet_agent.errors import register_error_handlers

    bad = {**VALID, "queries": "[]"}
    graph, calls = await build(
        monkeypatch, [call("search_evidence", bad, f"bad-{i}") for i in range(5)]
    )
    app = FastAPI()
    app.include_router(router)
    register_error_handlers(app)
    app.state.agent_graph = graph
    app.state.agent_lock = asyncio.Lock()
    app.state.settings = Settings(_env_file=None, llm_url="http://model.test/v1", llm_model="test")
    app.state.repository = SimpleNamespace(
        get_document=lambda _: SimpleNamespace(status=DocumentStatus.READY)
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post("/v1/ask", json={"question": "document_id=doc 查询"})
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "dependency_unavailable"
    assert calls == []


async def test_correction_budget_is_configurable(monkeypatch: pytest.MonkeyPatch) -> None:
    bad = {**VALID, "queries": "[]"}
    strict = Settings(
        _env_file=None,
        llm_url="http://model.test/v1",
        llm_model="test",
        tool_input_max_corrections=0,
    )
    graph, calls = await build(
        monkeypatch,
        [call("search_evidence", bad, f"bad-{i}") for i in range(3)]
        + [AIMessage(content="不应返回")],
        settings=strict,
    )
    with pytest.raises(ToolInputRecoveryExhaustedError, match="0轮纠正"):
        await graph.ainvoke({"messages": [HumanMessage(content="查询手册")]})
    assert calls == []
