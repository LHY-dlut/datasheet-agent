"""章节原文与逐块原文使用同一引用契约，分页不等于已返回块的正文被截断。"""

import asyncio
import json
from dataclasses import asdict
from time import monotonic
from unittest.mock import AsyncMock

import pytest
from langchain_core.messages import ToolMessage

from datasheet_agent.agent.evidence_cache import read_once, request_reads
from datasheet_agent.agent.field_models import FieldResult, QuestionPlan
from datasheet_agent.agent.field_workflow import FieldBudget, FieldRuntime, evidence_registry
from datasheet_agent.agent.review import ReviewRuntime
from datasheet_agent.config import Settings


def section_message(doc="doc", *, foreign_row=False, status="success"):
    return ToolMessage(
        name="read_document_sections",
        tool_call_id="read",
        status=status,
        content=json.dumps(
            {
                "document_id": doc,
                "artifact_version": "v1",
                "blocks": [
                    {
                        "chunk_id": "c1",
                        "content": "VIL max 0.3 VCC",
                        "document_id": "foreign" if foreign_row else doc,
                        "section_id": "electrical",
                        "page": 5,
                    }
                ],
                "truncated": True,
                "next_cursor": "next-page",
            }
        ),
    )


def one_field():
    return QuestionPlan.model_validate({"fields": [{"id": "vil", "question": "VIL"}]})


def test_returned_section_block_is_full_evidence_without_claiming_whole_section_read():
    seen, full = evidence_registry([section_message()], "doc")
    assert seen == full == {"c1"}


@pytest.mark.parametrize(
    "message",
    [
        section_message("foreign"),
        section_message(foreign_row=True),
        section_message(status="error"),
        ToolMessage(
            name="search_evidence",
            tool_call_id="search",
            content=json.dumps(
                {
                    "document_id": "doc",
                    "results": [
                        {
                            "evidence": [
                                {
                                    "chunk_id": "c1",
                                    "content": "search text is not a raw read",
                                }
                            ]
                        }
                    ],
                }
            ),
        ),
    ],
)
def test_foreign_failed_or_search_only_content_never_becomes_full_evidence(message):
    _, full = evidence_registry([message], "doc")
    assert not full


async def test_field_uses_section_source_without_spending_another_read():
    class Worker:
        async def astream(self, *args, **kwargs):
            yield {"tools": {"messages": [section_message()]}}
            yield {
                "model": {
                    "structured_response": {
                        "items": [
                            {
                                "field_id": "vil",
                                "status": "supported",
                                "fact": "0.3 VCC",
                                "chunk_ids": ["c1"],
                                "conclusion": "",
                                "conditions": [],
                            }
                        ]
                    }
                }
            }

    read = AsyncMock(side_effect=AssertionError("章节已返回正文，不应补读"))
    runtime = FieldRuntime(
        Settings(_env_file=None),
        None,
        Worker(),
        None,
        {"get_evidence": type("Tool", (), {"ainvoke": read})()},
        "",
    )
    result = await runtime.investigate(
        {
            "document_id": "doc",
            "field_plan": one_field(),
            "deadline": monotonic() + 20,
            "worker_messages": [],
            "warnings": [],
            "field_budget": asdict(FieldBudget(max_tool_calls=4, max_model_calls=4)),
        }
    )
    assert result["field_results"][0].status == "supported"
    assert result["field_budget"]["tool_calls"] == 0
    read.assert_not_awaited()


async def test_planned_review_keeps_section_quote_in_final_registry(monkeypatch):
    class Fields:
        async def investigate_fields(self, state):
            return {
                "messages": [section_message()],
                "field_results": [
                    FieldResult(
                        field_id="vil",
                        question="VIL",
                        status="supported",
                        fact="0.3 VCC",
                        chunk_ids=["c1"],
                    )
                ],
            }

    monkeypatch.setattr(
        "datasheet_agent.agent.field_workflow.make_field_runtime", lambda *args: Fields()
    )
    runtime = ReviewRuntime(Settings(_env_file=None), None, {})
    result = await runtime.check_planned_document(
        {
            "document": {"document_id": "doc", "file_name": "manual.pdf"},
            "plan": one_field(),
            "question": "VIL",
            "deadline": monotonic() + 20,
        }
    )
    assert result["items"][0].status == "supported"
    assert result["evidence"][0].quote == "VIL max 0.3 VCC"
    assert result["evidence"][0].page == 5


async def test_original_review_also_accepts_raw_section_without_hydration():
    runtime = ReviewRuntime(Settings(_env_file=None), None, {})
    runtime.agent = type(
        "Agent",
        (),
        {
            "ainvoke": AsyncMock(
                return_value={
                    "messages": [section_message()],
                    "structured_response": {
                        "items": [
                            {
                                "question": "VIL",
                                "status": "supported",
                                "fact": "0.3 VCC",
                                "conditions": [],
                                "conclusion": "",
                                "chunk_ids": ["c1"],
                            }
                        ]
                    },
                }
            )
        },
    )()
    items, registry, warnings = await runtime.investigate_document(
        {"document_id": "doc", "file_name": "manual.pdf"},
        {"question": "VIL", "deadline": monotonic() + 30},
    )
    assert items[0].status == "supported"
    assert registry["doc:c1"].quote == "VIL max 0.3 VCC"
    assert not warnings


async def test_section_cache_isolates_cursor_options_and_tool_name():
    execute = AsyncMock(return_value=section_message())

    def call(ident, cursor=None):
        return {
            "name": "read_document_sections",
            "id": ident,
            "args": {"document_id": "doc", "section_ids": ["s"], "cursor": cursor},
        }

    with request_reads():
        first, second = await asyncio.gather(
            read_once(call("1"), execute),
            read_once(call("2"), execute),
        )
        assert first is not second and second.tool_call_id == "2"
        await read_once(call("3", "next-page"), execute)
    assert execute.await_count == 2


async def test_dependent_group_reuses_previously_read_section_without_reading_again():
    calls = []
    read = AsyncMock(side_effect=AssertionError("已有章节正文不得再补读"))

    class Worker:
        async def astream(self, state, config, *, context, stream_mode):
            fields = json.loads(state["messages"][0].text)["fields"]
            key = fields[0]["id"]
            calls.append(key)
            context.model_calls += 1
            if key == "first":
                context.tool_calls += 1
                yield {"tools": {"messages": [section_message()]}}
            else:
                assert any(
                    isinstance(m, ToolMessage) and m.name == "read_document_sections"
                    for m in state["messages"]
                )
            yield {
                "model": {
                    "structured_response": {
                        "items": [
                            {
                                "field_id": key,
                                "status": "supported",
                                "fact": "0.3 VCC",
                                "conditions": [],
                                "conclusion": "",
                                "chunk_ids": ["c1"],
                            }
                        ]
                    }
                }
            }

    runtime = FieldRuntime(
        Settings(_env_file=None, field_workflow_concurrency=2),
        None,
        Worker(),
        None,
        {"get_evidence": type("Tool", (), {"ainvoke": read})()},
        "",
    )
    plan = QuestionPlan.model_validate(
        {
            "fields": [
                {"id": "first", "question": "first"},
                {"id": "second", "question": "second", "depends_on": ["first"]},
            ]
        }
    )
    result = await runtime.investigate_fields(
        {
            "document_id": "doc",
            "question": "q",
            "field_plan": plan,
            "deadline": monotonic() + 30,
            "warnings": [],
            "field_budget": asdict(FieldBudget(max_tool_calls=8, max_model_calls=8)),
        }
    )
    assert calls == ["first", "second"]
    assert all(row.status == "supported" for row in result["field_results"])
    assert result["field_budget"]["tool_calls"] == 1
    read.assert_not_awaited()
