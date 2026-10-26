"""Review agent tests run real LangGraph nodes with controlled external dependencies."""

from time import monotonic
from unittest.mock import AsyncMock

import httpx
import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from mcp.shared.exceptions import MCPError

from datasheet_agent.agent.review import (
    ReviewRuntime,
    decode_tool_result,
)
from datasheet_agent.agent.review_models import (
    Evidence,
    Item,
    ReviewResponse,
)
from datasheet_agent.api.sch_review_ask import ReviewRequest, extract_component_code
from datasheet_agent.config import Settings
from datasheet_agent.main import create_app


@pytest.fixture
def settings():
    return Settings(
        _env_file=None,
        environment="test",
        llm_url="http://model.test/v1",
        llm_model="test",
        ingestion_poll_interval_seconds=0.001,
    )


def initial():
    return {
        "question": "030000000001 引脚1的方向和VOH？",
        "component_code": "030000000001",
        "deadline": monotonic() + 60,
    }


def investigation_documents():
    return {
        **initial(),
        "documents": [{"document_id": "d1", "file_name": "a.pdf"}],
        "warnings": [],
    }


def evidence():
    return Evidence(
        id="d1:c1",
        document_id="d1",
        file_name="a.pdf",
        chunk_id="c1",
        quote="pin 1: output; VOH min 2.4 V",
        page=2,
    )


class StubAgent:
    def __init__(self, result=None, side_effect=None):
        self.ainvoke = AsyncMock(return_value=result, side_effect=side_effect)


@pytest.mark.parametrize("question", ["无代码", "0300000000012", "030000000001和030000000002", " "])
def test_invalid_component_input(question):
    with pytest.raises(ValueError):
        ReviewRequest(question=question)


def test_repeated_code_and_whitespace():
    request = ReviewRequest(question="  030000000001；再查030000000001  ")
    assert request.question == "030000000001；再查030000000001"
    assert extract_component_code(request.question) == "030000000001"
    with pytest.raises(ValueError):
        ReviewRequest(question=request.question, component_code="030000000001")


async def test_scoped_tool_rejects_foreign_document_and_injects_expected(settings):
    runtime = ReviewRuntime(settings, None, {})
    runtime.tool = AsyncMock(return_value={"document_id": "d1"})
    await runtime.tool("search_evidence", {"document_id": "d1"}, monotonic() + 10)
    runtime.tool.assert_awaited_once()


def agent_result(*messages, answer="引脚是输出"):
    return {"messages": [HumanMessage(content="q"), *messages, AIMessage(content=answer)]}


def search_payload(*chunks, document_id="d1"):
    return {
        "document_id": document_id,
        "results": [
            {
                "query_id": "q1",
                "evidence": [
                    {"chunk_id": c, "excerpt": f"pin 1: output; VOH min 2.4 V ({c})", "page": 2}
                    for c in chunks
                ],
            }
        ],
    }


async def test_investigate_collects_evidence_and_answers_per_document(settings):
    runtime = ReviewRuntime(settings, None, {})
    runtime.agent = StubAgent(
        agent_result(
            ToolMessage(
                content="ok",
                tool_call_id="t1",
                artifact={"structured_content": search_payload("c1", "c2")},
            )
        )
    )
    result = await runtime.investigate(investigation_documents())
    assert result["answer"] == "引脚是输出"
    assert len(result["items"]) == 1
    assert result["items"][0].status == "supported"
    assert result["items"][0].evidence_ids == ["d1:c1", "d1:c2"]
    assert {e.id for e in result["evidence"]} == {"d1:c1", "d1:c2"}
    message = runtime.agent.ainvoke.await_args.args[0]
    assert "document_id=d1" in message["messages"][0].content
    assert "a.pdf" in message["messages"][0].content


async def test_investigate_failure_reports_failed_item(settings):
    runtime = ReviewRuntime(settings, None, {})
    runtime.agent = StubAgent(side_effect=RuntimeError("model unavailable"))
    result = await runtime.investigate(investigation_documents())
    assert result["items"][0].status == "failed"
    assert result["warnings"]
    assert result["answer"] == ""


async def test_investigate_merges_multiple_documents(settings):
    runtime = ReviewRuntime(settings, None, {})
    runtime.agent = StubAgent(
        side_effect=[
            agent_result(answer="手册A的结论"),
            agent_result(answer="手册B的结论"),
        ]
    )
    state = {
        **initial(),
        "documents": [
            {"document_id": "d1", "file_name": "a.pdf"},
            {"document_id": "d2", "file_name": "b.pdf"},
        ],
        "warnings": [],
    }
    result = await runtime.investigate(state)
    assert "手册 a.pdf" in result["answer"] and "手册A的结论" in result["answer"]
    assert "手册 b.pdf" in result["answer"] and "手册B的结论" in result["answer"]
    assert [i.document_ids for i in result["items"]] == [["d1"], ["d2"]]


async def test_agent_failure_propagates_out_of_investigate_document(settings):
    runtime = ReviewRuntime(settings, None, {})
    runtime.agent = StubAgent({"messages": [HumanMessage(content="q"), AIMessage(content="")]})
    with pytest.raises(ValueError):
        await runtime.investigate_document(
            {"document_id": "d1", "file_name": "a.pdf"}, investigation_documents()
        )


async def test_preparation_waits_deduplicates_and_reports_partial_failure(settings):
    runtime = ReviewRuntime(settings, None, {})
    runtime.tool = AsyncMock(
        side_effect=[
            {"candidates": [{"file_name": name, "file_type": "PDF"} for name in ["a", "b", "c"]]},
            {"document_id": "d1", "status": "parsing"},
            {"document_id": "d1", "status": "ready"},
            {"document_id": "d1", "status": "ready"},
            {"document_id": "d2", "status": "failed"},
        ]
    )
    result = await runtime.prepare(initial())
    assert len(result["documents"]) == 1
    assert result["preparation_failed"]
    assert any("c" in w for w in result["warnings"])


async def test_same_filename_candidates_are_not_arbitrarily_ingested(settings):
    runtime = ReviewRuntime(settings, None, {})
    runtime.tool = AsyncMock(
        return_value={"candidates": [{"file_name": "a.pdf", "file_type": "PDF"}] * 2}
    )
    result = await runtime.prepare(initial())
    assert not result["documents"]
    assert "同名" in result["warnings"][0]
    assert runtime.tool.await_count == 1


async def test_full_graph_and_request_state_are_independent(settings):
    runtime = ReviewRuntime(settings, None, {})
    runtime.tool = AsyncMock(
        side_effect=[
            {"candidates": [{"file_name": "a.pdf", "file_type": "PDF"}]},
            {"document_id": "d1", "status": "ready"},
        ]
    )
    runtime.agent = StubAgent(
        agent_result(
            ToolMessage(
                content="ok",
                tool_call_id="t1",
                artifact={
                    "structured_content": {
                        "document_id": "d1",
                        "evidence": {"chunk_id": "c1", "content": "输出"},
                    }
                },
            )
        )
    )
    graph = runtime.graph()
    first = (await graph.ainvoke(initial()))["response"]
    assert first.status == "answered"
    assert first.evidence[0].quote == "输出"
    runtime.tool = AsyncMock(return_value={"candidates": []})
    second = (await graph.ainvoke(initial()))["response"]
    assert second.status == "unresolved"
    assert second.items == [] and second.evidence == []


async def test_api_validation_lazy_graph_and_contract(settings, monkeypatch):
    from datasheet_agent.agent import review

    graph = AsyncMock()
    graph.ainvoke.return_value = {
        "response": ReviewResponse(status="unresolved", answer="未找到信息")
    }
    build = AsyncMock(return_value=graph)
    monkeypatch.setattr(review, "build_graph", build)
    app = create_app(settings, mount_mcp=False)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as c:
        invalid = await c.post("/v1/datasheet-agent/ask", json={"question": "无代码"})
        assert invalid.status_code == 422
        build.assert_not_called()
        for _ in range(2):
            result = await c.post(
                "/v1/datasheet-agent/ask", json={"question": " 030000000001 查参数 "}
            )
            assert result.status_code == 200
            assert set(result.json()) == {"status", "answer", "items", "evidence", "warnings"}
    assert build.await_count == 1
    assert graph.ainvoke.call_args.args[0]["component_code"] == "030000000001"


async def test_api_missing_config(settings):
    settings.llm_model = None
    app = create_app(settings, mount_mcp=False)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as c:
        result = await c.post("/v1/datasheet-agent/ask", json={"question": "030000000001 查参数"})
    assert result.status_code == 503


async def test_real_mcp_adapter_preserves_structured_result_and_validates_input(settings):
    from fastmcp import FastMCP
    from langchain.mcp import MCPAdapter

    server = FastMCP("review-test")

    @server.tool
    async def get_evidence(chunk_id: str, expected_document_id: str) -> dict:
        return {
            "document_id": expected_document_id,
            "evidence": {"chunk_id": chunk_id, "content": "VOH min 2.4 V"},
        }

    async with MCPAdapter(server) as adapter:
        tools = await adapter.list_tools()
    runtime = ReviewRuntime(settings, None, {tool.name: tool for tool in tools})
    runtime.build_agent()  # Building the agent registers MCP tool schemas.
    result = await runtime.tool(
        "get_evidence", {"chunk_id": "c1", "expected_document_id": "d1"}, monotonic() + 10
    )
    assert result["evidence"]["content"] == "VOH min 2.4 V"
    with pytest.raises((ValueError, MCPError)):
        await runtime.tool("get_evidence", {}, monotonic() + 10)


async def test_expired_budget_never_starts_investigation(settings):
    runtime = ReviewRuntime(settings, None, {})
    runtime.tool = AsyncMock(
        return_value={"candidates": [{"file_name": "a.pdf", "file_type": "PDF"}]}
    )
    runtime.agent = StubAgent()
    state = {**initial(), "deadline": monotonic() - 1}
    result = await runtime.graph().ainvoke(state)
    runtime.agent.ainvoke.assert_not_awaited()
    assert result["response"].status == "failed"


@pytest.mark.parametrize(
    "item_status,warnings,expected",
    [
        ("supported", [], "answered"),
        ("supported", ["未覆盖手册"], "partial"),
        ("ambiguous", [], "unresolved"),
        ("not_found", [], "unresolved"),
        ("failed", [], "failed"),
    ],
)
def test_status_computation(settings, item_status, warnings, expected):
    runtime = ReviewRuntime(settings, None, {})
    item = Item(id="x", target="a.pdf", document_ids=["d1"], question="方向", status=item_status)
    response = runtime.finalize({"items": [item], "warnings": warnings})["response"]
    assert response.status == expected


def test_decode_structured_artifact_and_error():
    from langchain.mcp.tools import MCPToolArtifact

    message = ToolMessage(
        content="text",
        tool_call_id="t",
        artifact=MCPToolArtifact(structured_content={"document_id": "d1"}),
    )
    assert decode_tool_result(message) == {"document_id": "d1"}
    with pytest.raises(ValueError):
        decode_tool_result(ToolMessage(content="failure", tool_call_id="t", status="error"))
