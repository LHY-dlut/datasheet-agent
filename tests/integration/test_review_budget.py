"""Run real agent/MCP dispatch across investigation and final-assessment budgets."""

import asyncio
from time import monotonic
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from fastmcp import FastMCP
from langchain.mcp import MCPAdapter
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, ToolMessage
from pydantic import Field

from datasheet_agent.agent.review import ReviewRuntime
from datasheet_agent.agent.review_budget import ReviewBudget, ReviewBudgetMiddleware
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


async def test_soft_time_limit_preserves_supported_items_for_final_submission(
    build_runtime, monkeypatch
):
    from datasheet_agent.agent import review_budget

    runtime, calls, model = await build_runtime(
        [AIMessage(content="", tool_calls=[read_call()]), assessment(missing=True)]
    )
    # 首条证据抵达后模拟耗尽查证时间；硬截止仍允许模型提交已完成项。
    monkeypatch.setattr(review_budget, "monotonic", lambda: monotonic() + (60 if calls else 0))
    response = await run_document(runtime)
    assert response.status == "partial"
    assert [item.status for item in response.items] == ["supported", "failed"]
    assert response.evidence[0].chunk_id == "c1" and len(calls) == 1
    assert model.bindings[-1]["names"] == ["DocumentAssessment"]
    assert "本册查证时间预算耗尽" in response.warnings[0]


async def test_real_tool_result_triggers_early_submission_with_remaining_soft_time(
    build_runtime, monkeypatch
):
    from datasheet_agent.agent import review_budget

    runtime, calls, model = await build_runtime(
        [AIMessage(content="", tool_calls=[read_call()]), assessment(missing=True)]
    )
    started = monotonic()
    # 模拟首轮模型和取证各用 8 秒，软时限约 19 秒。此时仍有查证时间，
    # 但不足再执行同样长的一轮，下一轮应带着真实来源直接提交。
    monkeypatch.setattr(
        review_budget, "monotonic", lambda: started + 8 * len(model.bindings) + 8 * bool(calls)
    )
    response = await run_document(runtime)
    assert model.bindings[-1]["names"] == ["DocumentAssessment"]
    assert [item.status for item in response.items] == ["supported", "failed"]
    assert response.evidence[0].id == "d1:c1"
    assert any("提前提交" in warning for warning in response.warnings)


async def test_admitted_model_can_finish_its_assessment_after_soft_deadline():
    budget = ReviewBudget(12, 16, investigation_deadline=monotonic() + 0.03)
    request = Mock(runtime=SimpleNamespace(context=budget))
    middleware = ReviewBudgetMiddleware(ReviewRuntime.contains_evidence)
    completed = object()

    async def model(_request):
        # 本轮正在写结果，跨过软截止但在硬截止前完成。
        await asyncio.sleep(0.07)
        return completed

    outcome = await asyncio.wait_for(middleware.awrap_model_call(request, model), 3)
    assert outcome is completed
    request.override.assert_not_called()
    assert budget.model_calls == 1 and budget.final_calls == 0


@pytest.mark.parametrize("evidence_reads,expected_final", [(0, 0), (1, 1)])
async def test_short_window_skips_extra_model_round_only_with_evidence(
    monkeypatch, evidence_reads, expected_final
):
    from datasheet_agent.agent import review_budget

    monkeypatch.setattr(review_budget, "monotonic", lambda: 100)
    budget = ReviewBudget(
        12, 16, investigation_deadline=105, last_model_seconds=8, evidence_reads=evidence_reads
    )
    request = Mock(runtime=SimpleNamespace(context=budget), messages=[])
    middleware = ReviewBudgetMiddleware(ReviewRuntime.contains_evidence)
    handler = AsyncMock()
    await middleware.awrap_model_call(request, handler)
    assert budget.final_calls == expected_final
    if expected_final:
        assert request.override.call_args.kwargs["tools"] == []
        handler.assert_awaited_once_with(request.override.return_value)
    else:
        request.override.assert_not_called()
        handler.assert_awaited_once_with(request)


@pytest.mark.parametrize(
    "doc_id,payload,has_evidence",
    [
        ("d1", {"evidence": {"chunk_id": "c1", "content": "原文"}}, True),
        ("d1", {"blocks": [{"chunk_id": "c1", "content": "正文"}]}, True),
        ("d1", {"results": [{"evidence": [{"chunk_id": "c1", "excerpt": "摘录"}]}]}, True),
        ("d1", {"results": [{"evidence": []}]}, False),
        ("d1", {"sections": [{"section_id": "s1"}]}, False),
        ("d2", {"evidence": {"chunk_id": "c1", "content": "其他手册"}}, False),
    ],
)
def test_early_submission_requires_actual_document_scoped_tool_content(
    doc_id, payload, has_evidence
):
    message = ToolMessage(
        content="ok",
        tool_call_id="tool",
        artifact={"structured_content": {"document_id": doc_id, **payload}},
    )
    assert ReviewRuntime.contains_evidence(message, "d1") == has_evidence


async def test_hard_deadline_during_submission_discloses_failure_without_claims():
    runtime = ReviewRuntime(Settings(_env_file=None), None, {})

    async def stalled_submission(*args, context, **kwargs):
        context.final_calls = 1
        context.evidence_reads = 2
        await asyncio.Event().wait()

    runtime.agent = SimpleNamespace(ainvoke=stalled_submission)
    document = {"document_id": "d1", "file_name": "test.pdf"}
    deadline = monotonic() + 0.05
    items, evidence, warnings = await asyncio.wait_for(
        runtime._investigate_before(document, {"question": "输入类型？"}, deadline), 3
    )
    assert len(items) == 1 and items[0].status == "failed"
    assert items[0].evidence_ids == [] and not evidence
    assert "结果提交超时" in warnings[0]


@pytest.mark.parametrize(
    ("synthesis_enabled", "expected_deadlines"),
    [(True, [130, 160, 190]), (False, [140, 180, 220])],
)
async def test_slow_first_document_leaves_time_for_later_documents_and_synthesis(
    monkeypatch, synthesis_enabled, expected_deadlines
):
    from datasheet_agent.agent import review

    runtime = ReviewRuntime(
        Settings(
            _env_file=None,
            review_synthesis_enabled=synthesis_enabled,
            review_synthesis_reserve_seconds=30,
        ),
        None,
        {},
    )
    clock = [100.0]
    deadlines = []
    monkeypatch.setattr(review, "monotonic", lambda: clock[0])

    async def investigate(document, state):
        deadlines.append(state["deadline"])
        if document["document_id"] == "1":
            clock[0] = state["deadline"]
            raise TimeoutError
        return [runtime.item(document, "引脚", status="not_applicable")], {}, []

    runtime.investigate_document = investigate
    documents = [{"document_id": str(i), "file_name": f"{i}.pdf"} for i in (1, 2, 3)]
    result = await runtime.investigate(
        {"question": "引脚", "deadline": 225, "documents": documents}
    )
    assert deadlines == expected_deadlines
    assert [item.status for item in result["items"]] == [
        "failed",
        "not_applicable",
        "not_applicable",
    ]
    assert "1.pdf" in result["answer"] and "3.pdf" in result["answer"]


async def test_document_concurrency_is_bounded_and_results_keep_input_order():
    runtime = ReviewRuntime(Settings(_env_file=None, review_document_concurrency=2), None, {})
    release_first = asyncio.Event()
    completion_order = []
    active = peak = 0

    async def investigate(document, state):
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        if document["document_id"] == "1":
            await release_first.wait()
        else:
            release_first.set()
        completion_order.append(document["document_id"])
        active -= 1
        return [runtime.item(document, "引脚", status="not_applicable")], {}, []

    runtime.investigate_document = investigate
    documents = [{"document_id": str(i), "file_name": f"{i}.pdf"} for i in (1, 2, 3)]
    result = await asyncio.wait_for(
        runtime.investigate(
            {"question": "引脚", "deadline": monotonic() + 30, "documents": documents}
        ),
        timeout=5,
    )
    assert peak == 2 and completion_order[0] == "2"
    assert [item.document_ids[0] for item in result["items"]] == ["1", "2", "3"]


async def test_neighbor_row_citation_is_hydrated_from_original_document():
    runtime = ReviewRuntime(Settings(_env_file=None), None, {})
    details = {
        "chunk_id": "anchor",
        "content": "锚点",
        "table": {"rows": [{"chunk_id": "c1", "row_text": "邻行摘要"}]},
    }
    runtime.agent = AsyncMock()
    runtime.agent.ainvoke.return_value = {
        "structured_response": assessment().tool_calls[0]["args"],
        "messages": [
            ToolMessage(
                name="get_evidence",
                content="ok",
                tool_call_id="read",
                artifact={"structured_content": {"document_id": "d1", "evidence": details}},
            )
        ],
    }
    runtime.tool = AsyncMock(
        return_value={
            "document_id": "d1",
            "evidence": {"chunk_id": "c1", "content": "邻行原文", "page": 3},
        }
    )
    response = await run_document(runtime)
    assert response.status == "answered"
    assert [(e.chunk_id, e.quote, e.page) for e in response.evidence] == [("c1", "邻行原文", 3)]
    assert runtime.tool.await_args.args[:2] == (
        "get_evidence",
        {"chunk_id": "c1", "expected_document_id": "d1"},
    )
