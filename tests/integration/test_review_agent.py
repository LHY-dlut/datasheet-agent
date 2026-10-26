"""Review graph tests run real LangGraph nodes with controlled external dependencies."""

from time import monotonic
from unittest.mock import AsyncMock

import httpx
import pytest
from langchain_core.messages import ToolMessage
from mcp.shared.exceptions import MCPError

from datasheet_agent.agent.review import (
    ReviewRuntime,
    decode_tool_result,
)
from datasheet_agent.agent.review_models import (
    Action,
    Assessment,
    Check,
    Decision,
    Evidence,
    Item,
    Plan,
    ReviewResponse,
    Summary,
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


def investigation():
    return {
        **initial(),
        "document": {"document_id": "d1", "file_name": "a.pdf"},
        "checks": [],
        "evidence": {},
        "actions": [],
        "observations": [],
        "rounds": 0,
        "calls": 0,
        "stagnant": 0,
        "done": False,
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


def scripted_runtime(settings, outputs, *, tool=None):
    runtime = ReviewRuntime(settings, None, {})
    scripted = iter(outputs)

    async def generate(schema, instruction, payload, deadline):
        result = next(scripted)
        if isinstance(result, Exception):
            raise result
        assert isinstance(result, schema)
        return result

    runtime.generate = generate
    runtime.tool = tool or AsyncMock()
    return runtime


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


async def test_scoped_tool_rejects_foreign_document_and_injects_expected_document(settings):
    runtime = ReviewRuntime(settings, None, {})
    runtime.tool = AsyncMock(return_value={"document_id": "d1"})
    with pytest.raises(ValueError, match="跨文档"):
        await runtime.scoped_tool(
            Action(tool="search_evidence", arguments={"document_id": "d2"}), "d1", monotonic() + 10
        )
    runtime.tool.assert_not_called()
    await runtime.scoped_tool(
        Action(tool="get_evidence", arguments={"chunk_id": "c1"}), "d1", monotonic() + 10
    )
    assert runtime.tool.call_args.args[1]["expected_document_id"] == "d1"
    runtime.tool.return_value = {"document_id": "d2"}
    with pytest.raises(ValueError, match="归属"):
        await runtime.scoped_tool(
            Action(tool="get_document_outline", arguments={}), "d1", monotonic() + 10
        )


async def test_subgraph_branches_after_direction_and_keeps_not_applicable(settings):
    direction = Check(id="direction", question="方向")
    output = Check(id="voh", question="VOH", depends_on=["direction"])
    input_check = Check(id="vih", question="VIH", depends_on=["direction"])
    supported_direction = direction.model_copy(
        update={"status": "supported", "fact": "输出", "evidence_ids": ["d1:c1"]}
    )
    skipped = input_check.model_copy(update={"status": "not_applicable"})
    runtime = scripted_runtime(
        settings,
        [
            Plan(checks=[direction, output, input_check]),
            Decision(actions=[Action(tool="get_evidence", arguments={"chunk_id": "c1"})]),
            Assessment(checks=[supported_direction, output, skipped], done=False),
            Decision(actions=[Action(tool="get_evidence", arguments={"chunk_id": "c1"})]),
            Assessment(
                checks=[
                    supported_direction,
                    output.model_copy(
                        update={"status": "supported", "fact": "2.4 V", "evidence_ids": ["d1:c1"]}
                    ),
                    skipped,
                ],
                done=True,
            ),
        ],
        tool=AsyncMock(
            return_value={
                "document_id": "d1",
                "evidence": {"chunk_id": "c1", "content": evidence().quote, "page": 2},
            }
        ),
    )
    result = await runtime.investigation.ainvoke(investigation())
    assert [i.status for i in result["items"]] == ["supported", "supported", "not_applicable"]
    assert result["calls"] == 2
    assert result["evidence"]["d1:c1"].quote == evidence().quote


async def test_tool_budget_preserves_unfinished_items(settings):
    settings.review_max_tool_calls = 1
    check = Check(id="cout", question="Cout")
    runtime = scripted_runtime(
        settings,
        [
            Plan(checks=[check]),
            Decision(actions=[Action(tool="get_document_outline", arguments={})] * 2),
            Assessment(checks=[check], done=False),
        ],
        tool=AsyncMock(return_value={"document_id": "d1", "sections": []}),
    )
    result = await runtime.investigation.ainvoke(investigation())
    assert result["calls"] == 1
    assert result["items"][0].status == "failed"
    assert result["warnings"]


@pytest.mark.parametrize(
    "checks",
    [
        [Check(id="a", question="A", status="supported", evidence_ids=["made-up"])],
        [Check(id="a", question="A", status="supported")],
        [Check(id="another", question="A")],
    ],
)
async def test_assessment_rejects_fabricated_evidence_and_omitted_checks(settings, checks):
    runtime = scripted_runtime(settings, [Assessment(checks=checks, done=True)])
    state = investigation()
    state["checks"] = [Check(id="a", question="A")]
    with pytest.raises(ValueError):
        await runtime.assess(state)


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
    check = Check(
        id="x",
        question="方向",
        status="supported",
        fact="输出",
        conclusion="输出",
        evidence_ids=["d1:c1"],
    )
    runtime = scripted_runtime(
        settings,
        [
            Plan(checks=[Check(id="x", question="方向")]),
            Decision(actions=[Action(tool="get_evidence", arguments={"chunk_id": "c1"})]),
            Assessment(checks=[check], done=True),
            Summary(answer="引脚是输出。"),
        ],
        tool=AsyncMock(
            side_effect=[
                {"candidates": [{"file_name": "a.pdf", "file_type": "PDF"}]},
                {"document_id": "d1", "status": "ready"},
                {"document_id": "d1", "evidence": {"chunk_id": "c1", "content": "输出"}},
                {"candidates": []},
            ]
        ),
    )
    graph = runtime.graph()
    first = (await graph.ainvoke(initial()))["response"]
    assert first.status == "answered"
    assert first.evidence[0].quote == "输出"
    second = (await graph.ainvoke(initial()))["response"]
    assert second.status == "unresolved"
    assert second.items == [] and second.evidence == []


async def test_model_failure_keeps_previous_supported_items(settings):
    check = Check(id="x", question="方向", status="supported", fact="输出", evidence_ids=["d1:c1"])
    runtime = scripted_runtime(
        settings,
        [
            Plan(checks=[Check(id="x", question="方向")]),
            Decision(actions=[Action(tool="get_evidence", arguments={"chunk_id": "c1"})]),
            Assessment(checks=[check], done=False),
            RuntimeError("model unavailable"),
        ],
        tool=AsyncMock(
            return_value={"document_id": "d1", "evidence": {"chunk_id": "c1", "content": "输出"}}
        ),
    )
    state = {
        **initial(),
        "documents": [{"document_id": "d1", "file_name": "a.pdf"}],
        "warnings": [],
    }
    result = await runtime.investigate(state)
    assert result["items"][0].status == "supported"
    assert result["warnings"]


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
    assert response.answer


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
    result = await runtime.scoped_tool(
        Action(tool="get_evidence", arguments={"chunk_id": "c1"}), "d1", monotonic() + 10
    )
    assert result["evidence"]["content"] == "VOH min 2.4 V"
    with pytest.raises((ValueError, MCPError)):
        await runtime.scoped_tool(Action(tool="get_evidence", arguments={}), "d1", monotonic() + 10)


async def test_expired_budget_never_starts_evidence_tools(settings):
    runtime = scripted_runtime(settings, [Plan(checks=[Check(id="a", question="A")])])
    state = investigation()
    state["deadline"] = monotonic() - 1
    result = await runtime.investigation.ainvoke(state)
    runtime.tool.assert_not_called()
    assert result["items"][0].status == "failed"


async def test_repeated_evidence_with_no_item_progress_stops(settings):
    check = Check(id="a", question="A")
    decision = Decision(actions=[Action(tool="get_evidence", arguments={"chunk_id": "c1"})])
    assessment = Assessment(checks=[check], done=False)
    runtime = scripted_runtime(
        settings,
        [Plan(checks=[check]), decision, assessment, decision, assessment, decision, assessment],
        tool=AsyncMock(
            return_value={
                "document_id": "d1",
                "evidence": {"chunk_id": "c1", "content": "unrelated evidence"},
            }
        ),
    )
    result = await runtime.investigation.ainvoke(investigation())
    assert result["rounds"] == 3
    assert result["stagnant"] == 2
    assert result["items"][0].status == "failed"


async def test_aggregation_failure_falls_back_to_collected_facts(settings):
    runtime = scripted_runtime(settings, [TimeoutError()])
    item = Item(
        id="a",
        target="a.pdf",
        document_ids=["d1"],
        question="方向",
        status="supported",
        fact="输出",
    )
    result = await runtime.aggregate({**initial(), "items": [item], "warnings": []})
    assert "输出" in result["answer"]
