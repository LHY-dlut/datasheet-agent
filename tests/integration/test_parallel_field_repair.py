"""并行查证最多补一轮缺项，继承原文和已用预算，不重做已完成字段。"""

import json
from collections import Counter
from dataclasses import asdict
from time import monotonic

from langchain_core.messages import ToolMessage

from datasheet_agent.agent.field_models import QuestionPlan
from datasheet_agent.agent.field_workflow import FieldBudget, FieldRuntime
from datasheet_agent.config import Settings


class MissingOnce:
    def __init__(self, always_missing=False):
        self.calls = Counter()
        self.always_missing = always_missing
        self.context_sizes = []

    async def astream(self, state, config, *, context, stream_mode):
        fields = json.loads(state["messages"][0].text)["fields"]
        for field in fields:
            key = field["id"]
            self.calls[key] += 1
            self.context_sizes.append((key, len(state["messages"])))
            context.model_calls += 1
            chunk = "chunk-" + key
            context.tool_calls += 1
            yield {
                "tools": {
                    "messages": [
                        ToolMessage(
                            content=json.dumps(
                                {
                                    "document_id": "doc",
                                    "evidence": {
                                        "chunk_id": chunk,
                                        "content": key + " source",
                                    },
                                }
                            ),
                            name="get_evidence",
                            tool_call_id=chunk + str(self.calls[key]),
                        )
                    ]
                }
            }
            missing = key == "b" and (self.always_missing or self.calls[key] == 1)
            yield {
                "model": {
                    "structured_response": {
                        "items": []
                        if missing
                        else [
                            {
                                "field_id": key,
                                "status": "supported",
                                "fact": key,
                                "chunk_ids": [chunk],
                                "conditions": [],
                                "conclusion": "",
                            }
                        ]
                    }
                }
            }


async def run(worker, *, tools=12, models=12):
    plan = QuestionPlan.model_validate(
        {
            "fields": [
                {"id": "a", "question": "a"},
                {"id": "b", "question": "b"},
                {"id": "c", "question": "c", "depends_on": ["b"]},
            ]
        }
    )
    runtime = FieldRuntime(
        Settings(_env_file=None, field_workflow_concurrency=2), None, worker, None, {}, ""
    )
    return await runtime.investigate_fields(
        {
            "document_id": "doc",
            "question": "a b c",
            "field_plan": plan,
            "deadline": monotonic() + 30,
            "warnings": [],
            "repair_used": False,
            "field_budget": asdict(FieldBudget(max_tool_calls=tools, max_model_calls=models)),
        }
    )


async def test_parallel_repair_keeps_supported_sibling_and_unblocks_dependent():
    worker = MissingOnce()
    result = await run(worker)
    assert all(row.status == "supported" for row in result["field_results"])
    assert worker.calls == {"a": 1, "b": 2, "c": 1}
    assert result["repair_used"] is True
    assert result["field_budget"]["tool_calls"] == 4
    assert result["field_budget"]["model_calls"] == 4
    assert next(size for key, size in reversed(worker.context_sizes) if key == "b") > 1


async def test_parallel_repair_is_bounded_and_does_not_hide_unfinished_fields():
    worker = MissingOnce(always_missing=True)
    result = await run(worker)
    assert worker.calls == {"a": 1, "b": 2}
    assert [r.status for r in result["field_results"]] == ["supported", "failed", "ambiguous"]
    assert result["repair_used"] is True


async def test_parallel_repair_does_not_start_without_remaining_model_budget():
    worker = MissingOnce()
    result = await run(worker, models=2)
    assert worker.calls == {"a": 1, "b": 1}
    assert not result.get("repair_used", False)
