from typing import Any

import pytest
from fastmcp import FastMCP
from langchain.mcp import MCPAdapter
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, HumanMessage

from datasheet_agent.agent import chat
from datasheet_agent.config import Settings


class ToolModel(FakeMessagesListChatModel):
    def bind_tools(self, tools: Any, **kwargs: Any) -> Any:
        return self


def response(name, args, key):
    return AIMessage(
        content="", tool_calls=[{"name": name, "args": args, "id": key, "type": "tool_call"}]
    )


def field(key, chunk, value):
    return {
        "field_id": key,
        "question": key,
        "status": "supported",
        "fact": value,
        "conclusion": "",
        "conditions": [],
        "chunk_ids": [chunk],
    }


@pytest.fixture
def server():
    mcp = FastMCP("field-test")
    calls = []

    @mcp.tool
    def search_evidence(document_id: str, queries: list[dict]) -> dict:
        calls.append(("search", document_id))
        return {
            "document_id": document_id,
            "results": [
                {
                    "evidence": [
                        {"chunk_id": "chunk-vil", "excerpt": "VIL Max0.3VCC"},
                        {"chunk_id": "chunk-vol", "excerpt": "VOL Max0.4V"},
                    ]
                }
            ],
        }

    @mcp.tool
    def get_evidence(chunk_id: str, expected_document_id: str = "") -> dict:
        calls.append((chunk_id, expected_document_id))
        return {
            "document_id": expected_document_id,
            "evidence": {
                "chunk_id": chunk_id,
                "content": "VIL Max0.3VCC；VOL Max0.4V",
                "page": 5,
            },
        }

    return mcp, calls


async def build(monkeypatch, server, responses, **options):
    mcp, calls = server
    model = ToolModel(responses=responses)
    monkeypatch.setattr(chat, "MCPAdapter", lambda _: MCPAdapter(mcp))
    monkeypatch.setattr(chat, "init_chat_model", lambda **_: model)
    settings = Settings(
        _env_file=None,
        llm_url="http://model.test/v1",
        llm_model="test",
        field_workflow_enabled=True,
        **options,
    )
    return await chat.build_graph(settings), calls


def plan_response():
    return response(
        "QuestionPlan",
        {
            "fields": [
                {"id": "vil", "question": "VIL最大值"},
                {"id": "vol", "question": "VOL最大值"},
            ],
            "scope_notes": [],
        },
        "plan",
    )


async def test_graph_hydrates_seen_ids_repairs_only_missing_and_keeps_trace(monkeypatch, server):
    graph, calls = await build(
        monkeypatch,
        server,
        [
            plan_response(),
            response(
                "search_evidence",
                {"document_id": "doc-1", "queries": [{"query": "VIL VOL"}]},
                "search",
            ),
            response(
                "FieldAssessment", {"items": [field("vil", "chunk-vil", "0.3VCC")]}, "partial"
            ),
            response("FieldAssessment", {"items": [field("vol", "chunk-vol", "0.4V")]}, "repair"),
        ],
    )
    result = await graph.ainvoke(
        {"messages": [HumanMessage(content="document_id=doc-1，VIL和VOL最大值？")]}
    )
    trace = result["field_trace"]
    assert trace["repair_used"] and trace["supported_fields"] == 2
    assert [r["field_id"] for r in trace["results"]] == ["vil", "vol"]
    assert result["messages"][-1].text.count("[chunk-vil]") == 1
    assert "[chunk-vol]" in result["messages"][-1].text
    assert calls == [("search", "doc-1"), ("chunk-vil", "doc-1"), ("chunk-vol", "doc-1")]
    assert trace["budget"]["tool_calls"] == 3


async def test_scope_blocks_foreign_document_before_execution(monkeypatch, server):
    graph, calls = await build(
        monkeypatch,
        server,
        [
            plan_response(),
            response("search_evidence", {"document_id": "foreign", "queries": []}, "foreign"),
            response("search_evidence", {"document_id": "doc-1", "queries": []}, "own"),
            response(
                "FieldAssessment",
                {"items": [field("vil", "chunk-vil", "0.3VCC"), field("vol", "chunk-vol", "0.4V")]},
                "done",
            ),
        ],
    )
    result = await graph.ainvoke(
        {"messages": [HumanMessage(content="document_id=doc-1 VIL和VOL？")]}
    )
    assert all(doc == "doc-1" for _, doc in calls)
    assert result["field_trace"]["supported_fields"] == 2
    assert any(getattr(m, "status", None) == "error" for m in result["messages"])


async def test_no_explicit_single_document_uses_original_chat(monkeypatch, server):
    graph, calls = await build(monkeypatch, server, [AIMessage(content="请先选择手册。")])
    result = await graph.ainvoke({"messages": [HumanMessage(content="请先帮我选择器件手册")]})
    assert result["messages"][-1].text == "请先选择手册。"
    assert result["field_trace"]["route"] == "original_chat"
    assert not calls


async def test_unknown_citation_is_never_hydrated_or_rendered(monkeypatch, server):
    bad = response("FieldAssessment", {"items": [field("vil", "chunk-forged", "0V")]}, "bad")
    graph, calls = await build(monkeypatch, server, [plan_response(), bad, bad])
    result = await graph.ainvoke({"messages": [HumanMessage(content="document_id=doc-1 VIL VOL?")]})
    assert not calls
    assert result["field_trace"]["status"] == "failed"
    assert "chunk-forged" not in result["messages"][-1].text


async def test_tool_budget_stops_repair_and_does_not_fake_supported(monkeypatch, server):
    graph, calls = await build(
        monkeypatch,
        server,
        [
            plan_response(),
            response("search_evidence", {"document_id": "doc-1", "queries": []}, "search"),
            response("FieldAssessment", {"items": [field("vil", "chunk-vil", "0.3VCC")]}, "done"),
        ],
        field_workflow_max_tool_calls=1,
    )
    result = await graph.ainvoke({"messages": [HumanMessage(content="document_id=doc-1 VIL VOL?")]})
    assert calls == [("search", "doc-1")]
    assert not result["field_trace"]["repair_used"]
    assert result["field_trace"]["supported_fields"] == 0
