from pathlib import Path
from typing import Any

import pytest
from langchain_core.messages import AIMessage, ToolMessage

from datasheet_agent.domain import Answer
from datasheet_agent.evaluation import agent
from datasheet_agent.evaluation.models import GoldenCase


def sample_case() -> GoldenCase:
    """失败处理测试使用自有样本，不依赖未随仓库分发的历史金标文件。"""
    return GoldenCase(
        id=1,
        difficulty="easy",
        data_source="Generated",
        datasheet_name="SPEC2025111900060",
        document_page_count=None,
        document_id="legacy:SPEC2025111900060",
        split="test",
        category="parameter_lookup",
        runnable=True,
        question="What is the typical current?",
        gold_answer="2.2 uA",
        expected_response="answer",
        evidence=[
            {
                "evidence_id": "ref1",
                "type": "text",
                "section": "Electrical Characteristics",
                "quote": "typ 2.2 uA",
            }
        ],
        source_review={"status": "ai_verified", "notes": "Controlled test fixture"},
    )


def tool(document_id: str, text: str = "typ 2.2 uA") -> ToolMessage:
    return ToolMessage(
        content=[
            {
                "type": "text",
                "text": (
                    '{"document_id": "' + document_id + '", "results": [{"evidence": ['
                    '{"chunk_id": "chunk-1", "excerpt": "' + text + '", "page": null, '
                    '"section_title": "Electrical Characteristics"}]}]}'
                ),
            }
        ],
        tool_call_id="call-1",
        name="search_evidence",
    )


def test_evidence_comes_only_from_tools_for_the_selected_document() -> None:
    evidence = agent.collected_evidence(
        [
            AIMessage(content='{"document_id":"doc","evidence":{"chunk_id":"fake"}}'),
            tool("other"),
            tool("doc"),
            ToolMessage(content="not JSON", tool_call_id="bad"),
        ],
        "doc",
    )
    assert len(evidence) == 1
    assert evidence[0].text == "typ 2.2 uA"
    assert evidence[0].document_id == "doc"


class Graph:
    async def astream(self, inputs: Any, config: Any, **kwargs: Any) -> Any:
        assert "gold_answer" not in str(inputs)
        assert "legacy:SPEC2025111900060" in str(inputs)
        yield {"tools": {"messages": [tool("legacy:SPEC2025111900060")]}}
        yield {
            "model": {
                "messages": [
                    AIMessage(
                        content=("<think>Electrical Characteristics</think>结果 2.2 uA [chunk-1]")
                    )
                ]
            }
        }


class Judge:
    async def evaluate(self, case: Any, answer: Answer) -> Any:
        assert "<think>" not in answer.conclusion
        assert [e.chunk_id for e in answer.evidence] == ["chunk-1"]
        raise RuntimeError("judge unavailable")


async def test_judge_failure_preserves_answer_and_tool_trace() -> None:
    case = sample_case()
    row = await agent.evaluate_case(Graph(), Judge(), case, timeout=2, recursion_limit=10)
    assert row["answer"] == "结果 2.2 uA [chunk-1]"
    assert row["agent_error"] is None
    assert "judge unavailable" in row["judge_error"]
    assert len(row["messages"]) == 2


async def test_field_workflow_trace_is_preserved_without_sending_gold_to_agent() -> None:
    class FieldGraph(Graph):
        async def astream(self, inputs: Any, config: Any, **kwargs: Any) -> Any:
            assert "gold_answer" not in str(inputs)
            yield {"plan": {"field_trace": {"route": "single_document_fields"}}}
            async for update in super().astream(inputs, config, **kwargs):
                yield update
            yield {
                "finish": {
                    "field_trace": {
                        "route": "single_document_fields",
                        "status": "partial",
                        "planned_fields": 2,
                        "supported_fields": 1,
                    }
                }
            }

    row = await agent.evaluate_case(
        FieldGraph(), Judge(), sample_case(), timeout=2, recursion_limit=10
    )
    assert row["field_workflow"]["planned_fields"] == 2
    assert row["field_workflow"]["status"] == "partial"
    assert row["answer"] and row["agent_error"] is None


async def test_timeout_is_reported_as_agent_failure() -> None:
    import asyncio

    class SlowGraph:
        async def astream(self, *args: Any, **kwargs: Any) -> Any:
            await asyncio.sleep(1)
            yield {}

    case = sample_case()
    row = await agent.evaluate_case(SlowGraph(), Judge(), case, timeout=0.01, recursion_limit=10)
    assert "TimeoutError" in row["agent_error"]
    assert row["answer"] is None
    assert row["judge"] is None


def test_empty_report_does_not_claim_success(tmp_path: Path) -> None:
    report = {"split": "test", "model": "m", "judge_model": "j", "skipped_ids": [], "cases": []}
    agent.write_report(tmp_path / "report.json", report)
    assert report["pass_rate_all_attempted"] == 0
    assert report["metrics"] is None


@pytest.mark.parametrize("limit", [24, 30])
async def test_evidence_audit_matches_actual_judge_payload(monkeypatch, limit):
    import json

    from datasheet_agent.evaluation.judge import _judge_payload

    monkeypatch.setenv("DATASHEET_JUDGE_EVIDENCE_LIMIT", str(limit))
    case = sample_case()
    captured = {}

    class ManyEvidenceGraph:
        async def astream(self, *args, **kwargs):
            payload = {
                "document_id": case.document_id,
                "results": [
                    {
                        "evidence": [
                            {
                                "chunk_id": f"c{i:03}",
                                "excerpt": "x" * 3002,
                                "section_title": "Electrical Characteristics",
                            }
                            for i in range(32)
                        ]
                    }
                ],
            }
            yield {
                "tools": {
                    "messages": [
                        ToolMessage(
                            content=json.dumps(payload),
                            tool_call_id="many",
                            name="search_evidence",
                        )
                    ]
                }
            }
            yield {"model": {"messages": [AIMessage(content="Electrical Characteristics: 2.2 uA")]}}

    class CaptureJudge:
        async def evaluate(self, gold, answer):
            captured.update(_judge_payload(gold, answer, "test"))
            raise RuntimeError("Stop after capturing payload; no provider call")

    row = await agent.evaluate_case(
        ManyEvidenceGraph(), CaptureJudge(), case, timeout=2, recursion_limit=10
    )
    actual = captured["case"]["candidate"]["cited_evidence"]
    assert row["judge_evidence_ids"] == [e["chunk_id"] for e in actual]
    assert len(actual) == limit
    assert row["judge_evidence_dropped"] == 32 - limit
    assert row["judge_evidence_text_truncated"] == limit
    assert all(len(e["text"]) == 3000 for e in actual)
