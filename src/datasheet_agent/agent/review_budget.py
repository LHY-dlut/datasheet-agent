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
from langchain_core.messages import HumanMessage, ToolMessage
from langgraph.types import Command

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
    investigation_deadline: float | None = None
    document_id: str = ""
    last_model_seconds: float = 0.0
    evidence_reads: int = 0

    def remaining_investigation(self) -> float | None:
        if self.investigation_deadline is None:
            return None
        remaining = self.investigation_deadline - monotonic()
        if remaining <= 0:
            self.stop_reason = self.stop_reason or "本册查证时间预算耗尽"
        return max(0.0, remaining)


class ReviewBudgetMiddleware(AgentMiddleware[AgentState[Any], ReviewBudget, Any]):
    """Use invocation context so concurrent requests never share mutable counters."""

    def __init__(self, contains_evidence: Callable[[ToolMessage, str], bool]) -> None:
        self.contains_evidence = contains_evidence

    async def awrap_model_call(
        self,
        request: ModelRequest[ReviewBudget],
        handler: Callable[[ModelRequest[ReviewBudget]], Awaitable[ModelResponse[Any]]],
    ) -> ModelResponse[Any]:
        budget = request.runtime.context
        if budget.tool_calls >= budget.max_tool_calls:
            budget.stop_reason = budget.stop_reason or "工具调用预算耗尽"
        if budget.model_calls >= budget.max_model_calls:
            budget.stop_reason = budget.stop_reason or "模型调用预算耗尽"
        remaining = budget.remaining_investigation()
        if (
            not budget.stop_reason
            and budget.evidence_reads
            and remaining is not None
            and remaining <= budget.last_model_seconds
        ):
            budget.stop_reason = "本册剩余查证时间不足一轮，提前提交结果"
        if not budget.stop_reason:
            budget.model_calls += 1
            started = monotonic()
            # 本轮可能已经在生成最终答案。软截止只控制新一轮准入；
            # 已发出的请求由外层单册硬截止约束，避免取消后再生成同一份结果。
            result = await handler(request)
            budget.last_model_seconds = monotonic() - started
            return result
        if budget.final_calls >= FINAL_ASSESSMENT_ATTEMPTS:
            raise ReviewFinalizationError(f"{budget.stop_reason}，两次结果提交仍未完成")
        budget.final_calls += 1
        request = request.override(
            tools=[],
            messages=[
                *request.messages,
                HumanMessage(
                    content=(
                        f"{budget.stop_reason}，检索已停止。现在只提交 DocumentAssessment。"
                        "依据已有工具证据保留已完成的查询项；"
                        "未完成查证的项标记 failed 并说明原因，"
                        "不得将预算不足伪装为已查证但未找到，也不得增加用户未要求的查询项。"
                    )
                ),
            ],
        )
        budget.model_calls += 1
        return await handler(request)

    async def awrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], Awaitable[ToolMessage | Command[Any]]],
    ) -> ToolMessage | Command[Any]:
        budget = cast(ReviewBudget, request.runtime.context)
        if budget.tool_calls >= budget.max_tool_calls:
            budget.stop_reason = budget.stop_reason or "工具调用预算耗尽"
        remaining = budget.remaining_investigation()
        if not budget.stop_reason:
            # 并行调用先占次数，再等待工具，达到软截止后停止读取并转入结果提交。
            budget.tool_calls += 1
            try:
                result = await asyncio.wait_for(handler(request), timeout=remaining)
                if isinstance(result, ToolMessage) and self.contains_evidence(
                    result, budget.document_id
                ):
                    budget.evidence_reads += 1
                return result
            except asyncio.TimeoutError:
                if budget.remaining_investigation() != 0:
                    raise
        return ToolMessage(
            content=f"{budget.stop_reason}，请依据已有证据提交 DocumentAssessment。",
            tool_call_id=request.tool_call["id"],
            name=request.tool_call["name"],
            status="error",
        )
