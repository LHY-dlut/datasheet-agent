"""验证合法定位能送证，管脚/电压等数字不能冒充页码；不调用真实模型。"""

import json

import pytest
from langchain_core.messages import AIMessage, ToolMessage

from datasheet_agent.domain import Evidence
from datasheet_agent.evaluation.agent import cites_evidence, evaluate_case, page_references
from datasheet_agent.evaluation.models import GoldenCase


def evidence(title: str = "Unrelated heading", page: int | None = 2) -> Evidence:
    return Evidence(
        chunk_id="chunk-source",
        document_id="legacy:FIXTURE",
        text="2.2 uA",
        page=page,
        section_title=title,
    )


@pytest.mark.parametrize(
    "answer",
    ["见第2页", "见第 **2** 页", "See p. 2.", "See page 2.", "See pages 2–3.", "见第2–3页"],
)
def test_explicit_page_can_locate_visible_evidence_without_matching_heading(answer):
    assert cites_evidence(answer, evidence())
    assert not cites_evidence(answer, evidence(page=4))


@pytest.mark.parametrize(
    "answer",
    ["第2脚电压0.3V，见表2", "Pin 2, P2, DIP8, SOP16", "章节2.3、温度25℃", "第2个参数", "page 2.3"],
)
def test_pin_table_voltage_and_section_numbers_are_not_page_references(answer):
    assert page_references(answer) == set()
    assert not cites_evidence(answer, evidence())


def test_page_reference_requires_page_suffix_and_preserves_markdown_and_short_range():
    assert page_references("第4脚，见第3页；另见第 **117–118** 页及 pp. 160–161") == {
        3,
        117,
        118,
        160,
        161,
    }
    assert page_references("第1–9999页") == set()
    assert page_references("page 0") == set()
    assert page_references("page 1000") == {1000}


@pytest.mark.parametrize("answer", ["§7.5", "Section 7.5", "第7.5节"])
def test_explicit_section_number_matches_long_title_and_not_neighbour(answer):
    assert cites_evidence(
        answer,
        evidence("OPA188 > 7.5 Electrical Characteristics: High-Voltage Operation", page=None),
    )
    assert not cites_evidence(answer, evidence("OPA188 > 7.50 Another Section", page=None))


def test_section_scope_can_include_descendants_but_not_unproven_ancestors():
    assert cites_evidence("§7.5", evidence("Doc > 7.5.1 Timing", page=None))
    assert not cites_evidence("§7.5.1", evidence("Doc > 7.5 General", page=None))
    assert not cites_evidence(
        "VCC = 7.5V", evidence("Doc > 7.5 Electrical Characteristics", page=None)
    )


async def test_evaluate_case_sends_only_visible_same_document_page_evidence():
    def tool(document, identity, page):
        return ToolMessage(
            content=json.dumps(
                {
                    "document_id": document,
                    "results": [
                        {
                            "evidence": [
                                {
                                    "chunk_id": identity,
                                    "excerpt": "2.2 uA",
                                    "page": page,
                                    "section_title": "Other title",
                                },
                            ]
                        }
                    ],
                }
            ),
            tool_call_id=identity,
            name="search_evidence",
        )

    class Graph:
        async def astream(self, inputs, config, **kwargs):
            assert "gold_answer" not in str(inputs)
            yield {
                "tools": {
                    "messages": [
                        tool("legacy:FIXTURE", "visible-p2", 2),
                        tool("legacy:FIXTURE", "visible-p3", 3),
                        tool("other-document", "foreign-p2", 2),
                    ]
                }
            }
            yield {"model": {"messages": [AIMessage(content="结果2.2uA，见第2页。")]}}

    class Judge:
        async def evaluate(self, case, answer):
            assert [e.chunk_id for e in answer.evidence] == ["visible-p2"]
            raise RuntimeError("capture only; no real judge call")

    case = GoldenCase(
        id=1,
        difficulty="easy",
        data_source="Generated",
        datasheet_name="FIXTURE",
        document_page_count=3,
        document_id="legacy:FIXTURE",
        split="test",
        category="parameter_lookup",
        runnable=True,
        question="What is the typical current?",
        gold_answer="2.2 uA",
        expected_response="answer",
        evidence=[
            {"evidence_id": "gold-only", "type": "text", "section": "Reference", "quote": "2.2 uA"}
        ],
        source_review={"status": "ai_verified", "notes": "Controlled fake fixture"},
    )
    row = await evaluate_case(Graph(), Judge(), case, timeout=2, recursion_limit=10)
    assert row["agent_error"] is None
    assert row["retrieved_evidence_count"] == 2
    assert row["judge_evidence_ids"] == ["visible-p2"]
    assert row["citation_match_reasons"] == {"visible-p2": ["page"]}
