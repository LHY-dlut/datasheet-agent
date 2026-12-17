"""Per-document call budgets with a bounded final assessment phase."""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from time import monotonic
from typing import Any, cast

from langchain.agents.middleware import (
    AgentMiddleware,
    AgentState,
    ModelRequest,
    ModelResponse,
    ToolCallRequest,
)
from langchain_core.messages import HumanMessage, ToolCall, ToolMessage
from langgraph.types import Command

from datasheet_agent.agent.evidence_cache import read_once

# Graph steps include middleware and routing, not just model or tool calls.
# Actual work is bounded below; this is only a final safety guard.
REVIEW_GRAPH_RECURSION_LIMIT = 1000
FINAL_ASSESSMENT_ATTEMPTS = 2


class ReviewFinalizationError(RuntimeError):
    """The agent could not submit an assessment after investigation stopped."""


@dataclass
class ReviewBudget:
    max_tool_calls: int
    max_model_calls: int
    tool_calls: int = 0
    model_calls: int = 0
    final_calls: int = 0
    stop_reason: str | None = None
    document_id: str = ""
    hard_model_limit: int | None = None
    evidence_reserve: int = 0
    investigation_deadline: float | None = None
    finalization_deadline: float | None = None

    @property
    def investigation_tool_limit(self) -> int:
        return self.max_tool_calls - self.evidence_reserve

    def check_deadline(self) -> None:
        if self.investigation_deadline is not None and monotonic() >= self.investigation_deadline:
            self.stop_reason = self.stop_reason or "本册开始提交结果，查证时间已用完"


class DocumentScope(AgentMiddleware[AgentState[Any], ReviewBudget, Any]):
    """Keep every knowledge-base call inside the resolved document."""

    async def awrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], Awaitable[ToolMessage | Command[Any]]],
    ) -> ToolMessage | Command[Any]:
        document_id = cast(ReviewBudget, request.runtime.context).document_id
        if not document_id:
            return await handler(request)
        call = request.tool_call
        args = dict(call["args"])
        key = "expected_document_id" if call["name"] == "get_evidence" else "document_id"
        if args.get(key) not in (None, document_id):
            return ToolMessage(
                content="工具参数越出本次指定手册范围，请使用当前 document_id。",
                tool_call_id=call["id"],
                name=call["name"],
                status="error",
            )
        args[key] = document_id
        scoped = cast(ToolCall, {**call, "args": args})
        result = await read_once(dict(scoped), lambda: handler(request.override(tool_call=scoped)))
        return cast(ToolMessage | Command[Any], result)


class ReviewBudgetMiddleware(AgentMiddleware[AgentState[Any], ReviewBudget, Any]):
    """Use invocation context so concurrent requests never share mutable counters."""

    def __init__(self, assessment_name: str = "DocumentAssessment") -> None:
        self.assessment_name = assessment_name

    async def awrap_model_call(
        self,
        request: ModelRequest[ReviewBudget],
        handler: Callable[[ModelRequest[ReviewBudget]], Awaitable[ModelResponse[Any]]],
    ) -> ModelResponse[Any]:
        budget = request.runtime.context
        budget.check_deadline()
        if budget.hard_model_limit is not None and budget.model_calls >= budget.hard_model_limit:
            raise ReviewFinalizationError("子图模型调用预算耗尽")
        if budget.tool_calls >= budget.investigation_tool_limit:
            budget.stop_reason = budget.stop_reason or "工具调用预算耗尽"
        if budget.model_calls >= budget.max_model_calls:
            budget.stop_reason = budget.stop_reason or "模型调用预算耗尽"
        if budget.stop_reason:
            if budget.final_calls >= FINAL_ASSESSMENT_ATTEMPTS:
                raise ReviewFinalizationError(f"{budget.stop_reason}，两次结果提交仍未完成")
            budget.final_calls += 1
            request = request.override(
                tools=[],
                messages=[
                    *request.messages,
                    HumanMessage(
                        content=(
                            f"{budget.stop_reason}，检索已停止。现在只提交 {self.assessment_name}。"
                            "依据已有工具证据保留已完成的查询项；"
                            "未完成查证的项标记 failed 并说明原因，"
                            "不得将预算不足伪装为已查证但未找到，也不得增加用户未要求的查询项。"
                        )
                    ),
                ],
            )
        budget.model_calls += 1
        deadline = (
            budget.finalization_deadline if budget.stop_reason else budget.investigation_deadline
        )
        if deadline is None:
            return await handler(request)
        try:
            return await asyncio.wait_for(
                handler(request), timeout=max(0.001, deadline - monotonic())
            )
        except TimeoutError:
            if budget.stop_reason:
                raise ReviewFinalizationError("结果提交超时，保留此前完成项") from None
            # 在途模型也受查证时限约束；取消慢调用后仍使用独立的收尾时限。
            budget.stop_reason = "本册模型调用达到查证截止时间"
            return await self.awrap_model_call(request, handler)

    async def awrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], Awaitable[ToolMessage | Command[Any]]],
    ) -> ToolMessage | Command[Any]:
        budget = cast(ReviewBudget, request.runtime.context)
        budget.check_deadline()
        if budget.stop_reason or budget.tool_calls >= budget.investigation_tool_limit:
            budget.stop_reason = budget.stop_reason or "工具调用预算耗尽"
            return ToolMessage(
                content=(
                    f"{budget.stop_reason}，此调用未执行。"
                    f"请依据已有证据提交 {self.assessment_name}。"
                ),
                tool_call_id=request.tool_call["id"],
                name=request.tool_call["name"],
                status="error",
            )
        # No await between checking and incrementing: parallel calls reserve a slot
        # before dispatch. Argument validation is the outer middleware, so rejected
        # inputs do not consume this execution budget. Failed dispatches still count.
        budget.tool_calls += 1
        if budget.investigation_deadline is None:
            return await handler(request)
        try:
            remaining = max(0.001, budget.investigation_deadline - monotonic())
            return await asyncio.wait_for(handler(request), timeout=remaining)
        except TimeoutError:
            budget.stop_reason = "本册工具调用达到查证截止时间"
            return ToolMessage(
                content=f"{budget.stop_reason}。请根据已有证据提交 {self.assessment_name}。",
                tool_call_id=request.tool_call["id"],
                name=request.tool_call["name"],
                status="error",
            )
