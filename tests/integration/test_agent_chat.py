"""Exercise the chat graph against the runs API and its wait/cancel protocol."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from langchain_core.messages import HumanMessage
from langgraph.checkpoint.memory import InMemorySaver

from datasheet_agent.agent.chat import build_chat_graph
from tests.integration.test_agent_api import FakeLLM, agent_app


async def test_chat_uses_real_agent_and_reuses_document(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with agent_app(tmp_path / "agent.sqlite3") as (app, manager, _kb):
        graph = build_chat_graph(
            api_url="http://test",
            transport=httpx.ASGITransport(app=app),
            checkpointer=InMemorySaver(),
        )
        config = {"configurable": {"thread_id": "chat-real"}}
        first = await graph.ainvoke(
            {
                "messages": [
                    HumanMessage(
                        content=json.dumps(
                            {"document_id": "doc-1", "question": "VIH 最小值是多少？"}
                        )
                    )
                ]
            },
            config,
        )
        assert "2.0" in first["messages"][-1].content
        assert first["selector"] == {"document_id": "doc-1"}
        monkeypatch.setattr(manager, "_llm", FakeLLM())
        second = await graph.ainvoke(
            {
                "messages": [
                    HumanMessage(content=[{"type": "text", "text": "再确认一下 VIH 最小值"}])
                ]
            },
            config,
        )
        assert len(second["messages"]) == 4
        assert "2.0" in second["messages"][-1].content
        assert second["run_id"] is None


async def test_plain_first_question_returns_guidance_without_creating_run() -> None:
    def unexpected(request: httpx.Request) -> httpx.Response:
        raise AssertionError(f"unexpected request: {request.url}")

    graph = build_chat_graph(api_url="http://test", transport=httpx.MockTransport(unexpected))
    result = await graph.ainvoke({"messages": [HumanMessage(content="供电电压是多少？")]})
    assert "document_id" in result["messages"][-1].content
    assert result["run_id"] is None


async def test_candidate_reply_resumes_same_run_and_partial_answer_finishes() -> None:
    requests: list[tuple[str, str, Any]] = []
    resumed = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal resumed
        body = json.loads(request.content) if request.content else None
        requests.append((request.method, request.url.path, body))
        if request.method == "POST":
            if request.url.path.endswith("/messages"):
                resumed = True
            return httpx.Response(202, json={"run_id": "run-1"})
        if resumed:
            return httpx.Response(
                200,
                json={
                    "status": "partial",
                    "answer": {"markdown": "部分答案"},
                    "document": {"document_id": "doc-1"},
                },
            )
        return httpx.Response(
            200,
            json={
                "status": "waiting_user",
                "interrupt": {
                    "message": "请选择手册",
                    "candidates": [{"file_name": "a.pdf"}, {"file_name": "b.pdf"}],
                },
            },
        )

    graph = build_chat_graph(
        api_url="http://test",
        transport=httpx.MockTransport(handler),
        checkpointer=InMemorySaver(),
    )
    config = {"configurable": {"thread_id": "selection"}}
    waiting = await graph.ainvoke(
        {
            "messages": [
                HumanMessage(
                    content=json.dumps(
                        {"component_code": "123456789012", "question": "供电电压是多少？"}
                    )
                )
            ]
        },
        config,
    )
    assert waiting["waiting_user"] is True
    assert "a.pdf" in waiting["messages"][-1].content
    result = await graph.ainvoke({"messages": [HumanMessage(content="b.pdf")]}, config)
    assert result["messages"][-1].content == "部分答案"
    assert ("POST", "/v1/agent/runs/run-1/messages", {"message": "b.pdf"}) in requests
    assert sum(path == "/v1/agent/runs" for _, path, _ in requests) == 1


async def test_stop_cancels_underlying_run() -> None:
    polling = asyncio.Event()
    cancelled = asyncio.Event()

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/cancel"):
            cancelled.set()
            return httpx.Response(202, json={})
        if request.method == "POST":
            return httpx.Response(202, json={"run_id": "run-1"})
        polling.set()
        return httpx.Response(200, json={"status": "waiting_ingestion"})

    graph = build_chat_graph(api_url="http://test", transport=httpx.MockTransport(handler))
    task = asyncio.create_task(
        graph.ainvoke(
            {
                "messages": [
                    HumanMessage(
                        content=json.dumps({"document_id": "doc-1", "question": "供电电压是多少？"})
                    )
                ]
            }
        )
    )
    await asyncio.wait_for(polling.wait(), timeout=3)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert cancelled.is_set()
