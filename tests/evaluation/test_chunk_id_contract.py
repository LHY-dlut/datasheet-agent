import hashlib

import pytest

from datasheet_agent.agent.chat import ID_CITATION_SUFFIX, system_prompt
from datasheet_agent.domain import Evidence
from datasheet_agent.evaluation.agent import audit_chunk_ids


def pool():
    return [Evidence(chunk_id="chunk-123", document_id="doc", text="raw fact")]


def test_default_prompt_remains_original_baseline(monkeypatch):
    monkeypatch.delenv("DATASHEET_REQUIRE_CHUNK_IDS", raising=False)
    monkeypatch.delenv("DATASHEET_SINGLE_PARAM_GUARD", raising=False)
    monkeypatch.setenv("DATASHEET_STRICT_ANSWER", "1")
    assert hashlib.sha256(system_prompt().encode()).hexdigest() == (
        "4f5210ef430df7937359d149ddb0379548085b92108235a6a242030ac2e69efa"
    )


def test_explicit_id_mode_adds_only_citation_requirement(monkeypatch):
    monkeypatch.delenv("DATASHEET_SINGLE_PARAM_GUARD", raising=False)
    monkeypatch.setenv("DATASHEET_REQUIRE_CHUNK_IDS", "1")
    monkeypatch.setenv("DATASHEET_STRICT_ANSWER", "1")
    assert system_prompt().endswith(ID_CITATION_SUFFIX)
    assert "默认条件与全范围" not in system_prompt()


def test_parameter_guard_is_separate_and_has_no_device_or_gold_values(monkeypatch):
    from datasheet_agent.agent.chat import SINGLE_PARAM_GUARD_SUFFIX

    monkeypatch.setenv("DATASHEET_SINGLE_PARAM_GUARD", "1")
    monkeypatch.setenv("DATASHEET_REQUIRE_CHUNK_IDS", "1")
    assert system_prompt().endswith(SINGLE_PARAM_GUARD_SUFFIX)
    assert not any(
        value in SINGLE_PARAM_GUARD_SUFFIX for value in ["OPA", "24LC", "250", "510", "600"]
    )


@pytest.mark.parametrize("answer", ["fact [chunk-123]", "fact `chunk-123` (p.3)"])
def test_complete_known_id_is_valid(answer):
    result = audit_chunk_ids(answer, pool(), requires_id=True)
    assert result["valid"] and result["valid_ids"] == ["chunk-123"]


@pytest.mark.parametrize(
    "answer", ["fact p.3", "fact Electrical Characteristics", "fact [chunk-1234]"]
)
def test_page_title_or_prefix_id_is_not_a_valid_id(answer):
    assert not audit_chunk_ids(answer, pool(), requires_id=True)["valid"]


def test_mixed_known_and_invented_id_fails():
    assert not audit_chunk_ids("fact [chunk-123] [chunk-forged]", pool(), requires_id=True)["valid"]


def test_refusal_may_have_no_id_but_cannot_invent_one():
    assert audit_chunk_ids("Not found", pool(), requires_id=False)["valid"]
    assert not audit_chunk_ids("Not found [chunk-forged]", pool(), requires_id=False)["valid"]


async def test_id_mode_sends_only_the_named_chunk_not_its_same_title_neighbor(monkeypatch):
    import json
    from pathlib import Path

    from langchain_core.messages import AIMessage, ToolMessage

    from datasheet_agent.evaluation.agent import evaluate_case
    from datasheet_agent.evaluation.loader import load_golden_dataset

    monkeypatch.setenv("DATASHEET_REQUIRE_CHUNK_IDS", "1")
    case = load_golden_dataset(
        Path(__file__).parents[2] / "dataset/external/datasheet-rag/eval_golden.yaml"
    ).cases[0]

    class Graph:
        async def astream(self, *args, **kwargs):
            payload = {
                "document_id": case.document_id,
                "results": [
                    {
                        "evidence": [
                            {
                                "chunk_id": "chunk-123",
                                "excerpt": "raw fact",
                                "section_title": "Shared title",
                            },
                            {
                                "chunk_id": "chunk-456",
                                "excerpt": "other",
                                "section_title": "Shared title",
                            },
                        ]
                    }
                ],
            }
            yield {
                "tools": {"messages": [ToolMessage(content=json.dumps(payload), tool_call_id="c")]}
            }
            yield {"model": {"messages": [AIMessage(content="fact [chunk-123] Shared title")]}}

    captured = []

    class Judge:
        async def evaluate(self, case, answer):
            captured.extend(e.chunk_id for e in answer.evidence)
            raise RuntimeError("Stop after checking actual Judge input; no provider")

    row = await evaluate_case(Graph(), Judge(), case, timeout=2, recursion_limit=10)
    assert captured == ["chunk-123"]
    assert row["chunk_id_contract"]["valid"]
    assert row["judge_evidence_ids"] == ["chunk-123"]
