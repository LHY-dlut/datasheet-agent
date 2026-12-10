"""按册任务隔离、共读、超时保留与模型收尾的离线契约。"""

import asyncio
import json
from time import monotonic
from unittest.mock import AsyncMock

import pytest
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.tools import StructuredTool
from pydantic import Field

from datasheet_agent.agent.evidence_cache import read_once, request_reads
from datasheet_agent.agent.field_models import FieldResult, QuestionPlan
from datasheet_agent.agent.review import ReviewRuntime
from datasheet_agent.agent.review_budget import ReviewBudget
from datasheet_agent.agent.review_models import Evidence, Item
from datasheet_agent.agent.review_planning import ReviewPlan
from datasheet_agent.config import Settings


class ToolModel(FakeMessagesListChatModel):
    calls: list[str] = Field(default_factory=list)

    def bind_tools(self, tools, **kwargs):
        return self

    async def _agenerate(self, messages, **kwargs):
        self.calls.append(messages[1].text)
        return await super()._agenerate(messages, **kwargs)


def reply(name, args, ident):
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": ident}])


def finding(ident, value):
    return {
        "field_id": ident,
        "question": ident,
        "status": "supported",
        "fact": value,
        "conclusion": "",
        "conditions": [],
        "chunk_ids": ["c1"],
    }


@pytest.mark.parametrize("preplanned", [False, True])
async def test_scoped_plans_share_a_table_without_generating_foreign_model_missing(preplanned):
    calls = []

    async def get_evidence(chunk_id: str, expected_document_id: str) -> dict:
        calls.append(expected_document_id)
        return {
            "document_id": expected_document_id,
            "evidence": {"chunk_id": chunk_id, "content": "min 4 V; max 36 V"},
        }

    tool = StructuredTool.from_function(coroutine=get_evidence, description="read")
    messages = []
    documents, plans = [], []
    for doc in ["a", "b"]:
        documents.append({"document_id": doc, "file_name": doc + ".pdf"})
        plans.append(
            {
                "document_id": doc,
                "plan": {
                    "fields": [
                        {"id": doc + "_min", "question": doc + " min", "evidence_group": "supply"},
                        {"id": doc + "_max", "question": doc + " max", "evidence_group": "supply"},
                    ]
                },
            }
        )
        messages.extend(
            [
                reply(
                    "get_evidence", {"chunk_id": "c1", "expected_document_id": doc}, doc + "_read"
                ),
                reply(
                    "FieldAssessment",
                    {"items": [finding(doc + "_min", "4 V"), finding(doc + "_max", "36 V")]},
                    doc + "_done",
                ),
            ]
        )
    if not preplanned:
        messages.insert(0, reply("ReviewPlan", {"documents": plans}, "plan"))
    model = ToolModel(responses=messages)
    runtime = ReviewRuntime(
        Settings(_env_file=None, review_planning_enabled=True), model, {"get_evidence": tool}
    )
    result = await runtime.investigate(
        {
            "question": "A and B min/max?",
            "documents": documents,
            "deadline": monotonic() + 60,
            **(
                {"review_plan": ReviewPlan.model_validate({"documents": plans})}
                if preplanned
                else {}
            ),
        }
    )
    assert calls == ["a", "b"]
    assert len(result["items"]) == 4
    assert all(item.status == "supported" for item in result["items"])
    assert all(len(trace["groups"]) == 1 for trace in result["document_trace"])
    worker_calls = [message for message in model.calls if '"fields":' in message]
    assert "b_min" not in worker_calls[0] and "a_min" not in worker_calls[2]


async def test_planned_document_timeout_keeps_verified_prior_group(monkeypatch):
    from datasheet_agent.agent import field_workflow

    async def run(state):
        state["progress"].update(
            {
                "field_results": [
                    FieldResult(
                        field_id="done",
                        question="done",
                        status="supported",
                        fact="4 V",
                        chunk_ids=["c1"],
                    )
                ],
                "messages": [
                    ToolMessage(
                        content=json.dumps(
                            {"document_id": "a", "evidence": {"chunk_id": "c1", "content": "4 V"}}
                        ),
                        name="get_evidence",
                        tool_call_id="r",
                    )
                ],
            }
        )
        await asyncio.sleep(10)

    worker = AsyncMock()
    worker.investigate_fields.side_effect = run
    monkeypatch.setattr(field_workflow, "make_field_runtime", lambda *args: worker)
    runtime = ReviewRuntime(Settings(_env_file=None), None, {})
    result = await runtime.check_document(
        {
            "document": {"document_id": "a", "file_name": "a.pdf"},
            "question": "q",
            "deadline": monotonic() + 0.03,
            "plan": QuestionPlan.model_validate(
                {
                    "fields": [
                        {"id": "done", "question": "done"},
                        {"id": "pending", "question": "pending"},
                    ]
                }
            ),
        }
    )
    assert [item.status for item in result["items"]] == ["supported", "failed"]
    assert result["items"][0].evidence_ids == ["a:c1"]
    assert len(result["evidence"]) == 1


async def test_read_cache_deduplicates_concurrent_read_but_isolates_document_and_options():
    execute = AsyncMock(
        return_value=ToolMessage(content="raw", name="get_evidence", tool_call_id="original")
    )

    def call(doc, ident, rows=100):
        return {
            "name": "get_evidence",
            "id": ident,
            "args": {"expected_document_id": doc, "chunk_id": "c", "max_table_rows": rows},
        }

    with request_reads():
        a, b = await asyncio.gather(
            read_once(call("a", "1"), execute), read_once(call("a", "2"), execute)
        )
        assert b.tool_call_id == "2" and a is not b
        await read_once(call("b", "3"), execute)
        await read_once(call("a", "4", 500), execute)
        assert execute.await_count == 3
    with request_reads():
        await read_once(call("a", "5"), execute)
    assert execute.await_count == 4


async def test_slow_model_is_cancelled_before_reserved_finalization_deadline():
    class SlowFirst(ToolModel):
        attempts: int = 0

        async def _agenerate(self, messages, **kwargs):
            self.attempts += 1
            if self.attempts == 1:
                await asyncio.sleep(5)
            return await super()._agenerate(messages, **kwargs)

    answer = reply(
        "DocumentAssessment",
        {
            "items": [
                {
                    "question": "q",
                    "status": "failed",
                    "fact": "",
                    "conclusion": "尚未完成",
                    "conditions": [],
                    "chunk_ids": [],
                }
            ]
        },
        "end",
    )
    model = SlowFirst(responses=[answer])
    runtime = ReviewRuntime(Settings(_env_file=None), model, {})
    now = monotonic()
    budget = ReviewBudget(
        max_tool_calls=5,
        max_model_calls=5,
        investigation_deadline=now + 0.05,
        finalization_deadline=now + 1,
    )
    result = await runtime.build_agent().ainvoke(
        {"messages": [HumanMessage(content="q")]}, context=budget
    )
    assert result["structured_response"].items[0].status == "failed"
    assert model.attempts == 2 and budget.final_calls == 1
    assert "模型调用" in budget.stop_reason
    assert monotonic() - now < 1


def test_review_plan_rejects_unowned_comparison_and_duplicate_ids():
    plan = {"documents": [{"document_id": "a", "plan": {"fields": [{"id": "a", "question": "q"}]}}]}
    with pytest.raises(ValueError, match="未知字段"):
        ReviewPlan.model_validate(
            {
                **plan,
                "comparisons": [{"id": "cmp", "question": "compare", "field_ids": ["foreign"]}],
            }
        )


async def test_expired_request_does_not_submit_a_planner_call():
    runtime = ReviewRuntime(Settings(_env_file=None, review_planning_enabled=True), None, {})
    runtime.planner = AsyncMock()
    result = await runtime.investigate(
        {
            "question": "compare",
            "deadline": monotonic() - 1,
            "documents": [{"document_id": doc, "file_name": doc + ".pdf"} for doc in ["a", "b"]],
        }
    )
    runtime.planner.ainvoke.assert_not_awaited()
    assert result["planning_trace"]["error"] == "TimeoutError"
    assert all(item.status == "failed" for item in result["items"])


async def test_planned_aggregate_delivers_requested_intersection_with_source_citations():
    plans, items, evidence, intervals = [], [], [], []
    for doc, low in [("a", "4"), ("b", "4.5")]:
        key = doc + "_range"
        ident = doc + ":" + key
        fact = low + "–36 V"
        plans.append({"document_id": doc, "plan": {"fields": [{"id": key, "question": "range"}]}})
        items.append(
            Item(
                id=ident,
                target=doc,
                document_ids=[doc],
                question="range",
                status="supported",
                fact=fact,
                evidence_ids=[doc + ":c"],
            )
        )
        evidence.append(
            Evidence(
                id=doc + ":c", document_id=doc, file_name=doc + ".pdf", chunk_id="c", quote=fact
            )
        )
        intervals.append(
            {
                "lower": {"item_id": ident, "value": low, "quote": fact},
                "upper": {"item_id": ident, "value": "36", "quote": fact},
                "unit": "V",
                "scope": "recommended single supply",
            }
        )
    plan = ReviewPlan.model_validate(
        {
            "documents": plans,
            "comparisons": [
                {
                    "id": "common",
                    "question": "intersection of supply ranges?",
                    "field_ids": ["a_range", "b_range"],
                }
            ],
        }
    )
    model = ToolModel(
        responses=[
            reply(
                "DerivedAssessment",
                {
                    "items": [
                        {
                            "task_id": "common",
                            "status": "supported",
                            "operation": "interval_intersection",
                            "source_item_ids": [i.id for i in items],
                            "conclusion": "",
                            "conditions": [],
                            "intervals": intervals,
                        }
                    ]
                },
                "derive",
            )
        ]
    )
    runtime = ReviewRuntime(Settings(_env_file=None), model, {})
    state = {
        "review_plan": plan,
        "items": items,
        "evidence": evidence,
        "question": "intersection of operating supply ranges?",
        "deadline": monotonic() + 20,
    }
    result = await runtime.aggregate(state)
    response = runtime.finalize({**state, **result})["response"]
    assert response.status == "answered"
    assert "4.5–36 V" in response.answer
    assert response.items[-1].evidence_ids == ["a:c", "b:c"]
    assert result["synthesis_trace"]["derivation_methods"] == {"common": "program"}
    assert model.calls == []
