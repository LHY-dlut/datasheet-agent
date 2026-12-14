"""复杂多册预读复用真实章节与既有额度，不把候选摘要登记为完整正文。"""

from dataclasses import asdict
from time import monotonic

import pytest

from datasheet_agent.agent.field_models import QuestionPlan
from datasheet_agent.agent.field_workflow import FieldBudget, FieldRuntime, evidence_registry
from datasheet_agent.config import Settings


class Tool:
    def __init__(self, body):
        self.body = body
        self.calls = []

    async def ainvoke(self, call):
        self.calls.append(call)
        return self.body


def setup():
    search = Tool(
        {
            "document_id": "doc",
            "results": [
                {
                    "query_id": "plan-0",
                    "evidence": [{"chunk_id": "summary", "section_id": "s", "excerpt": "摘要"}],
                }
            ],
        }
    )
    read = Tool(
        {
            "document_id": "doc",
            "blocks": [{"chunk_id": "full", "content": "真实正文", "section_id": "s"}],
            "next_cursor": "more",
        }
    )
    runtime = FieldRuntime(
        Settings(_env_file=None),
        None,
        None,
        None,
        {"search_evidence": search, "read_document_sections": read},
        "",
    )
    state = {
        "document_id": "doc",
        "field_plan": QuestionPlan.model_validate(
            {
                "fields": [
                    {"id": f"f{i}", "question": f"参数{i}", "evidence_group": "table"}
                    for i in range(4)
                ]
            }
        ),
        "field_budget": asdict(FieldBudget(max_tool_calls=12, max_model_calls=16)),
        "deadline": monotonic() + 30,
        "coalesce_ready": True,
    }
    return runtime, state, search, read


async def test_prefetch_groups_queries_and_shares_only_actual_raw_content_with_charged_budget():
    runtime, state, search, read = setup()
    result = await runtime.seed_plan_reads(state)
    assert len(search.calls) == len(read.calls) == 1
    assert {q["query"] for q in search.calls[0]["args"]["queries"]} == {
        f"参数{i}" for i in range(4)
    }
    assert search.calls[0]["args"]["rerank"] is False
    assert read.calls[0]["args"]["section_ids"] == ["s"]
    assert result["field_budget"]["tool_calls"] == 2
    assert state["field_budget"]["tool_calls"] == 0
    seen, full = evidence_registry(result["group_messages"], "doc")
    assert "summary" in seen and full == {"full"}
    assert result["prefetch_trace"]["has_more"] is True
    assert result["prefetch_trace"]["group_sections"] == {"table": ["s"]}


async def test_prefetch_rejects_other_document_and_preserves_consumed_attempt():
    runtime, state, search, read = setup()
    read.body["document_id"] = "other"
    result = await runtime.seed_plan_reads(state)
    assert result["prefetch_trace"]["error"] == "ValueError"
    assert result["field_budget"]["tool_calls"] == 2
    assert not evidence_registry(result["group_messages"], "doc")[1]


@pytest.mark.parametrize("change", ["simple", "no_quota", "already_read"])
async def test_prefetch_does_not_repeat_work_or_consume_scarce_simple_request_budget(change):
    runtime, state, search, read = setup()
    if change == "simple":
        state["coalesce_ready"] = False
    elif change == "no_quota":
        state["field_budget"]["max_tool_calls"] = 5
    else:
        state["group_messages"] = [object()]
    assert await runtime.seed_plan_reads(state) is state
    assert not search.calls and not read.calls
