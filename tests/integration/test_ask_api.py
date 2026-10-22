"""The ask endpoint uses the chat graph, without the old RAG answer pipeline."""

import asyncio

import httpx
import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from datasheet_agent.agent import chat
from datasheet_agent.config import Settings
from datasheet_agent.main import create_app


def app_for_test(**settings):
    app = create_app(
        Settings(
            _env_file=None,
            environment="test",
            mineru_url=None,
            elasticsearch_url=None,
            embedding_url=None,
            llm_url="http://model.test/v1",
            llm_model="test-model",
            **settings,
        )
    )
    return app


class Graph:
    def __init__(self, final=None):
        self.calls = []
        self.final = final or AIMessage(
            content="<think>private reasoning</think>最终回答：1.2 V（第3页）。"
        )

    async def ainvoke(self, state):
        self.calls.append(state)
        return {
            "messages": [
                *state["messages"],
                ToolMessage(content="internal tool output", tool_call_id="call-1"),
                self.final,
            ]
        }


async def test_ask_lazily_reuses_graph_and_keeps_questions_independent(monkeypatch):
    app = app_for_test()
    graph = Graph()
    builds = []

    async def build(settings):
        builds.append(settings)
        await asyncio.sleep(0)
        return graph

    monkeypatch.setattr(chat, "build_graph", build)
    assert builds == []
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as c:
        results = await asyncio.gather(
            *[
                c.post("/v1/ask", json={"question": f"{doc}：{question}"})
                for doc, question in [
                    ("document_id=doc-a", "VIH最小值？"),
                    ("TPS5430", "最大电压？"),
                ]
            ]
        )
    assert builds == [app.state.settings]
    assert [r.status_code for r in results] == [200, 200]
    assert results[0].json() == {"answer": "最终回答：1.2 V（第3页）。"}
    assert results[1].json() == results[0].json()
    for call, question in zip(
        graph.calls, ["document_id=doc-a：VIH最小值？", "TPS5430：最大电压？"], strict=True
    ):
        assert len(call["messages"]) == 1
        assert isinstance(call["messages"][0], HumanMessage)
        assert call["messages"][0].content == question


async def test_ask_reports_missing_model_config():
    app = app_for_test()
    app.state.settings = Settings(_env_file=None, llm_url=None, llm_model=None)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as c:
        r = await c.post("/v1/ask", json={"question": "voltage?"})
    assert r.status_code == 503
    assert r.json()["error"]["code"] == "configuration_error"


@pytest.mark.parametrize(
    "final",
    [
        AIMessage(content=""),
        AIMessage(content="<think>reasoning only</think>"),
        AIMessage(content="", tool_calls=[{"name": "search_evidence", "args": {}, "id": "c"}]),
        ToolMessage(content="not a final answer", tool_call_id="c"),
    ],
)
async def test_ask_rejects_missing_final_answer(monkeypatch, final):
    async def build(settings):
        graph = Graph()
        graph.final = final
        return graph

    monkeypatch.setattr(chat, "build_graph", build)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app_for_test()), base_url="http://test"
    ) as c:
        r = await c.post("/v1/ask", json={"question": "voltage?"})
    assert r.status_code == 502
    assert r.json()["error"]["code"] == "dependency_unavailable"


async def test_ask_reports_initialization_failure_and_allows_retry(monkeypatch):
    calls = []

    async def build(settings):
        calls.append(settings)
        if len(calls) == 1:
            raise RuntimeError("secret upstream detail")
        return Graph()

    monkeypatch.setattr(chat, "build_graph", build)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app_for_test()), base_url="http://test"
    ) as c:
        first = await c.post("/v1/ask", json={"question": "voltage?"})
        second = await c.post("/v1/ask", json={"question": "voltage?"})
    assert first.status_code == 502 and "secret" not in first.text
    assert second.status_code == 200


async def test_ask_preserves_text_blocks_and_omits_reasoning(monkeypatch):
    async def build(settings):
        return Graph(
            AIMessage(
                content=[
                    {"type": "reasoning", "reasoning": "private reasoning"},
                    {"type": "text", "text": "最终回答来自 Agent。"},
                ]
            )
        )

    monkeypatch.setattr(chat, "build_graph", build)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app_for_test()), base_url="http://test"
    ) as c:
        r = await c.post("/v1/ask", json={"question": "voltage?"})
    assert r.status_code == 200
    assert r.json()["answer"] == "最终回答来自 Agent。"
