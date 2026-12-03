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
    DocumentAssessment,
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


def runtime_with_evidence(settings):
    from langchain_core.tools import StructuredTool

    async def get_evidence(chunk_id: str, expected_document_id: str) -> dict:
        return {
            "document_id": expected_document_id,
            "evidence": {
                "chunk_id": chunk_id,
                "content": "原始完整正文\n" * 300,
                "page": 2,
                "section_title": "Electrical characteristics",
            },
        }

    tool = StructuredTool.from_function(coroutine=get_evidence, description="完整原文")
    return ReviewRuntime(settings, None, {"get_evidence": tool})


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
    runtime = runtime_with_evidence(settings)
    runtime.tool = AsyncMock(return_value={"document_id": "d1"})
    await runtime.tool("search_evidence", {"document_id": "d1"}, monotonic() + 10)
    runtime.tool.assert_awaited_once()


def finding(*, question="引脚方向", status="supported", fact="引脚是输出", chunk_ids=None):
    return {
        "question": question,
        "status": status,
        "fact": fact,
        "conclusion": "",
        "conditions": [],
        "chunk_ids": ["c1"] if chunk_ids is None else chunk_ids,
    }


def agent_result(*messages, answer="引脚是输出", findings=None):
    return {
        "messages": [HumanMessage(content="q"), *messages, AIMessage(content=answer)],
        "structured_response": DocumentAssessment.model_validate(
            {"items": [finding(fact=answer)] if findings is None else findings}
        ),
    }


def search_message(*chunks, document_id="d1"):
    return ToolMessage(
        content="ok",
        tool_call_id="t1",
        artifact={"structured_content": search_payload(*chunks, document_id=document_id)},
    )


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
    runtime = runtime_with_evidence(settings)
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
    assert result["answer"] == "引脚方向：引脚是输出"
    assert len(result["items"]) == 1
    assert result["items"][0].status == "supported"
    assert result["items"][0].evidence_ids == ["d1:c1"]
    assert {e.id for e in result["evidence"]} == {"d1:c1"}
    message = runtime.agent.ainvoke.await_args.args[0]
    assert "document_id=d1" in message["messages"][0].content
    assert "a.pdf" in message["messages"][0].content


async def test_investigate_failure_reports_failed_item(settings):
    runtime = runtime_with_evidence(settings)
    runtime.agent = StubAgent(side_effect=RuntimeError("model unavailable"))
    result = await runtime.investigate(investigation_documents())
    assert result["items"][0].status == "failed"
    assert result["warnings"]
    assert "查证失败" in result["answer"]
    assert result["items"][0].conclusion == "查证失败"
    assert "model unavailable" not in result["answer"]


@pytest.mark.parametrize("failure", [RuntimeError("upstream private detail"), TimeoutError()])
@pytest.mark.parametrize("synthesis_fails", [True, False])
async def test_full_graph_renders_every_document_when_investigation_fails(
    settings, monkeypatch, caplog, failure, synthesis_fails
):
    from datasheet_agent.agent import review

    runtime = runtime_with_evidence(settings)
    documents = [
        {
            "document_id": f"d{i}",
            "file_name": f"{i}.pdf",
            "sources": [{"brand_style": f"MODEL-{i}"}],
        }
        for i in range(1, 4)
    ]
    runtime.prepare = AsyncMock(
        return_value={"documents": documents, "warnings": [], "preparation_failed": False}
    )
    if synthesis_fails:
        runtime.agent = StubAgent(
            side_effect=[
                agent_result(search_message("c1"), answer="第一册已证实"),
                failure,
                agent_result(search_message("c1", document_id="d3"), answer="第三册已证实"),
            ]
        )
        monkeypatch.setattr(
            review,
            "create_agent",
            lambda **kwargs: StubAgent(side_effect=RuntimeError("synthesis")),
        )
    else:
        # 全部查证失败时主图直接使用程序生成的答案，不再调用合成模型。
        runtime.agent = StubAgent(side_effect=failure)
        monkeypatch.setattr(
            review, "create_agent", lambda **kwargs: pytest.fail("unexpected model")
        )
    response = (await runtime.graph().ainvoke(initial()))["response"]
    assert [item.document_ids for item in response.items] == [["d1"], ["d2"], ["d3"]]
    positions = [response.answer.index(f"MODEL-{i}") for i in range(1, 4)]
    assert positions == sorted(positions)
    reason = "查证超时" if isinstance(failure, TimeoutError) else "查证失败"
    assert reason in response.answer
    assert response.items[1].status == "failed"
    assert response.items[1].conclusion == reason
    assert "upstream private detail" not in response.answer
    errors = [
        record for record in caplog.records if getattr(record, "stage", None) == "investigate"
    ]
    assert len(errors) == (1 if synthesis_fails else 3)
    assert all(record.error_type == type(failure).__name__ for record in errors)
    assert all(record.duration_ms >= 0 and record.document_id for record in errors)
    if synthesis_fails:
        assert response.status == "partial"
        assert "第一册已证实" in response.answer and "第三册已证实" in response.answer
        assert {entry.id for entry in response.evidence} == {"d1:c1", "d3:c1"}
    else:
        assert response.status == "failed"
        assert response.evidence == []


async def test_investigate_merges_multiple_documents(settings):
    runtime = runtime_with_evidence(settings)
    runtime.agent = StubAgent(
        side_effect=[
            agent_result(search_message("c1"), answer="手册A的结论"),
            agent_result(search_message("c1", document_id="d2"), answer="手册B的结论"),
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
    runtime = runtime_with_evidence(settings)
    runtime.agent = StubAgent({"messages": [HumanMessage(content="q"), AIMessage(content="")]})
    with pytest.raises(ValueError):
        await runtime.investigate_document(
            {"document_id": "d1", "file_name": "a.pdf"}, investigation_documents()
        )


async def test_preparation_waits_deduplicates_and_reports_partial_failure(settings):
    runtime = runtime_with_evidence(settings)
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
    runtime = runtime_with_evidence(settings)
    runtime.tool = AsyncMock(
        return_value={"candidates": [{"file_name": "a.pdf", "file_type": "PDF"}] * 2}
    )
    result = await runtime.prepare(initial())
    assert not result["documents"]
    assert "同名" in result["warnings"][0]
    assert runtime.tool.await_count == 1


async def test_full_graph_and_request_state_are_independent(settings):
    runtime = runtime_with_evidence(settings)
    runtime.tool = AsyncMock(
        side_effect=[
            {"candidates": [{"file_name": "a.pdf", "file_type": "PDF"}]},
            {"document_id": "d1", "status": "ready"},
            {"document_id": "d1", "evidence": {"chunk_id": "c1", "content": "输出"}},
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


async def test_review_builder_uses_configured_model_options(settings, monkeypatch):
    from datasheet_agent.agent import review

    class Adapter:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def list_tools(self):
            return []

    captured = {}

    def init_model(**kwargs):
        captured.update(kwargs)
        return None

    settings.llm_model = "deepseek-flash"
    settings.llm_extra_body = {"thinking": {"type": "disabled"}}
    monkeypatch.setattr(review, "MCPAdapter", lambda target: Adapter())
    monkeypatch.setattr(review, "init_chat_model", init_model)
    await review.build_graph(settings)
    assert captured["model"] == "deepseek-flash"
    assert captured["extra_body"] == {"thinking": {"type": "disabled"}}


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
    runtime = runtime_with_evidence(settings)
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
        ("not_applicable", [], "answered"),
        ("failed", [], "failed"),
    ],
)
def test_status_computation(settings, item_status, warnings, expected):
    runtime = runtime_with_evidence(settings)
    item = Item(
        id="x",
        target="a.pdf",
        document_ids=["d1"],
        question="方向",
        status=item_status,
        fact="引脚为输出" if item_status == "supported" else "",
        evidence_ids=["d1:c1"] if item_status == "supported" else [],
    )
    response = runtime.finalize({"items": [item], "warnings": warnings, "evidence": [evidence()]})[
        "response"
    ]
    assert response.status == expected


@pytest.mark.parametrize("status", ["not_found", "ambiguous", "not_applicable", "failed"])
async def test_non_supported_findings_keep_status_without_claiming_evidence(settings, status):
    runtime = runtime_with_evidence(settings)
    runtime.agent = StubAgent(
        agent_result(
            search_message("c1", "c2"),
            findings=[finding(status=status, fact="", chunk_ids=[])],
        )
    )
    result = await runtime.investigate(investigation_documents())
    response = runtime.finalize(result)["response"]
    assert response.items[0].status == status
    assert response.evidence == []
    assert (
        response.status
        == {
            "not_found": "unresolved",
            "ambiguous": "unresolved",
            "not_applicable": "answered",
            "failed": "failed",
        }[status]
    )


@pytest.mark.parametrize("other_status", ["not_found", "ambiguous", "failed"])
async def test_mixed_findings_are_partial_and_retain_each_question(settings, other_status):
    runtime = runtime_with_evidence(settings)
    runtime.agent = StubAgent(
        agent_result(
            search_message("c1", "c2"),
            findings=[
                finding(),
                finding(question="VOH", status=other_status, fact="", chunk_ids=[]),
            ],
        )
    )
    result = await runtime.investigate(investigation_documents())
    response = runtime.finalize(result)["response"]
    assert response.status == "partial"
    assert [i.question for i in response.items] == ["引脚方向", "VOH"]
    assert [i.status for i in response.items] == ["supported", other_status]
    assert len({i.id for i in response.items}) == 2
    assert "VOH" in response.answer
    assert [e.chunk_id for e in response.evidence] == ["c1"]


@pytest.mark.parametrize("bad_refs", [[], ["unknown"], ["c1", "unknown"], ["d2:c1"]])
async def test_invalid_citation_fails_only_affected_finding(settings, bad_refs):
    runtime = runtime_with_evidence(settings)
    runtime.agent = StubAgent(
        agent_result(
            search_message("c1", "c2"),
            findings=[finding(), finding(question="VOH", fact="VOH=5V", chunk_ids=bad_refs)],
        )
    )
    result = await runtime.investigate(investigation_documents())
    response = runtime.finalize(result)["response"]
    assert response.status == "partial"
    good, invalid = response.items
    assert good.status == "supported"
    assert invalid.status == "failed"
    assert invalid.fact == "" and invalid.evidence_ids == []
    assert "5V" not in response.answer
    assert response.warnings
    assert [e.chunk_id for e in response.evidence] == ["c1"]


async def test_foreign_document_evidence_cannot_back_a_finding(settings):
    runtime = runtime_with_evidence(settings)
    runtime.agent = StubAgent(agent_result(search_message("c1", document_id="d2")))
    result = await runtime.investigate(investigation_documents())
    response = runtime.finalize(result)["response"]
    assert response.status == "failed"
    assert response.items[0].status == "failed"
    assert response.evidence == []


async def test_shared_actual_citations_are_deduplicated_and_conditions_preserved(settings):
    runtime = runtime_with_evidence(settings)
    first = finding(chunk_ids=["c1", "c1"])
    first["conditions"] = ["VCC=3.3 V"]
    runtime.agent = StubAgent(
        agent_result(
            search_message("c1", "c2", "c3"),
            findings=[first, finding(question="VOH", fact="VOH min 2.4 V", chunk_ids=["c1", "c2"])],
        )
    )
    result = await runtime.investigate(investigation_documents())
    response = runtime.finalize(result)["response"]
    assert response.status == "answered"
    assert response.items[0].evidence_ids == ["d1:c1"]
    assert response.items[1].evidence_ids == ["d1:c1", "d1:c2"]
    assert len(response.evidence) == 2
    assert response.items[0].conditions == ["VCC=3.3 V"]
    assert "VCC=3.3 V" in response.answer


@pytest.mark.parametrize("payload", [None, {"items": []}, {"items": [{"status": "supported"}]}])
async def test_malformed_assessment_is_failed_not_not_found(settings, payload):
    runtime = runtime_with_evidence(settings)
    runtime.agent = StubAgent({"messages": [], "structured_response": payload})
    result = await runtime.investigate(investigation_documents())
    response = runtime.finalize(result)["response"]
    assert response.status == "failed"
    assert response.evidence == []


def test_finalize_rejects_missing_or_cross_document_citations(settings):
    runtime = runtime_with_evidence(settings)
    item = Item(
        id="x",
        target="a.pdf",
        document_ids=["d1"],
        question="方向",
        status="supported",
        fact="输出",
    )
    with pytest.raises(ValueError, match="缺少证据"):
        runtime.finalize({"items": [item]})
    item.evidence_ids = ["d1:c1"]
    with pytest.raises(ValueError, match="引用无效"):
        runtime.finalize({"items": [item]})
    item.document_ids = ["d2"]
    with pytest.raises(ValueError, match="其他文档"):
        runtime.finalize({"items": [item], "evidence": [evidence()]})


async def test_real_tool_agent_submits_assessment_and_filters_unused_chunks(settings):
    from fastmcp import FastMCP
    from langchain.mcp import MCPAdapter
    from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel

    class ToolCallingModel(FakeMessagesListChatModel):
        def bind_tools(self, *args, **kwargs):
            return self

    server = FastMCP("review-assessment-test")

    @server.tool
    async def search_evidence(document_id: str) -> dict:
        return search_payload("c1", "c2", document_id=document_id)

    @server.tool
    async def get_evidence(chunk_id: str, expected_document_id: str) -> dict:
        return {
            "document_id": expected_document_id,
            "evidence": {"chunk_id": chunk_id, "content": "原始全文"},
        }

    async with MCPAdapter(server) as adapter:
        tools = await adapter.list_tools()
    model = ToolCallingModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "search_evidence",
                        "args": {"document_id": "d1"},
                        "id": "s1",
                    }
                ],
            ),
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "DocumentAssessment",
                        "args": {"items": [finding()]},
                        "id": "a1",
                    }
                ],
            ),
        ]
    )
    runtime = ReviewRuntime(settings, model, {tool.name: tool for tool in tools})
    result = await runtime.investigate(investigation_documents())
    response = runtime.finalize(result)["response"]
    assert response.status == "answered"
    assert response.items[0].evidence_ids == ["d1:c1"]
    assert [e.chunk_id for e in response.evidence] == ["c1"]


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


async def test_hydration_failure_invalidates_only_dependent_items(settings):
    runtime = runtime_with_evidence(settings)
    runtime.agent = StubAgent(
        agent_result(
            search_message("c1", "c2"),
            findings=[finding(), finding(question="VOH", chunk_ids=["c2"])],
        )
    )
    runtime.tool = AsyncMock(
        side_effect=[
            {"document_id": "d1", "evidence": {"chunk_id": "c1", "content": "完整正文"}},
            TimeoutError("读取超时"),
        ]
    )
    response = runtime.finalize(await runtime.investigate(investigation_documents()))["response"]
    assert response.status == "partial"
    assert response.items[1].status == "failed"
    assert response.items[1].fact == "" and response.items[1].evidence_ids == []
    assert [e.chunk_id for e in response.evidence] == ["c1"]
    assert any("回填失败" in w and "c2" in w for w in response.warnings)


async def test_full_raw_quote_survives_later_search_summary(settings):
    runtime = runtime_with_evidence(settings)
    runtime.agent = StubAgent(agent_result(search_message("c1", "c2"), search_message("c1")))
    response = runtime.finalize(await runtime.investigate(investigation_documents()))["response"]
    quote = response.evidence[0]
    assert quote.quote == "原始完整正文\n" * 300
    assert quote.page == 2 and quote.section == "Electrical characteristics"
    registry = {quote.id: quote}
    runtime.register_evidence(
        search_payload("c1"), investigation_documents()["documents"][0], registry
    )
    assert registry[quote.id] == quote


@pytest.mark.parametrize(
    "payload",
    [
        {"document_id": "d2", "evidence": {"chunk_id": "c1", "content": "错误文档"}},
        {"document_id": "d1", "evidence": {"chunk_id": "other", "content": "错误分块"}},
        {"document_id": "d1", "evidence": {"chunk_id": "c1", "excerpt": "摘要"}},
        {"document_id": "d1", "evidence": {"chunk_id": "c1", "content": ""}},
    ],
)
async def test_invalid_hydration_never_returns_summary_as_valid_evidence(settings, payload):
    runtime = runtime_with_evidence(settings)
    runtime.agent = StubAgent(agent_result(search_message("c1")))
    runtime.tool = AsyncMock(return_value=payload)
    response = runtime.finalize(await runtime.investigate(investigation_documents()))["response"]
    assert response.status == "failed"
    assert response.evidence == []
    assert response.items[0].fact == ""
    assert "完整证据回填失败" in response.answer


async def test_prepare_preserves_all_models_and_sources_when_documents_deduplicate(settings):
    runtime = runtime_with_evidence(settings)
    candidates = [
        {"file_name": "a.pdf", "file_type": "PDF", "brand_style": "MOS-A", "item_uuid": "s1"},
        {"file_name": "alias.pdf", "file_type": "PDF", "brand_style": "MOS-B", "item_uuid": "s2"},
    ]
    runtime.tool = AsyncMock(
        side_effect=[
            {"candidates": candidates},
            {"document_id": "d1", "status": "ready"},
            {"document_id": "d1", "status": "ready"},
        ]
    )
    result = await runtime.prepare(initial())
    assert len(result["documents"]) == 1
    document = result["documents"][0]
    assert document["file_name"] == "a.pdf"
    assert [s["file_name"] for s in document["sources"]] == ["a.pdf", "alias.pdf"]
    assert [s["brand_style"] for s in document["sources"]] == ["MOS-A", "MOS-B"]
    assert [s["item_uuid"] for s in document["sources"]] == ["s1", "s2"]


async def test_investigation_receives_model_mapping_and_returns_model_target(settings):
    runtime = runtime_with_evidence(settings)
    runtime.agent = StubAgent(agent_result(search_message("c1")))
    state = investigation_documents()
    state["documents"][0]["sources"] = [
        {"file_name": "opaque.pdf", "brand_style": "MOS-A", "item_uuid": "s1"},
        {"file_name": "series.pdf", "brand_style": "MOS-B", "item_uuid": "s2"},
    ]
    result = await runtime.investigate(state)
    message = runtime.agent.ainvoke.await_args.args[0]["messages"][0].content
    assert "MOS-A" in message and "MOS-B" in message
    assert "opaque.pdf" in message and "series.pdf" in message
    assert result["items"][0].target == "MOS-A、MOS-B"
    assert "MOS-A、MOS-B" in result["answer"]
