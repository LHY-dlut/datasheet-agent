"""分组只裁剪块集合，保留真实正文、依赖来源与未修改的父图审计响应。"""

import json

from langchain_core.messages import ToolMessage

from datasheet_agent.agent.evidence_cache import read_context_for_sections
from datasheet_agent.agent.review import decode_tool_result


def test_context_contains_own_section_and_dependency_but_not_unrelated_raw_blocks():
    body = {
        "document_id": "doc",
        "artifact_version": "v",
        "truncated": True,
        "next_cursor": "actual-cursor",
        "blocks": [
            {"chunk_id": "own", "section_id": "electrical", "content": "1 V raw"},
            {"chunk_id": "parent", "section_id": "features", "content": "parent raw"},
            {"chunk_id": "other", "section_id": "pinout", "content": "irrelevant raw"},
        ],
    }
    message = ToolMessage(
        name="read_document_sections",
        tool_call_id="actual",
        content=json.dumps(body),
        artifact={"structured_content": body},
    )
    view = read_context_for_sections(message, "doc", {"electrical"}, {"parent"})
    payload = decode_tool_result(view)
    assert [r["chunk_id"] for r in payload["blocks"]] == ["own", "parent"]
    assert payload["blocks"] == body["blocks"][:2]
    assert payload["next_cursor"] == "actual-cursor" and payload["truncated"] is True
    assert payload["artifact_version"] == "v"
    assert len(decode_tool_result(message)["blocks"]) == 3


def test_unlocated_group_keeps_existing_context_and_foreign_document_is_excluded():
    message = ToolMessage(
        name="get_evidence",
        tool_call_id="r",
        content=json.dumps(
            {
                "document_id": "doc",
                "evidence": {"chunk_id": "raw", "section_id": "s", "content": "text"},
            }
        ),
    )
    assert read_context_for_sections(message, "doc", set(), set()) is message
    assert read_context_for_sections(message, "doc", {"other"}, set()) is None
    assert read_context_for_sections(message, "other", {"s"}, set()) is None
    assert read_context_for_sections(message, "doc", {"other"}, {"raw"}) is message
