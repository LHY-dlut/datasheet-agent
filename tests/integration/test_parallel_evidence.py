import asyncio
import json
from time import monotonic
from typing import Any

from langchain_core.messages import HumanMessage, ToolMessage

from datasheet_agent.agent.field_models import QuestionPlan
from datasheet_agent.agent.field_workflow import FieldRuntime
from datasheet_agent.agent.review import ReviewDocument, ReviewRuntime, State
from datasheet_agent.agent.review_models import Evidence, Item
from datasheet_agent.config import Settings


async def test_document_subgraphs_overlap_and_keep_timed_out_document():
    both_started = asyncio.Event()
    started = []

    class Runtime(ReviewRuntime):
        async def prepare(self, state: State) -> dict[str, Any]:
            return {
                "documents": [
                    {"document_id": "slow", "file_name": "slow.pdf"},
                    {"document_id": "fast", "file_name": "fast.pdf"},
                ]
            }

        async def investigate_document(self, document: ReviewDocument, state: State):
            doc = document["document_id"]
            started.append(doc)
            if len(started) == 2:
                both_started.set()
            await asyncio.wait_for(both_started.wait(), timeout=1)
            if doc == "slow":
                await asyncio.sleep(30)
            evidence = Evidence(
                id="fast:chunk-a",
                document_id=doc,
                file_name="fast.pdf",
                chunk_id="chunk-a",
                quote="VIL 0.4 V",
            )
            item = Item(
                id="fast:item",
                target="Fast model",
                document_ids=[doc],
                question="VIL",
                status="supported",
                fact="0.4 V",
                evidence_ids=[evidence.id],
            )
            return [item], {evidence.id: evidence}, []

        async def aggregate(self, state: State) -> dict[str, Any]:
            assert [item.status for item in state["items"]] == ["failed", "supported"]
            return {}

    runtime = Runtime(
        Settings(_env_file=None, review_document_concurrency=2, review_planning_enabled=False),
        None,
        {},
    )
    result = await runtime.graph().ainvoke({"question": "VIL？", "deadline": monotonic() + 5.4})
    response = result["response"]
    assert response.status == "partial"
    assert "slow.pdf" in response.answer and "0.4 V" in response.answer
    assert [item.document_id for item in response.evidence] == ["fast"]
    assert [row["error"] for row in result["document_trace"]] == ["查证超时", None]


async def test_field_subgraphs_overlap_then_run_dependents_with_request_budget():
    two_active = asyncio.Event()
    seen = []
    plan = QuestionPlan.model_validate(
        {
            "fields": [
                {"id": "a", "question": "first"},
                {"id": "b", "question": "second"},
                {"id": "c", "question": "dependent", "depends_on": ["a", "b"]},
            ]
        }
    )

    class Planner:
        async def ainvoke(self, state, config):
            return {"structured_response": plan}

    class Worker:
        async def astream(self, state, config, *, context, stream_mode):
            payload = json.loads(state["messages"][0].text)
            key = payload["fields"][0]["id"]
            seen.append(key)
            if key in {"a", "b"}:
                if len(seen) == 2:
                    two_active.set()
                await asyncio.wait_for(two_active.wait(), timeout=1)
            else:
                assert {p["field_id"] for p in payload["dependencies"]} == {"a", "b"}
            context.tool_calls += 1
            context.model_calls += 2
            doc = context.document_id
            chunk = "chunk-" + key
            yield {
                "tools": {
                    "messages": [
                        ToolMessage(
                            content=json.dumps(
                                {
                                    "document_id": doc,
                                    "evidence": {
                                        "chunk_id": chunk,
                                        "content": "evidence",
                                    },
                                }
                            ),
                            name="get_evidence",
                            tool_call_id=key,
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
                                "status": "supported",
                                "fact": key,
                                "conclusion": "",
                                "conditions": [],
                                "chunk_ids": [chunk],
                            }
                        ]
                    }
                }
            }

    settings = Settings(_env_file=None, field_workflow_concurrency=2)
    graph = FieldRuntime(settings, Planner(), Worker(), None, {}, "").graph()
    result = await graph.ainvoke({"messages": [HumanMessage(content="document_id=abc question")]})
    trace = result["field_trace"]
    assert seen[-1] == "c" and set(seen[:2]) == {"a", "b"}
    assert {task["field_id"] for task in trace["subgraphs"][:2]} == {"a", "b"}
    assert trace["subgraphs"][-1]["field_id"] == "c"
    assert trace["status"] == "answered"
    assert trace["budget"]["tool_calls"] == 3 and trace["budget"]["model_calls"] == 6


async def test_prerequisite_reserves_budget_for_full_evidence_before_releasing_dependents():
    class EvidenceReader:
        async def ainvoke(self, call):
            return {
                "document_id": "doc",
                "evidence": {
                    "chunk_id": call["args"]["chunk_id"],
                    "content": "unabridged source",
                },
            }

    plan = QuestionPlan.model_validate(
        {
            "fields": [
                {"id": "package", "question": "package"},
                {"id": "pin", "question": "pin", "depends_on": ["package"]},
                {"id": "limit", "question": "limit", "depends_on": ["package"]},
            ]
        }
    )

    class Planner:
        async def ainvoke(self, state, config):
            return {"structured_response": plan}

    class Worker:
        async def astream(self, state, config, *, context, stream_mode):
            key = json.loads(state["messages"][0].text)["fields"][0]["id"]
            if key == "package":
                # 三字段共8次工具额度，前置字段加权后有4次，其中1次专用于补读。
                assert context.max_tool_calls == 4 and context.investigation_tool_limit == 3
                context.tool_calls = context.investigation_tool_limit
                context.stop_reason = "工具调用预算耗尽"
            else:
                context.tool_calls = 1
            chunk = f"chunk-{key}"
            yield {
                "tools": {
                    "messages": [
                        ToolMessage(
                            content=json.dumps(
                                {
                                    "document_id": "doc",
                                    "results": [
                                        {
                                            "evidence": [{"chunk_id": chunk, "excerpt": "result"}],
                                        }
                                    ],
                                }
                            ),
                            tool_call_id=key,
                            name="search_evidence",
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
                                "status": "supported",
                                "fact": key,
                                "conclusion": "",
                                "conditions": [],
                                "chunk_ids": [chunk],
                            }
                        ]
                    }
                }
            }

    settings = Settings(
        _env_file=None, field_workflow_concurrency=2, field_workflow_max_tool_calls=8
    )
    runtime = FieldRuntime(
        settings, Planner(), Worker(), None, {"get_evidence": EvidenceReader()}, ""
    )
    result = await runtime.graph().ainvoke(
        {"messages": [HumanMessage(content="document_id=doc q")]}
    )
    trace = result["field_trace"]
    assert trace["status"] == "answered"
    assert trace["subgraphs"][0]["tool_calls"] == 4
    assert trace["budget"]["tool_calls"] == 8
