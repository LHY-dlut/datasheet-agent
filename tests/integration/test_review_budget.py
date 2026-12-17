"""Run real agent/MCP dispatch across investigation and final-assessment budgets."""

from time import monotonic

import pytest
from fastmcp import FastMCP
from langchain.mcp import MCPAdapter
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage
from pydantic import Field

from datasheet_agent.agent import review_budget
from datasheet_agent.agent.review import ReviewRuntime
from datasheet_agent.config import Settings


class RecordingModel(FakeMessagesListChatModel):
    bindings: list[dict] = Field(default_factory=list)

    def bind_tools(self, tools, **kwargs):
        self.bindings.append(
            {
                "names": [t.name if hasattr(t, "name") else t["function"]["name"] for t in tools],
                "tool_choice": kwargs.get("tool_choice"),
            }
        )
        return self


def read_call(call_id="read", **extra):
    return {
        "name": "get_evidence",
        "id": call_id,
        "args": {"chunk_id": "c1", "expected_document_id": "d1", **extra},
    }


def assessment(*, missing=False):
    items = [
        {
            "question": "Vgs(th) 最大值",
            "status": "supported",
            "fact": "Vgs(th) Max=1.5 V",
            "conclusion": "最大值为 1.5 V",
            "conditions": ["ID=250 µA"],
            "chunk_ids": ["c1"],
        }
    ]
    if missing:
        items.append(
            {
                "question": "第二个参数",
                "status": "failed",
                "fact": "",
                "conclusion": "预算不足，未完成查证",
                "conditions": [],
                "chunk_ids": [],
            }
        )
    return AIMessage(
        content="",
        tool_calls=[
            {
                "name": "DocumentAssessment",
                "id": "assessment",
                "args": {"items": items},
            }
        ],
    )


@pytest.fixture
def build_runtime():
    async def build(responses, *, tool_limit=12, model_limit=16):
        calls = []
        server = FastMCP("review-budget")

        @server.tool
        async def get_evidence(chunk_id: str, expected_document_id: str) -> dict:
            calls.append((chunk_id, expected_document_id))
            return {
                "document_id": expected_document_id,
                "evidence": {"chunk_id": chunk_id, "content": "Vgs(th) Max=1.5 V; ID=250 µA"},
            }

        async with MCPAdapter(server) as adapter:
            tools = await adapter.list_tools()
        settings = Settings(
            _env_file=None, review_max_tool_calls=tool_limit, review_max_model_calls=model_limit
        )
        model = RecordingModel(responses=responses)
        return ReviewRuntime(settings, model, {t.name: t for t in tools}), calls, model

    return build


async def run_document(runtime):
    state = {
        "question": "014030100118 查询 Vgs(th) 最大值",
        "documents": [{"document_id": "d1", "file_name": "a.pdf"}],
        "deadline": monotonic() + 30,
    }
    return runtime.finalize(await runtime.investigate(state))["response"]


async def test_document_can_submit_cited_results_at_investigation_deadline(
    build_runtime, monkeypatch
):
    runtime, calls, model = await build_runtime(
        [AIMessage(content="", tool_calls=[read_call()]), assessment(missing=True)]
    )
    # 完成第一次原文读取后推进查证时钟，保留外层请求的收尾时间。
    # 推过查证阶段但不越过收尾截止；原+60连收尾也过期，测试只靠1ms调度偶然通过。
    monkeypatch.setattr(review_budget, "monotonic", lambda: monotonic() + (20 if calls else 0))
    response = await run_document(runtime)
    assert response.status == "partial"
    assert [item.status for item in response.items] == ["supported", "failed"]
    assert response.items[0].evidence_ids == ["d1:c1"]
    assert "查证时间已用完" in response.warnings[0]
    assert model.bindings[-1]["names"] == ["DocumentAssessment"]


@pytest.mark.parametrize("limit", ["tool", "model"])
async def test_limit_switches_to_assessment_only_without_losing_supported_result(
    build_runtime, limit
):
    runtime, calls, model = await build_runtime(
        [AIMessage(content="", tool_calls=[read_call()]), assessment()],
        tool_limit=1 if limit == "tool" else 12,
        model_limit=1 if limit == "model" else 16,
    )
    response = await run_document(runtime)
    assert response.status == "answered"
    assert response.items[0].evidence_ids == ["d1:c1"]
    assert len(calls) == 1
    assert model.bindings[-1] == {
        "names": ["DocumentAssessment"],
        "tool_choice": "any",
    }


async def test_parallel_batch_cannot_execute_past_tool_limit(build_runtime):
    runtime, calls, _ = await build_runtime(
        [
            AIMessage(content="", tool_calls=[read_call("r1"), read_call("r2"), read_call("r3")]),
            assessment(),
        ],
        tool_limit=1,
    )
    response = await run_document(runtime)
    assert len(calls) == 1
    assert response.status == "answered"
    assert len(response.evidence) == 1


async def test_budget_retains_completed_items_and_reports_unfinished_items(build_runtime):
    runtime, calls, _ = await build_runtime(
        [AIMessage(content="", tool_calls=[read_call()]), assessment(missing=True)],
        tool_limit=1,
    )
    response = await run_document(runtime)
    assert response.status == "partial"
    assert [i.status for i in response.items] == ["supported", "failed"]
    assert response.items[0].evidence_ids == ["d1:c1"]
    assert response.items[1].evidence_ids == []
    assert "工具调用预算耗尽" in response.warnings[0]
    assert len(calls) == 1


async def test_invalid_arguments_do_not_consume_execution_budget(build_runtime):
    runtime, calls, model = await build_runtime(
        [
            AIMessage(content="", tool_calls=[read_call(unexpected="invalid")]),
            AIMessage(content="", tool_calls=[read_call("fixed")]),
            assessment(),
        ],
        tool_limit=1,
    )
    response = await run_document(runtime)
    assert response.status == "answered"
    assert len(calls) == 1
    assert "get_evidence" in model.bindings[1]["names"]
    assert model.bindings[2]["names"] == ["DocumentAssessment"]


async def test_final_assessment_has_one_schema_correction_attempt(build_runtime):
    runtime, calls, model = await build_runtime(
        [
            AIMessage(content="", tool_calls=[read_call()]),
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "DocumentAssessment",
                        "id": "bad",
                        "args": {"items": []},
                    }
                ],
            ),
            assessment(),
        ],
        tool_limit=1,
    )
    response = await run_document(runtime)
    assert response.status == "answered"
    assert len(calls) == 1 and len(model.bindings) == 3
    assert all(b["names"] == ["DocumentAssessment"] for b in model.bindings[1:])


async def test_model_ignoring_finish_instruction_cannot_resume_tools_or_loop_forever(build_runtime):
    runtime, calls, model = await build_runtime(
        [AIMessage(content="", tool_calls=[read_call()])],
        tool_limit=1,
    )
    response = await run_document(runtime)
    assert response.status == "failed"
    assert len(calls) == 1
    assert len(model.bindings) == 3  # One investigation call, two final attempts.
    assert "两次结果提交仍未完成" in response.warnings[0]
    assert "图安全上限" not in response.warnings[0]


async def test_twelve_sequential_tool_calls_have_room_for_final_assessment(build_runtime):
    runtime, calls, model = await build_runtime(
        [
            *(AIMessage(content="", tool_calls=[read_call(f"r{i}")]) for i in range(12)),
            assessment(),
        ],
    )
    response = await run_document(runtime)
    assert response.status == "answered"
    assert len(calls) == 12
    assert len(model.bindings) == 13


async def test_reused_agent_gets_a_fresh_budget_for_each_document_invocation(build_runtime):
    runtime, calls, _ = await build_runtime(
        [AIMessage(content="", tool_calls=[read_call()]), assessment()],
        tool_limit=1,
    )
    first = await run_document(runtime)
    second = await run_document(runtime)
    assert first.status == second.status == "answered"
    assert len(calls) == 2
