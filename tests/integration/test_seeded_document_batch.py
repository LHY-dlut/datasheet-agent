"""同册相关原文已读时批量提交字段，保持依赖校验与一次缺项补查。"""

import json
from dataclasses import asdict
from time import monotonic

import pytest
from langchain_core.messages import ToolMessage

from datasheet_agent.agent.field_models import QuestionPlan
from datasheet_agent.agent.field_workflow import FieldBudget, FieldRuntime
from datasheet_agent.config import Settings


@pytest.mark.parametrize("omit_once", [False, True])
async def test_seeded_batch_submits_all_fields_once_and_repairs_only_the_missing_field(omit_once):
    calls = []

    class Worker:
        async def astream(self, state, config, *, context, stream_mode):
            fields = json.loads(state["messages"][0].text)["fields"]
            ids = [f["id"] for f in fields]
            calls.append(ids)
            context.model_calls += 1
            if len(calls) == 1:
                assert context.max_tool_calls == context.tool_calls == 2
                assert context.hard_model_limit == 2
                context.stop_reason = "工具调用预算耗尽"
            selected = ids[:-1] if omit_once and len(calls) == 1 else ids
            yield {
                "model": {
                    "structured_response": {
                        "items": [
                            {
                                "field_id": key,
                                "question": "",
                                "status": "supported",
                                "fact": key,
                                "conclusion": "",
                                "conditions": [],
                                "chunk_ids": ["raw"],
                            }
                            for key in selected
                        ]
                    }
                }
            }

    runtime = FieldRuntime(Settings(_env_file=None), None, Worker(), None, {}, "")
    plan = QuestionPlan.model_validate(
        {
            "fields": [
                {"id": f"f{i}", "question": f"q{i}", **({"depends_on": ["f0"]} if i else {})}
                for i in range(4)
            ]
        }
    )
    state = {
        "document_id": "doc",
        "question": "q",
        "deadline": monotonic() + 30,
        "field_plan": plan,
        "field_budget": asdict(FieldBudget(max_tool_calls=12, max_model_calls=16, tool_calls=2)),
        "coalesce_ready": True,
        "warnings": [],
        "group_messages": [
            ToolMessage(
                name="read_document_sections",
                tool_call_id="seed",
                content=json.dumps(
                    {
                        "document_id": "doc",
                        "blocks": [
                            {"chunk_id": "raw", "content": "actual source", "section_id": "s"}
                        ],
                    }
                ),
            )
        ],
        "prefetch_trace": {"full_chunks": 1, "tool_calls": 2},
    }
    result = await runtime.investigate_fields(state)
    assert calls[0] == ["f0", "f1", "f2", "f3"]
    assert calls[1:] == ([["f3"]] if omit_once else [])
    assert all(row.status == "supported" for row in result["field_results"])
    assert result["field_budget"]["tool_calls"] == 2
    assert result["field_budget"]["max_model_calls"] == 16
    assert result["field_budget"]["max_tool_calls"] == 12
    assert result["task_trace"][0]["mode"] == "prefetched_document_batch"
