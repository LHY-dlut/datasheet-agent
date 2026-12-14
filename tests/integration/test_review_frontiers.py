"""多册查证按依赖层推进；关键前置能完成取证，同时保持整册调用上限。"""

import json
from dataclasses import asdict
from time import monotonic

from langchain_core.messages import ToolMessage

from datasheet_agent.agent.field_models import QuestionPlan
from datasheet_agent.agent.field_workflow import FieldBudget, FieldRuntime
from datasheet_agent.config import Settings


class Worker:
    def __init__(self, ambiguous=(), tool_cost=3):
        self.calls = []
        self.ambiguous = set(ambiguous)
        self.tool_cost = tool_cost

    async def astream(self, state, config, *, context, stream_mode):
        fields = json.loads(state["messages"][0].text)["fields"]
        ids = [f["id"] for f in fields]
        self.calls.append(ids)
        if ids == ["gate"]:
            assert context.max_tool_calls >= 4
            assert context.hard_model_limit >= 4
            assert context.evidence_reserve >= 1
        context.tool_calls += self.tool_cost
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


async def run(fields, worker, *, tools=12, models=16):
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
                FieldBudget(max_tool_calls=tools, max_model_calls=models, document_id="doc")
            ),
            "warnings": [],
            "coalesce_ready": True,
        }
    )


async def test_ten_fields_share_evidence_groups_and_prerequisite_floor_within_budget():
    fields = [
        {"id": "gate", "question": "is translator"},
        {"id": "pins", "question": "pins", "depends_on": ["gate"]},
    ]
    fields += [
        {
            "id": f"level{i}",
            "question": "level",
            "depends_on": ["gate", "pins"],
            "evidence_group": "electrical_table",
        }
        for i in range(4)
    ]
    fields += [
        {
            "id": f"feature{i}",
            "question": "feature",
            "depends_on": ["gate"],
            "evidence_group": "functional_description",
        }
        for i in range(4)
    ]
    worker = Worker()
    result = await run(fields, worker)
    assert [len(c) for c in worker.calls] == [1, 1, 4, 4]
    assert all(r.status == "supported" for r in result["field_results"])
    assert result["field_budget"]["tool_calls"] == 12
    assert result["field_budget"]["model_calls"] == 12


async def test_same_frontier_keeps_different_sections_apart_and_groups_same_table():
    fields = [
        {"id": "direction", "question": "direction", "evidence_group": "function"},
        {"id": "pins", "question": "pins", "evidence_group": "pinout"},
        {"id": "vil", "question": "VIL", "evidence_group": "electrical"},
        {"id": "vih", "question": "VIH", "evidence_group": "electrical"},
    ]
    worker = Worker()
    result = await run(fields, worker)
    assert worker.calls == [["vil", "vih"], ["direction"], ["pins"]]
    assert [r.field_id for r in result["field_results"]] == [f["id"] for f in fields]
    assert all(r.status == "supported" for r in result["field_results"])


async def test_small_group_can_search_then_read_before_final_submission():
    class SmallWorker(Worker):
        def __init__(self):
            super().__init__(tool_cost=2)

        async def astream(self, state, config, *, context, stream_mode):
            assert context.max_tool_calls == 2
            assert context.investigation_tool_limit == 2
            async for update in super().astream(
                state, config, context=context, stream_mode=stream_mode
            ):
                yield update

    worker = SmallWorker()
    result = await run(
        [
            {"id": "pins", "question": "pins", "evidence_group": "pinout"},
            {"id": "levels", "question": "levels", "evidence_group": "electrical"},
            {"id": "mode", "question": "mode", "evidence_group": "function"},
        ],
        worker,
        tools=6,
        models=9,
    )
    assert all(r.status == "supported" for r in result["field_results"])
    assert result["field_budget"]["tool_calls"] == 6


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
