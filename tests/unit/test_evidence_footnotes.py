"""脚注是来源元数据，不拼造正文；单块/章节读取、汇总和Judge都保留。"""

import json

import pytest
from langchain_core.messages import ToolMessage

from datasheet_agent.agent.review import ReviewRuntime
from datasheet_agent.domain import Answer, AnswerConfidence
from datasheet_agent.evaluation.agent import collected_evidence
from datasheet_agent.evaluation.judge import _judge_payload
from datasheet_agent.evaluation.models import GoldenCase


@pytest.mark.parametrize("tool", ["get_evidence", "read_document_sections"])
def test_real_read_footnotes_reach_review_and_judge_without_changing_raw_text(tool):
    row = {
        "chunk_id": "raw",
        "content": "MAX: 1.1 V",
        "footnotes": ["Pulse width <= 300 us"],
        "page": 2,
    }
    body = {
        "document_id": "doc",
        ("evidence" if tool == "get_evidence" else "blocks"): (
            row if tool == "get_evidence" else [row]
        ),
    }
    message = ToolMessage(name=tool, tool_call_id="read", content=json.dumps(body))
    evidence = collected_evidence([message], "doc")
    assert evidence[0].text == "MAX: 1.1 V" and evidence[0].footnotes == row["footnotes"]
    registry = {}
    ReviewRuntime.register_evidence(
        body, {"document_id": "doc", "file_name": "manual.pdf"}, registry, tool
    )
    assert registry["doc:raw"].quote == row["content"]
    assert registry["doc:raw"].footnotes == row["footnotes"]
    case = GoldenCase.model_validate(
        {
            "id": 1,
            "difficulty": "easy",
            "data_source": "Generated",
            "datasheet_name": "test",
            "document_page_count": 2,
            "document_id": "legacy:test",
            "split": "test",
            "category": "condition_lookup",
            "question": "voltage",
            "gold_answer": "1.1 V with pulse condition",
            "expected_response": "answer",
            "runnable": False,
            "evidence": [],
            "source_review": {"status": "blocked", "notes": "fixture"},
        }
    )
    payload = _judge_payload(
        case, Answer(conclusion="1.1 V", evidence=evidence, confidence=AnswerConfidence.LOW), "test"
    )
    assert payload["case"]["candidate"]["cited_evidence"][0]["footnotes"] == row["footnotes"]
