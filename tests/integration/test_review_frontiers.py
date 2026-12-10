"""多册查证按依赖层推进；关键前置能完成取证，同时保持整册调用上限。"""

import json
from dataclasses import asdict
from time import monotonic

from langchain_core.messages import ToolMessage

from datasheet_agent.agent.field_models import QuestionPlan
from datasheet_agent.agent.field_workflow import FieldBudget, FieldRuntime
from datasheet_agent.config import Settings


class Worker:
    def __init__(self, ambiguous=()):
        self.calls = []
        self.ambiguous = set(ambiguous)

    async def astream(self, state, config, *, context, stream_mode):
        fields = json.loads(state["messages"][0].text)["fields"]
        ids = [f["id"] for f in fields]
        self.calls.append(ids)
        if ids == ["gate"]:
            assert context.max_tool_calls >= 4
            assert context.hard_model_limit >= 4
            assert context.evidence_reserve >= 1
        context.tool_calls += 3
        context.model_calls += 3
        assert context.tool_calls <= context.max_tool_calls
        assert context.model_calls <= context.hard_model_limit
        yield {
            "tools": {
                "messages": [
                    ToolMessage(
                        content=json.dumps(
                            {
                                "document_id": "doc",
                                "evidence": {"chunk_id": "chunk", "content": "source facts"},
                            }
                        ),
                        name="get_evidence",
                        tool_call_id="read-" + ids[0],
                    )
                ]
            }
        }
        yield {
            "model": {
                "structured_response": {
                    "items": [
                        {
                            "field_id": key,
                            "question": key,
                            "status": "ambiguous" if key in self.ambiguous else "supported",
                            "fact": key,
                            "conclusion": "",
                            "conditions": [],
                            "chunk_ids": ["chunk"],
                        }
                        for key in ids
                    ]
                }
            }
        }


async def run(fields, worker):
    runtime = FieldRuntime(
        Settings(_env_file=None, field_workflow_concurrency=1), None, worker, None, {}, ""
    )
    return await runtime.investigate_fields(
        {
            "document_id": "doc",
            "question": "q",
            "deadline": monotonic() + 90,
            "field_plan": QuestionPlan.model_validate({"fields": fields}),
            "field_budget": asdict(
                FieldBudget(max_tool_calls=12, max_model_calls=16, document_id="doc")
            ),
            "warnings": [],
            "coalesce_ready": True,
        }
    )


async def test_ten_fields_share_three_frontiers_and_prerequisite_floor_within_budget():
    fields = [
        {"id": "gate", "question": "is translator"},
        {"id": "pins", "question": "pins", "depends_on": ["gate"]},
    ]
    fields += [
        {
            "id": f"level{i}",
            "question": "level",
            "depends_on": ["gate", "pins"],
            "evidence_group": f"port{i}",
        }
        for i in range(4)
    ]
    fields += [
        {
            "id": f"feature{i}",
            "question": "feature",
            "depends_on": ["gate"],
            "evidence_group": f"function{i}",
        }
        for i in range(4)
    ]
    worker = Worker()
    result = await run(fields, worker)
    assert [len(c) for c in worker.calls] == [1, 5, 4]
    assert all(r.status == "supported" for r in result["field_results"])
    assert result["field_budget"]["tool_calls"] == 9
    assert result["field_budget"]["model_calls"] == 9


async def test_failed_branch_does_not_block_independent_ready_branch():
    worker = Worker(ambiguous={"a"})
    result = await run(
        [
            {"id": "a", "question": "uncertain package"},
            {"id": "b", "question": "independent fact"},
            {"id": "a_child", "question": "application", "depends_on": ["a"]},
            {"id": "b_child", "question": "calculation", "depends_on": ["b"]},
        ],
        worker,
    )
    assert {r.field_id: r.status for r in result["field_results"]} == {
        "a": "ambiguous",
        "b": "supported",
        "a_child": "ambiguous",
        "b_child": "supported",
    }
    assert not any("a_child" in call for call in worker.calls)
