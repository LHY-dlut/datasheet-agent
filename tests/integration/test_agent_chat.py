"""Native LangGraph chat, checkpoints, interrupts, streams and cancellation."""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from langchain_core.messages import HumanMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command
from pydantic import SecretStr

from datasheet_agent.agent import chat
from datasheet_agent.agent.graph import build_agent_graph
from datasheet_agent.agent.mcp_client import MCPAuthHeaders
from datasheet_agent.agent.models import DocumentLifecycleStatus
from datasheet_agent.main import create_app
from tests.agent.test_graph import (
    TOKEN,
    FakeKB,
    FakeLLM,
    candidate,
    context_for,
    draft,
    evaluation,
    hit,
    make_settings,
    plan,
)


def runtime(*, turns: int = 1, **kb_options: Any) -> Any:
    kb = FakeKB(
        search_hits={"r1": [hit("chunk-1", "VIH min 1.2 V")]},
        evidence_details={"chunk-1": "Electrical Characteristics | VIH | min 1.2 V | VCC=3.3 V"},
        **kb_options,
    )
    return context_for(kb, FakeLLM([plan(), evaluation(), draft()] * turns))


def question(**fields: str) -> dict[str, Any]:
    return {
        "messages": [
            HumanMessage(
                content=[
                    {
                        "type": "text",
                        "text": json.dumps({"question": "VIH 最小值是多少？", **fields}),
                    }
                ]
            )
        ]
    }


async def test_native_stream_reuses_document_and_resets_per_question_state() -> None:
    ctx = runtime(turns=2)
    graph = build_agent_graph(chat=True, runtime_context=ctx, checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": "chat"}}
    updates = [
        item
        async for item in graph.astream(
            question(document_id="doc-1"), config, stream_mode="updates"
        )
    ]
    assert "retrieve_evidence" in {key for item in updates for key in item}
    assert "guard_answer" in {key for item in updates for key in item}
    assert "1.2 V" in updates[-1]["render_answer"]["messages"][0].content
    first = (await graph.aget_state(config)).values
    second = await graph.ainvoke({"messages": [HumanMessage(content="再确认 VIH 最小值")]}, config)
    state = (await graph.aget_state(config)).values
    assert len(second["messages"]) == 4
    assert second["document"].document_id == "doc-1"
    assert state["tool_calls"] == first["tool_calls"]
    assert len(state["evidence"]) == 1
    assert "1.2 V" in second["messages"][-1].content


async def test_new_document_selector_replaces_pinned_document() -> None:
    ctx = runtime(turns=2)
    graph = build_agent_graph(chat=True, runtime_context=ctx, checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": "switch"}}
    await graph.ainvoke(question(document_id="doc-1"), config)
    ctx.kb.document_id = "doc-2"
    result = await graph.ainvoke(question(document_id="doc-2"), config)
    assert result["document"].document_id == "doc-2"
    assert result["answer"].evidence[0].document_id == "doc-2"


async def test_selection_interrupt_restores_and_accepts_official_ui_decision() -> None:
    ctx = runtime(
        candidates=[candidate("a.pdf", ingestible=True), candidate("b.pdf", ingestible=True)]
    )
    saver = InMemorySaver()
    graph = build_agent_graph(chat=True, runtime_context=ctx, checkpointer=saver)
    config = {"configurable": {"thread_id": "selection"}}
    first = await graph.ainvoke(question(component_code="123456789012"), config)
    payload = first["__interrupt__"][0].value
    assert payload["type"] == "document_selection"
    assert payload["action_requests"][0]["name"] == "select_document"
    assert "b.pdf" in payload["action_requests"][0]["description"]
    graph = build_agent_graph(chat=True, runtime_context=ctx, checkpointer=saver)
    result = await graph.ainvoke(
        Command(
            resume={
                "decisions": [
                    {
                        "type": "edit",
                        "edited_action": {
                            "name": "select_document",
                            "args": {"file_name": "b.pdf"},
                        },
                    }
                ]
            }
        ),
        config,
    )
    assert ctx.kb.ingest_calls == [{"component_code": "123456789012", "file_name": "b.pdf"}]
    assert "1.2 V" in result["messages"][-1].content


async def test_ingestion_polls_in_native_graph_and_checkpoints_each_poll() -> None:
    ctx = runtime(status_sequence=[DocumentLifecycleStatus.PARSING, DocumentLifecycleStatus.READY])
    ctx = context_for(ctx.kb, ctx.llm, make_settings(agent_ingestion_poll_interval_seconds=0.01))
    graph = build_agent_graph(chat=True, runtime_context=ctx, checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": "ingestion"}}
    updates = [
        item
        async for item in graph.astream(
            question(document_id="doc-1"), config, stream_mode="updates"
        )
    ]
    assert sum("ensure_ready" in item for item in updates) == 2
    assert "wait_ingestion" in {key for item in updates for key in item}
    assert "1.2 V" in updates[-1]["render_answer"]["messages"][0].content


async def test_cancel_stops_polling_and_ingestion_deadline_returns_refusal() -> None:
    ctx = runtime(status_sequence=[DocumentLifecycleStatus.PARSING])
    ctx = context_for(ctx.kb, ctx.llm, make_settings(agent_ingestion_poll_interval_seconds=0.02))
    graph = build_agent_graph(chat=True, runtime_context=ctx)
    task = asyncio.create_task(graph.ainvoke(question(document_id="doc-1")))
    for _ in range(100):
        if ctx.kb.calls.get("get_ingestion_status", 0):
            break
        await asyncio.sleep(0.005)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    calls = ctx.kb.calls["get_ingestion_status"]
    await asyncio.sleep(0.05)
    assert ctx.kb.calls["get_ingestion_status"] == calls
    timed = context_for(
        ctx.kb,
        ctx.llm,
        make_settings(
            agent_ingestion_poll_interval_seconds=0.02, agent_ingestion_timeout_seconds=0.01
        ),
    )
    result = await build_agent_graph(chat=True, runtime_context=timed).ainvoke(
        question(document_id="doc-1")
    )
    assert "入库超时" in result["messages"][-1].content


async def test_auth_is_loaded_only_for_srm_and_never_checkpointed() -> None:
    ctx = runtime(candidates=[candidate("manual.pdf", ingestible=True)])
    auth = MCPAuthHeaders(coclaw_empno="12345", coclaw_token=SecretStr(TOKEN))
    loaded = []

    async def load_auth():
        loaded.append(True)
        return auth

    ctx = chat.AgentRuntimeContext(
        kb=ctx.kb, llm=ctx.llm, settings=ctx.settings, auth_loader=load_auth
    )
    saver = InMemorySaver()
    graph = build_agent_graph(chat=True, runtime_context=ctx, checkpointer=saver)
    config = {"configurable": {"thread_id": "credentials"}}
    result = await graph.ainvoke(question(component_code="123456789012"), config)
    assert len(loaded) == 2
    assert any(headers and headers["coclaw-token"] == TOKEN for headers in ctx.kb.auth_headers_seen)
    assert TOKEN not in str((await graph.aget_state(config)).values)
    assert TOKEN not in str(result)


async def test_first_plain_question_returns_guidance_and_legacy_routes_are_removed() -> None:
    graph = build_agent_graph(chat=True)
    result = await graph.ainvoke({"messages": [HumanMessage(content="供电电压是多少？")]})
    assert "document_id" in result["messages"][-1].content
    app = create_app(make_settings(mineru_url=None))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app), base_url="http://test"
    ) as client:
        assert (await client.post("/v1/agent/runs", json={})).status_code == 404
        assert (await client.get("/v1/agent/runs/old-run/events")).status_code == 404


async def test_server_factory_keeps_dependencies_out_of_schema_and_builds_execution_graph(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ctx = runtime()
    calls = []

    def create_runtime(_settings):
        calls.append(True)
        return ctx

    monkeypatch.setattr(chat, "create_runtime", create_runtime)
    monkeypatch.setattr(chat, "get_settings", lambda: ctx.settings)
    readonly = await chat.create_graph(SimpleNamespace(execution_runtime=None))
    assert not calls
    graph = await chat.create_graph(SimpleNamespace(execution_runtime=True))
    assert len(calls) == 1
    assert set(readonly.get_graph().nodes) == set(graph.get_graph().nodes)
    schema = graph.get_input_jsonschema()
    assert "auth" not in schema["properties"]
    result = await graph.ainvoke(question(document_id="doc-1"))
    assert "1.2 V" in result["messages"][-1].content
