from pathlib import Path
from typing import Any

import pytest
from langchain_core.messages import AIMessage, ToolMessage

from datasheet_agent.domain import Answer, Evidence
from datasheet_agent.evaluation import agent
from datasheet_agent.evaluation.loader import load_golden_dataset

SINGLE_GOLDEN = (
    Path(__file__).resolve().parents[2] / "dataset/eval_20/single_manual_3.eval_golden.yaml"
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


@pytest.mark.parametrize(
    "page_reference", ["第99页第94节", "第 99 页", "page 99", "Page 99.", "p. 99"]
)
def test_explicit_page_citations_select_only_retrieved_evidence_from_same_document(page_reference):
    def ref(chunk_id, page, section, doc="doc"):
        return Evidence(
            chunk_id=chunk_id, document_id=doc, text="tool result", page=page, section_title=section
        )

    available = [
        ref("pkg", 99, "94. 256-Ball Package™"),
        ref("drawing", 99, None),
        ref("other", 99, None, "another-doc"),
        ref("cover", 1, "Cover"),
        ref("appendix", None, "Test Conditions"),
        ref("not-cited", 94, "94. Mounting"),
    ]
    answer = f"依据 {page_reference} 256-Ball Package，另见 [cover] 与 Test Conditions。"
    cited = agent.cited_evidence(answer, available, "doc")
    assert [r.chunk_id for r in cited] == ["pkg", "drawing", "cover", "appendix"]


def test_pin_section_and_numeric_parameter_are_not_page_references():
    pages = [
        Evidence(document_id="doc", chunk_id=f"id-{p}", page=p, text="observed")
        for p in [9, 94, 99]
    ]
    answer = "VIL=0.99 V；Pin 99、章节94、第99节、stage99、homepage 99、page 99.5。"
    assert agent.cited_evidence(answer, pages, "doc") == []


class Graph:
    def __init__(self, document_id: str) -> None:
        self.document_id = document_id

    async def astream(self, inputs: Any, config: Any, **kwargs: Any) -> Any:
        assert "gold_answer" not in str(inputs)
        assert self.document_id in str(inputs)
        yield {"tools": {"messages": [tool(self.document_id)]}}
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
    case = load_golden_dataset(SINGLE_GOLDEN).cases[0]
    row = await agent.evaluate_case(
        Graph(case.document_id), Judge(), case, timeout=2, recursion_limit=10
    )
    assert row["answer"] == "结果 2.2 uA [chunk-1]"
    assert row["agent_error"] is None
    assert "judge unavailable" in row["judge_error"]
    assert len(row["messages"]) == 2


async def test_timeout_is_reported_as_agent_failure() -> None:
    import asyncio

    class SlowGraph:
        async def astream(self, *args: Any, **kwargs: Any) -> Any:
            await asyncio.sleep(1)
            yield {}

    case = load_golden_dataset(SINGLE_GOLDEN).cases[0]
    row = await agent.evaluate_case(SlowGraph(), Judge(), case, timeout=0.01, recursion_limit=10)
    assert "TimeoutError" in row["agent_error"]
    assert row["answer"] is None
    assert row["judge"] is None


def test_empty_report_does_not_claim_success(tmp_path: Path) -> None:
    report = {"split": "test", "model": "m", "judge_model": "j", "skipped_ids": [], "cases": []}
    agent.write_report(tmp_path / "report.json", report)
    assert report["pass_rate_all_attempted"] == 0
    assert report["metrics"] is None
