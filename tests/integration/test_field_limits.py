import asyncio
import json
from dataclasses import asdict
from time import monotonic

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from datasheet_agent.agent.field_models import FieldAssessment, FieldResult, QuestionPlan
from datasheet_agent.agent.field_workflow import FieldBudget, FieldRuntime
from datasheet_agent.config import Settings


async def test_failed_citation_keeps_raw_submission_and_distinguishes_unseen_from_unread():
    class Worker:
        async def astream(self, *args, **kwargs):
            yield {
                "tools": {
                    "messages": [
                        ToolMessage(
                            content=json.dumps(
                                {
                                    "document_id": "doc-1",
                                    "results": [
                                        {
                                            "evidence": [
                                                {"chunk_id": "seen", "excerpt": "source excerpt"}
                                            ]
                                        }
                                    ],
                                }
                            ),
                            name="search_evidence",
                            tool_call_id="search",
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
                                "status": "supported",
                                "fact": "claimed value",
                                "conclusion": "",
                                "conditions": [],
                                "chunk_ids": [chunk],
                            }
                            for key, chunk in [("a", "seen"), ("b", "unknown")]
                        ]
                    }
                }
            }

    runtime = FieldRuntime(Settings(_env_file=None), None, Worker(), None, {}, "")
    result = await runtime.investigate(
        {
            "document_id": "doc-1",
            "deadline": monotonic() + 10,
            "field_plan": QuestionPlan(
                fields=[{"id": "a", "question": "A"}, {"id": "b", "question": "B"}]
            ),
            "field_budget": asdict(
                FieldBudget(max_tool_calls=0, max_model_calls=4, document_id="doc-1")
            ),
            "worker_messages": [HumanMessage(content="q")],
            "warnings": [],
        }
    )
    assert all(item.status == "failed" and not item.fact for item in result["field_results"])
    audit = result["assessment_audit"]
    assert audit["submitted"]["items"][0]["fact"] == "claimed value"
    assert audit["citations"][0]["unseen_ids"] == []
    assert audit["citations"][0]["not_full_ids"] == ["seen"]
    assert audit["citations"][1]["unseen_ids"] == ["unknown"]


def packet(doc="doc-1", chunk="chunk-a"):
    return ToolMessage(
        content=json.dumps(
            {"document_id": doc, "evidence": {"chunk_id": chunk, "content": "VIL Max0.3VCC"}}
        ),
        name="get_evidence",
        tool_call_id="read",
    )


def assessment(chunk="chunk-a", key="a"):
    return FieldAssessment.model_validate(
        {
            "items": [
                {
                    "field_id": key,
                    "question": "VIL",
                    "status": "supported",
                    "fact": "Max0.3VCC",
                    "conclusion": "",
                    "conditions": [],
                    "chunk_ids": [chunk],
                }
            ]
        }
    )


async def test_timeout_preserves_prior_results_and_partial_tool_trace():
    class SlowWorker:
        async def astream(self, *args, **kwargs):
            yield {"tools": {"messages": [packet()]}}
            await asyncio.sleep(0.1)

    runtime = FieldRuntime(Settings(_env_file=None), None, SlowWorker(), None, {}, "")
    plan = QuestionPlan.model_validate(
        {"fields": [{"id": "a", "question": "已完成参数"}, {"id": "b", "question": "待查参数"}]}
    )
    result = await runtime.investigate(
        {
            "document_id": "doc-1",
            "deadline": monotonic() + 1.02,
            "field_plan": plan,
            "field_results": [
                FieldResult(
                    field_id="a",
                    question="已完成参数",
                    status="supported",
                    fact="Max0.3VCC",
                    chunk_ids=["chunk-a"],
                )
            ],
            "field_budget": asdict(
                FieldBudget(max_tool_calls=3, max_model_calls=3, document_id="doc-1")
            ),
            "worker_messages": [HumanMessage(content="q"), packet()],
            "warnings": [],
        }
    )
    assert [item.status for item in result["field_results"]] == ["supported", "failed"]
    assert result["messages"] and isinstance(result["messages"][0], ToolMessage)
    assert any("TimeoutError" in warning for warning in result["warnings"])


async def test_concurrent_runs_have_separate_document_scopes_and_budgets():
    class Planner:
        async def ainvoke(self, state, config):
            return {
                "messages": [*state["messages"], AIMessage(content="planned")],
                "structured_response": QuestionPlan.model_validate(
                    {"fields": [{"id": "a", "question": "VIL"}]}
                ),
            }

    class Worker:
        async def astream(self, state, config, *, context, stream_mode):
            await asyncio.sleep(0)
            context.model_calls += 1
            context.tool_calls += 1
            doc = context.document_id
            yield {"tools": {"messages": [packet(doc, "chunk-" + doc)]}}
            yield {"model": {"structured_response": assessment("chunk-" + doc)}}

    graph = FieldRuntime(Settings(_env_file=None), Planner(), Worker(), None, {}, "").graph()
    results = await asyncio.gather(
        *(
            graph.ainvoke({"messages": [HumanMessage(content="document_id=" + doc + " VIL?")]})
            for doc in ["doc-1", "doc-2"]
        )
    )
    for index, result in enumerate(results, 1):
        trace = result["field_trace"]
        assert trace["budget"]["document_id"] == f"doc-{index}"
        assert trace["budget"]["model_calls"] == trace["budget"]["tool_calls"] == 1
        assert trace["results"][0]["chunk_ids"] == [f"chunk-doc-{index}"]


def test_declared_unplanned_requests_cannot_claim_answered():
    runtime = FieldRuntime(Settings(_env_file=None), None, None, None, {}, "")
    result = runtime.finish(
        {
            "field_plan": QuestionPlan.model_validate(
                {"fields": [{"id": "a", "question": "VIL"}], "omitted_requests": ["完整寄存器表"]}
            ),
            "field_results": [
                FieldResult(
                    field_id="a",
                    question="VIL",
                    status="supported",
                    fact="Max0.3VCC",
                    chunk_ids=["chunk-a"],
                )
            ],
            "field_trace": {},
            "field_budget": {},
            "repair_used": False,
            "warnings": ["未纳入本轮查证：完整寄存器表"],
        }
    )
    assert result["field_trace"]["status"] == "partial"
    assert "完整寄存器表" in result["messages"][0].text
