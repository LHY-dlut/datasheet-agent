"""LangGraph state graph for the datasheet agent.

One graph run answers a single question against one pinned document version.
Fixed nodes and routes:

```text
validate_request
  -> resolve_candidates -> select_document(multi-candidate interrupt)
  -> ingest_if_needed -> ensure_ready(single status poll)
       -> wait_ingestion(cancellable polling / headless interrupt) -> ensure_ready
  -> plan_task -> retrieve_evidence(batch <= 8) -> expand_evidence
  -> validate_evidence -> (refetch | outline fallback | calculate)
  -> calculate(optional) -> synthesize -> guard_answer -> END
```

Runtime dependencies (knowledge base client, structured LLM, settings,
delegated ``MCPAuthHeaders``) travel in the LangGraph runtime context, never
in the checkpointed state. Tool calls are metered against
``agent_max_tool_calls``; supplementary retrieval rounds (refetch or outline
fallback) are metered against ``agent_max_retrieval_rounds``. The guard node
mechanically enforces the citation whitelist, evidence-pinned artifact
versions and the presence of calculation records behind derived values.
"""

from __future__ import annotations

import re
import time
from collections.abc import Awaitable, Callable, Sequence
from contextvars import ContextVar
from typing import Any, TypeVar

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import get_runtime
from langgraph.types import interrupt
from pydantic import ValidationError

from datasheet_agent.adapters.zte_sso import LocalSSOError

from .deterministic import CalculationError, execute_calculation
from .llm import AgentLLMError
from .mcp_client import MCPDomainError, MCPToolError
from .models import (
    AgentAnswer,
    AgentConfidence,
    AgentDocumentRef,
    AgentEvidence,
    AgentFlowError,
    AgentFlowErrorCode,
    AgentParameterValue,
    AgentRunOutput,
    AnswerDraft,
    AnswerType,
    CalculationInput,
    CalculationPlan,
    CalculationRecord,
    Coverage,
    DocumentLifecycleStatus,
    DocumentOrigin,
    DocumentSelection,
    DocumentSelectionPayload,
    DomainErrorCode,
    EvidenceEvaluation,
    EvidenceOrigin,
    EvidenceQuery,
    EvidenceRecommendation,
    IngestionWaitPayload,
    OutlineSection,
    RequirementAssessment,
    SearchMode,
    SectionBlock,
    SectionElementType,
    TaskPlan,
    TaskType,
)
from .prompts import (
    format_answer_prompt,
    format_calculation_plan_prompt,
    format_evidence_evaluation_prompt,
    format_plan_prompt,
)
from .state import AgentGraphInput, AgentGraphOutput, AgentGraphState, AgentRuntimeContext

T = TypeVar("T")

# Node names ----------------------------------------------------------------------

VALIDATE_REQUEST = "validate_request"
RESOLVE_CANDIDATES = "resolve_candidates"
SELECT_DOCUMENT = "select_document"
INGEST_IF_NEEDED = "ingest_if_needed"
ENSURE_READY = "ensure_ready"
WAIT_INGESTION = "wait_ingestion"
PLAN_TASK = "plan_task"
RETRIEVE_EVIDENCE = "retrieve_evidence"
EXPAND_EVIDENCE = "expand_evidence"
VALIDATE_EVIDENCE = "validate_evidence"
OUTLINE_FALLBACK = "outline_fallback"
CALCULATE = "calculate"
SYNTHESIZE = "synthesize"
GUARD_ANSWER = "guard_answer"

P0_SUPPORTED_TASK_TYPES: tuple[TaskType, ...] = (
    TaskType.LOCAL_FACT,
    TaskType.PIN,
    TaskType.CONDITION,
    TaskType.CALCULATION,
    TaskType.REGISTER_DECODE,
)
"""Task types the phase-1 graph can actually execute."""

CALCULATING_TASK_TYPES: frozenset[TaskType] = frozenset(
    {TaskType.CALCULATION, TaskType.REGISTER_DECODE}
)

_TOP_HITS_PER_REQUIREMENT = 5
_MAX_EXPAND_PER_ROUND = 12
_MAX_OUTLINE_PAGES = 5
_FALLBACK_SECTION_LIMIT = 3
_MAX_SEARCH_QUERIES = 8
_COMPONENT_CODE_PATTERN = re.compile(r"^[0-9]{12}$")
_VALUE_NUMBER = re.compile(r"[-+]?\d+(?:\.\d+)?")


# Runtime and failure plumbing ------------------------------------------------------


_BOUND_CONTEXT: ContextVar[AgentRuntimeContext | None] = ContextVar("agent_context", default=None)


def _runtime_context() -> AgentRuntimeContext:
    context = _BOUND_CONTEXT.get() or get_runtime().context
    if not isinstance(context, AgentRuntimeContext):
        raise RuntimeError("agent graph requires an AgentRuntimeContext via ainvoke(context=...)")
    return context


class _FlowAbort(Exception):
    """Terminal run failure raised inside nodes and converted to state."""

    def __init__(self, error: AgentFlowError) -> None:
        self.error = error
        super().__init__(error.message)


def _domain_error(exc: MCPDomainError) -> AgentFlowError:
    if exc.code == DomainErrorCode.NOT_FOUND:
        return AgentFlowError(
            code=AgentFlowErrorCode.DOCUMENT_NOT_FOUND, message=f"知识库未找到对象: {exc.message}"
        )
    if exc.code == DomainErrorCode.ACCESS_DENIED:
        return AgentFlowError(
            code=AgentFlowErrorCode.ACCESS_DENIED, message=f"知识库拒绝访问: {exc.message}"
        )
    if exc.code == DomainErrorCode.STALE_ARTIFACT:
        return AgentFlowError(
            code=AgentFlowErrorCode.VERSION_CONFLICT,
            message=f"文档产物已过期（版本冲突）: {exc.message}",
        )
    if exc.code == DomainErrorCode.AMBIGUOUS_DOCUMENT:
        return AgentFlowError(
            code=AgentFlowErrorCode.INVALID_REQUEST, message=f"文档选择存在歧义: {exc.message}"
        )
    if exc.code in (
        DomainErrorCode.RATE_LIMITED,
        DomainErrorCode.DEPENDENCY_UNAVAILABLE,
        DomainErrorCode.DOCUMENT_NOT_READY,
    ):
        return AgentFlowError(
            code=AgentFlowErrorCode.DEPENDENCY_UNAVAILABLE,
            message=f"知识库暂时不可用: {exc.message}",
        )
    return AgentFlowError(
        code=AgentFlowErrorCode.INTERNAL_ERROR, message=f"知识库内部错误: {exc.message}"
    )


class _ToolRunner:
    """Metered knowledge base calls; maps failures to flow errors."""

    def __init__(self, state: AgentGraphState, context: AgentRuntimeContext) -> None:
        self._used = state.get("tool_calls", 0)
        self._context = context
        self.calls = 0

    async def run(
        self,
        func: Callable[..., Awaitable[T]],
        *,
        skip_codes: frozenset[DomainErrorCode] = frozenset(),
        **kwargs: Any,
    ) -> T | None:
        if self._used + self.calls >= self._context.settings.agent_max_tool_calls:
            raise _FlowAbort(
                AgentFlowError(
                    code=AgentFlowErrorCode.TOOL_BUDGET_EXCEEDED,
                    message=(
                        f"工具调用预算已耗尽"
                        f"（最多 {self._context.settings.agent_max_tool_calls} 次）"
                    ),
                )
            )
        try:
            result = await func(**kwargs)
        except MCPDomainError as exc:
            if exc.code in skip_codes:
                self.calls += 1
                return None
            raise _FlowAbort(_domain_error(exc)) from exc
        except MCPToolError as exc:
            raise _FlowAbort(
                AgentFlowError(
                    code=AgentFlowErrorCode.DEPENDENCY_UNAVAILABLE,
                    message=f"知识库调用失败: {exc}",
                )
            ) from exc
        self.calls += 1
        return result


def _kb_kwargs(context: AgentRuntimeContext) -> dict[str, Any]:
    return {"auth": context.auth, "request_id": context.request_id}


# Nodes -----------------------------------------------------------------------------


async def _srm_kwargs(context: AgentRuntimeContext) -> dict[str, Any]:
    auth = context.auth
    if auth is None and context.auth_loader is not None:
        try:
            auth = await context.auth_loader()
        except LocalSSOError as exc:
            raise _FlowAbort(
                AgentFlowError(
                    code=AgentFlowErrorCode.ACCESS_DENIED,
                    message="SRM 凭证不可用，请登录本机 SSO 或配置后端认证环境变量。",
                )
            ) from exc
    return {"auth": auth, "request_id": context.request_id}


async def validate_request(state: AgentGraphState) -> dict[str, Any]:
    question = (state.get("question") or "").strip()
    document_id = (state.get("document_id") or "").strip() or None
    component_code = (state.get("component_code") or "").strip() or None
    file_name = (state.get("file_name") or "").strip() or None
    error: AgentFlowError | None = None
    if not question:
        error = AgentFlowError(code=AgentFlowErrorCode.INVALID_REQUEST, message="问题不能为空。")
    elif len(question) > 4000:
        error = AgentFlowError(
            code=AgentFlowErrorCode.INVALID_REQUEST, message="问题长度超过 4000 字符。"
        )
    elif bool(document_id) == bool(component_code):
        error = AgentFlowError(
            code=AgentFlowErrorCode.INVALID_REQUEST,
            message="必须且只能提供 document_id 或 component_code 之一。",
        )
    elif component_code is not None and not _COMPONENT_CODE_PATTERN.match(component_code):
        error = AgentFlowError(
            code=AgentFlowErrorCode.INVALID_REQUEST,
            message=f"component_code 必须是 12 位数字，收到 {component_code!r}。",
        )
    elif file_name is not None and document_id is not None:
        error = AgentFlowError(
            code=AgentFlowErrorCode.INVALID_REQUEST,
            message="file_name 仅可与 component_code 一起提供，不能搭配 document_id。",
        )
    elif file_name is not None and len(file_name) > 512:
        error = AgentFlowError(
            code=AgentFlowErrorCode.INVALID_REQUEST, message="file_name 长度超过 512 字符。"
        )
    if error is not None:
        return {"error": error}
    updates: dict[str, Any] = {"question": question}
    if document_id is not None:
        updates["document_id"] = document_id
    else:
        assert component_code is not None
        updates["component_code"] = component_code
        if file_name is not None:
            updates["selected_file_name"] = file_name
    return updates


def _route_after_validate(state: AgentGraphState) -> str:
    if state.get("error") is not None:
        return SYNTHESIZE
    if state.get("document_id"):
        return ENSURE_READY
    return RESOLVE_CANDIDATES


async def resolve_candidates(state: AgentGraphState) -> dict[str, Any]:
    context = _runtime_context()
    runner = _ToolRunner(state, context)
    component_code = state.get("component_code")
    assert component_code is not None
    try:
        result = await runner.run(
            context.kb.resolve_datasheet,
            component_code=component_code,
            **await _srm_kwargs(context),
        )
    except _FlowAbort as abort:
        return {"tool_calls": runner.calls, "error": abort.error}
    assert result is not None
    candidates = list(result.candidates)
    updates: dict[str, Any] = {"candidates": candidates, "tool_calls": runner.calls}
    if not any(item.ingestible for item in candidates):
        updates["error"] = AgentFlowError(
            code=AgentFlowErrorCode.NO_INGESTIBLE_CANDIDATE,
            message=(
                f"器件代码 {component_code} 没有可入库的 PDF 候选"
                f"（共返回 {len(candidates)} 个候选）。"
            ),
        )
    return updates


def _route_after_resolve(state: AgentGraphState) -> str:
    if state.get("error") is not None:
        return SYNTHESIZE
    return SELECT_DOCUMENT


def _validate_selection(resume: Any, allowed: set[str]) -> DocumentSelection | None:
    try:
        payload = {"file_name": resume} if isinstance(resume, str) else resume
        if isinstance(payload, dict) and "decisions" in payload:
            decisions = payload["decisions"]
            if (
                not isinstance(decisions, list)
                or len(decisions) != 1
                or not isinstance(decisions[0], dict)
                or decisions[0].get("type") != "edit"
            ):
                return None
            action = decisions[0].get("edited_action", {})
            if action.get("name") != "select_document":
                return None
            payload = action.get("args")
        selection = DocumentSelection.model_validate(payload)
    except (ValidationError, TypeError, AttributeError):
        return None
    if selection.file_name not in allowed:
        return None
    return selection


async def select_document(state: AgentGraphState) -> dict[str, Any]:
    candidates = [item for item in state.get("candidates", []) if item.ingestible]
    component_code = state.get("component_code")
    assert component_code is not None
    requested = state.get("selected_file_name")
    if requested is not None:
        if not any(item.file_name == requested for item in candidates):
            return {
                "error": AgentFlowError(
                    code=AgentFlowErrorCode.INVALID_REQUEST,
                    message=(
                        f"请求指定的 file_name {requested!r} 不在该器件代码的可入库PDF 候选列表中。"
                    ),
                )
            }
        return {}
    if len(candidates) == 1:
        return {"selected_file_name": candidates[0].file_name}
    payload = DocumentSelectionPayload(
        type="document_selection",
        component_code=component_code,
        candidates=candidates,
        message="该器件代码对应多个可入库手册，请选择一个文件后恢复运行。",
    )
    interrupt_value = payload.model_dump()
    if "messages" in state:
        interrupt_value.update(
            action_requests=[
                {
                    "name": "select_document",
                    "args": {"file_name": ""},
                    "description": payload.message
                    + "\n"
                    + "\n".join(item.file_name for item in candidates),
                }
            ],
            review_configs=[{"action_name": "select_document", "allowed_decisions": ["edit"]}],
        )
    resume = interrupt(interrupt_value)
    selection = _validate_selection(resume, {item.file_name for item in candidates})
    if selection is None:
        return {
            "error": AgentFlowError(
                code=AgentFlowErrorCode.INVALID_REQUEST,
                message="恢复值无效：必须是候选列表中的 file_name。",
            )
        }
    return {"selected_file_name": selection.file_name}


async def ingest_if_needed(state: AgentGraphState) -> dict[str, Any]:
    context = _runtime_context()
    runner = _ToolRunner(state, context)
    component_code = state.get("component_code")
    assert component_code is not None
    try:
        result = await runner.run(
            context.kb.ingest_datasheet,
            component_code=component_code,
            file_name=state.get("selected_file_name"),
            **await _srm_kwargs(context),
        )
    except _FlowAbort as abort:
        return {"tool_calls": runner.calls, "error": abort.error}
    assert result is not None
    updates: dict[str, Any] = {"tool_calls": runner.calls, "document_id": result.document_id}
    if result.status is DocumentLifecycleStatus.FAILED:
        updates["error"] = AgentFlowError(
            code=AgentFlowErrorCode.INGESTION_FAILED,
            message=f"文档 {result.document_id} 入库失败。",
        )
    return updates


def _route_after_select(state: AgentGraphState) -> str:
    if state.get("error") is not None:
        return SYNTHESIZE
    return INGEST_IF_NEEDED


def _route_after_ingest(state: AgentGraphState) -> str:
    if state.get("error") is not None:
        return SYNTHESIZE
    return ENSURE_READY


async def ensure_ready(state: AgentGraphState) -> dict[str, Any]:
    """Poll the ingestion status exactly once and persist it in state.

    Splitting the wait into its own node keeps every poll's ``tool_calls``
    committed to the checkpoint before the interrupt: an interrupt discards
    the interrupted node's pending updates, so a ``while``-loop around
    ``interrupt`` would silently lose the poll counts.
    """

    context = _runtime_context()
    runner = _ToolRunner(state, context)
    document_id = state.get("document_id")
    assert document_id is not None
    try:
        status = await runner.run(
            context.kb.get_ingestion_status,
            document_id=document_id,
            **_kb_kwargs(context),
        )
    except _FlowAbort as abort:
        return {"tool_calls": runner.calls, "error": abort.error}
    assert status is not None
    updates: dict[str, Any] = {
        "tool_calls": runner.calls,
        "ingestion_status": status.status.value,
    }
    if "messages" in state and not state.get("ingestion_started_at"):
        updates["ingestion_started_at"] = time.time()
    if status.status is DocumentLifecycleStatus.FAILED:
        updates["error"] = AgentFlowError(
            code=AgentFlowErrorCode.INGESTION_FAILED,
            message=f"文档 {document_id} 入库失败: {status.error or '未知原因'}。",
        )
    return updates


def _route_after_ensure(state: AgentGraphState) -> str:
    if state.get("error") is not None:
        return SYNTHESIZE
    if state.get("ingestion_status") in (
        DocumentLifecycleStatus.READY.value,
        DocumentLifecycleStatus.LEGACY.value,
    ):
        return PLAN_TASK
    return WAIT_INGESTION


async def wait_ingestion(state: AgentGraphState) -> dict[str, Any]:
    """Interrupt on the persisted ingestion status; resume re-polls.

    The node performs no tool calls and reads only checkpointed state, so
    resuming deterministically routes back to ``ensure_ready`` for the next
    single poll.
    """

    document_id = state.get("document_id")
    status = state.get("ingestion_status")
    assert document_id is not None
    assert status is not None
    interrupt(
        IngestionWaitPayload(
            type="ingestion_wait",
            document_id=document_id,
            status=status,
            message=(f"文档 {document_id} 正在入库（当前状态 {status}），等待入库完成后恢复运行。"),
        ).model_dump()
    )
    return {}


async def plan_task(state: AgentGraphState) -> dict[str, Any]:
    context = _runtime_context()
    task_types = [item.value for item in P0_SUPPORTED_TASK_TYPES] + [TaskType.EXHAUSTIVE.value]
    try:
        plan = await context.llm.complete_structured(
            format_plan_prompt(state["question"], task_types), TaskPlan
        )
    except AgentLLMError as exc:
        return {
            "error": AgentFlowError(
                code=AgentFlowErrorCode.LLM_UNAVAILABLE, message=f"任务规划失败: {exc}"
            )
        }
    return {"plan": plan}


def _route_after_plan(state: AgentGraphState) -> str:
    if state.get("error") is not None:
        return SYNTHESIZE
    plan = state.get("plan")
    assert plan is not None
    if plan.task_type not in P0_SUPPORTED_TASK_TYPES:
        return SYNTHESIZE
    return RETRIEVE_EVIDENCE


def _requirement_queries(state: AgentGraphState) -> list[EvidenceQuery]:
    plan = state.get("plan")
    assert plan is not None
    refined = {
        item.requirement_id: item.refined_query
        for item in state.get("requirement_assessments") or []
        if not item.satisfied and item.refined_query
    }
    queries: list[EvidenceQuery] = []
    for requirement in plan.evidence_requirements[:_MAX_SEARCH_QUERIES]:
        # The phase-1 knowledge base MCP server rejects per-query filters and
        # cursors with INVALID_REQUEST, so searches never carry them. The
        # plan keeps section/element/page hints for the outline fallback only.
        queries.append(
            EvidenceQuery(
                query_id=requirement.requirement_id,
                query=refined.get(requirement.requirement_id) or requirement.query,
                limit=_TOP_HITS_PER_REQUIREMENT,
            )
        )
    return queries


def _pin_document(
    state: AgentGraphState,
    document_id: str,
    revision: str | None,
    artifact_version: str,
) -> AgentDocumentRef | AgentFlowError:
    existing = state.get("document")
    if existing is None:
        return AgentDocumentRef(
            document_id=document_id,
            revision=revision,
            artifact_version=artifact_version,
            resolved_from=(
                DocumentOrigin.COMPONENT_CODE
                if state.get("component_code")
                else DocumentOrigin.DOCUMENT_ID
            ),
        )
    if existing.artifact_version != artifact_version:
        return AgentFlowError(
            code=AgentFlowErrorCode.VERSION_CONFLICT,
            message=(
                f"文档 {document_id} 产物版本变化：运行开始时为 "
                f"{existing.artifact_version}，现为 {artifact_version}，拒绝继续回答。"
            ),
        )
    if existing.revision and revision and existing.revision != revision:
        return AgentFlowError(
            code=AgentFlowErrorCode.VERSION_CONFLICT,
            message=(
                f"文档 {document_id} Revision 变化：{existing.revision} -> {revision}，"
                f"拒绝继续回答。"
            ),
        )
    return existing


async def retrieve_evidence(state: AgentGraphState) -> dict[str, Any]:
    context = _runtime_context()
    runner = _ToolRunner(state, context)
    document_id = state.get("document_id")
    assert document_id is not None
    queries = _requirement_queries(state)
    if not queries:
        return {"pending_chunk_ids": [], "pending_matches": {}}
    try:
        result = await runner.run(
            context.kb.search_evidence,
            document_id=document_id,
            queries=queries,
            mode=SearchMode.HYBRID,
            rerank=True,
            **_kb_kwargs(context),
        )
    except _FlowAbort as abort:
        return {"tool_calls": runner.calls, "error": abort.error}
    assert result is not None
    pinned = _pin_document(state, result.document_id, result.revision, result.artifact_version)
    if isinstance(pinned, AgentFlowError):
        return {"tool_calls": runner.calls, "error": pinned}
    ordered_ids: list[str] = []
    matches: dict[str, list[str]] = {}
    for query_result in result.results:
        for hit in query_result.evidence[:_TOP_HITS_PER_REQUIREMENT]:
            query_ids = matches.setdefault(hit.chunk_id, [])
            if not query_ids:
                ordered_ids.append(hit.chunk_id)
            if query_result.query_id not in query_ids:
                query_ids.append(query_result.query_id)
    updates: dict[str, Any] = {
        "tool_calls": runner.calls,
        "document": pinned,
        "pending_chunk_ids": ordered_ids,
        "pending_matches": matches,
    }
    if state.get("requirement_assessments"):
        updates["retrieval_round"] = state.get("retrieval_round", 0) + 1
    return updates


def _route_after_retrieve(state: AgentGraphState) -> str:
    if state.get("error") is not None:
        return SYNTHESIZE
    return EXPAND_EVIDENCE


async def expand_evidence(state: AgentGraphState) -> dict[str, Any]:
    context = _runtime_context()
    runner = _ToolRunner(state, context)
    document_id = state.get("document_id")
    assert document_id is not None
    pinned = state.get("document")
    pending = list(state.get("pending_chunk_ids", []))[:_MAX_EXPAND_PER_ROUND]
    matches = state.get("pending_matches", {})
    evidence: list[AgentEvidence] = []
    warnings: list[str] = []
    try:
        for chunk_id in pending:
            detail = await runner.run(
                context.kb.get_evidence,
                chunk_id=chunk_id,
                expected_document_id=document_id,
                skip_codes=frozenset({DomainErrorCode.EVIDENCE_NOT_FOUND}),
                **_kb_kwargs(context),
            )
            if detail is None:
                warnings.append(f"证据 {chunk_id} 已不存在，已跳过。")
                continue
            assert pinned is not None
            if detail.artifact_version != pinned.artifact_version:
                raise _FlowAbort(
                    AgentFlowError(
                        code=AgentFlowErrorCode.VERSION_CONFLICT,
                        message=(
                            f"证据 {chunk_id} 的产物版本 {detail.artifact_version} 与运行锁定的 "
                            f"{pinned.artifact_version} 不一致，拒绝继续回答。"
                        ),
                    )
                )
            evidence.append(
                AgentEvidence(
                    chunk_id=chunk_id,
                    document_id=detail.document_id,
                    revision=detail.revision,
                    artifact_version=detail.artifact_version,
                    page=detail.evidence.page,
                    bbox=detail.evidence.bbox,
                    section_id=detail.evidence.section_id,
                    section_title=detail.evidence.section_title,
                    element_type=detail.evidence.element_type,
                    content=detail.evidence.content,
                    applicable_mpn=list(detail.evidence.applicable_mpn),
                    conditions=dict(detail.evidence.conditions),
                    matched_query_ids=list(matches.get(chunk_id, [])),
                    origin=EvidenceOrigin.GET_EVIDENCE,
                )
            )
    except _FlowAbort as abort:
        return {"tool_calls": runner.calls, "error": abort.error}
    updates: dict[str, Any] = {
        "tool_calls": runner.calls,
        "pending_chunk_ids": [],
        "pending_matches": {},
    }
    if evidence:
        updates["evidence"] = evidence
    if warnings:
        updates["warnings"] = warnings
    return updates


def _route_after_expand(state: AgentGraphState) -> str:
    if state.get("error") is not None:
        return SYNTHESIZE
    return VALIDATE_EVIDENCE


def _missing_required(plan: TaskPlan, assessments: Sequence[RequirementAssessment]) -> list[str]:
    status = {item.requirement_id: item.satisfied for item in assessments}
    return [
        item.requirement_id
        for item in plan.evidence_requirements
        if not item.optional and not status.get(item.requirement_id, False)
    ]


def _needs_calculation(plan: TaskPlan, has_evidence: bool) -> bool:
    return has_evidence and (plan.needs_calculation or plan.task_type in CALCULATING_TASK_TYPES)


def _after_evidence_stage(state: AgentGraphState) -> str:
    plan = state.get("plan")
    assert plan is not None
    if _needs_calculation(plan, bool(state.get("evidence"))):
        return CALCULATE
    return SYNTHESIZE


async def validate_evidence(state: AgentGraphState) -> dict[str, Any]:
    context = _runtime_context()
    plan = state.get("plan")
    assert plan is not None
    evidence = state.get("evidence", [])
    if not evidence:
        assessments = [
            RequirementAssessment(requirement_id=item.requirement_id, satisfied=False)
            for item in plan.evidence_requirements
        ]
        return {
            "requirement_assessments": assessments,
            "evidence_recommendation": EvidenceRecommendation.GIVE_UP.value,
            "evidence_next": SYNTHESIZE,
        }
    try:
        evaluation = await context.llm.complete_structured(
            format_evidence_evaluation_prompt(state["question"], plan, evidence),
            EvidenceEvaluation,
        )
    except AgentLLMError as exc:
        return {
            "error": AgentFlowError(
                code=AgentFlowErrorCode.LLM_UNAVAILABLE, message=f"证据评估失败: {exc}"
            ),
            "evidence_next": SYNTHESIZE,
        }
    known = {item.requirement_id for item in plan.evidence_requirements}
    assessments = [item for item in evaluation.assessments if item.requirement_id in known]
    assessed = {item.requirement_id for item in assessments}
    for requirement in plan.evidence_requirements:
        if requirement.requirement_id not in assessed:
            assessments.append(
                RequirementAssessment(requirement_id=requirement.requirement_id, satisfied=False)
            )
    recommendation = evaluation.recommendation
    missing = _missing_required(plan, assessments)
    if not missing and recommendation in (
        EvidenceRecommendation.REFETCH,
        EvidenceRecommendation.READ_SECTIONS,
    ):
        recommendation = EvidenceRecommendation.DONE
    if missing and recommendation is EvidenceRecommendation.DONE:
        recommendation = EvidenceRecommendation.REFETCH
    updates: dict[str, Any] = {
        "requirement_assessments": assessments,
        "evidence_recommendation": recommendation.value,
    }
    rounds = state.get("retrieval_round", 0)
    budget_left = state.get("tool_calls", 0) < context.settings.agent_max_tool_calls
    if recommendation is EvidenceRecommendation.GIVE_UP or not missing:
        updates["evidence_next"] = _after_evidence_stage(state)
        return updates
    notes: list[str] = []
    if (
        recommendation is EvidenceRecommendation.READ_SECTIONS
        and not state.get("fallback_used")
        and budget_left
    ):
        updates["evidence_next"] = OUTLINE_FALLBACK
    elif rounds >= context.settings.agent_max_retrieval_rounds or not budget_left:
        notes.append(
            f"检索补查已达上限（{context.settings.agent_max_retrieval_rounds} 轮）或工具预算耗尽，"
            f"仍有必需槽位未满足: {', '.join(missing)}。"
        )
        updates["evidence_next"] = _after_evidence_stage(state)
    else:
        updates["evidence_next"] = RETRIEVE_EVIDENCE
    if notes:
        updates["warnings"] = notes
    return updates


def _route_after_validate_evidence(state: AgentGraphState) -> str:
    if state.get("error") is not None:
        return SYNTHESIZE
    return state.get("evidence_next", SYNTHESIZE)


def _keywords(text: str) -> list[str]:
    return [token for token in re.split(r"[^\w]+", text.casefold()) if len(token) >= 2]


def _select_fallback_sections(
    sections: Sequence[OutlineSection],
    missing_queries: Sequence[str],
    preferred_ids: Sequence[str] = (),
) -> list[OutlineSection]:
    by_id = {section.section_id: section for section in sections}
    chosen: list[OutlineSection] = []
    for section_id in preferred_ids:
        section = by_id.get(section_id)
        if section is not None and section not in chosen:
            chosen.append(section)
    terms = {token for query in missing_queries for token in _keywords(query)}

    def score(section: OutlineSection) -> int:
        title = section.title.casefold()
        return sum(1 for term in terms if term in title)

    ranked = sorted(
        (section for section in sections if score(section) > 0 and section not in chosen),
        key=lambda section: (-score(section), section.section_id),
    )
    chosen.extend(ranked[: _FALLBACK_SECTION_LIMIT - len(chosen)])
    return chosen[:_FALLBACK_SECTION_LIMIT]


def _section_title(sections: Sequence[OutlineSection], section_id: str) -> str | None:
    for section in sections:
        if section.section_id == section_id:
            return section.title
    return None


async def outline_fallback(state: AgentGraphState) -> dict[str, Any]:
    context = _runtime_context()
    runner = _ToolRunner(state, context)
    document = state.get("document")
    assert document is not None
    plan = state.get("plan")
    assert plan is not None
    refined = {
        item.requirement_id: item.refined_query
        for item in state.get("requirement_assessments") or []
        if not item.satisfied
    }
    missing_requirements = [
        item for item in plan.evidence_requirements if item.requirement_id in refined
    ]
    missing_queries = [
        refined.get(item.requirement_id) or item.query for item in missing_requirements
    ]
    preferred_ids = [section_id for item in missing_requirements for section_id in item.section_ids]
    warnings: list[str] = []
    sections: list[OutlineSection] = []
    blocks: list[SectionBlock] = []
    selected: list[OutlineSection] = []
    try:
        cursor: str | None = None
        for _ in range(_MAX_OUTLINE_PAGES):
            outline = await runner.run(
                context.kb.get_document_outline,
                document_id=document.document_id,
                cursor=cursor,
                **_kb_kwargs(context),
            )
            if outline is None:
                break
            sections.extend(outline.sections)
            if not outline.truncated or outline.next_cursor is None:
                break
            cursor = outline.next_cursor
        selected = _select_fallback_sections(sections, missing_queries, preferred_ids)
        if not selected:
            warnings.append("目录中未找到与缺失槽位相关的章节。")
        else:
            read = await runner.run(
                context.kb.read_document_sections,
                document_id=document.document_id,
                section_ids=[section.section_id for section in selected],
                element_types=[SectionElementType.TABLE, SectionElementType.TEXT],
                **_kb_kwargs(context),
            )
            if read is None:
                warnings.append("章节读取失败，未获得补充证据。")
            else:
                if read.artifact_version != document.artifact_version:
                    raise _FlowAbort(
                        AgentFlowError(
                            code=AgentFlowErrorCode.VERSION_CONFLICT,
                            message=(
                                f"章节读取返回产物版本 {read.artifact_version}，与运行锁定的 "
                                f"{document.artifact_version} 不一致，拒绝继续回答。"
                            ),
                        )
                    )
                blocks = [block for block in read.blocks if block.content.strip()]
                pinned = read
                evidence = [
                    AgentEvidence(
                        chunk_id=block.chunk_id or block.block_id,
                        document_id=pinned.document_id,
                        revision=pinned.revision,
                        artifact_version=pinned.artifact_version,
                        page=block.page,
                        bbox=block.bbox,
                        section_id=block.section_id,
                        section_title=_section_title(sections, block.section_id),
                        element_type=block.element_type.value,
                        content=block.content,
                        origin=EvidenceOrigin.SECTION_READ,
                    )
                    for block in blocks
                ]
                updates: dict[str, Any] = {
                    "tool_calls": runner.calls,
                    "fallback_used": True,
                    "retrieval_round": state.get("retrieval_round", 0) + 1,
                    "outline_sections": sections,
                    "read_section_ids": list(state.get("read_section_ids", []))
                    + [section.section_id for section in selected],
                    "evidence": evidence,
                }
                if warnings:
                    updates["warnings"] = warnings
                return updates
    except _FlowAbort as abort:
        return {"tool_calls": runner.calls, "error": abort.error}
    updates = {
        "tool_calls": runner.calls,
        "fallback_used": True,
        "retrieval_round": state.get("retrieval_round", 0) + 1,
        "outline_sections": sections,
    }
    if selected:
        updates["read_section_ids"] = list(state.get("read_section_ids", [])) + [
            section.section_id for section in selected
        ]
    if warnings:
        updates["warnings"] = warnings
    return updates


def _route_after_outline_fallback(state: AgentGraphState) -> str:
    if state.get("error") is not None:
        return SYNTHESIZE
    return VALIDATE_EVIDENCE


def _request_inputs(request: Any) -> list[Any]:
    if request.operation == "formula":
        return list(request.inputs)
    return [request.input]


# Mechanical value verification -----------------------------------------------------


def _compact(text: str) -> str:
    """Fold a text for substring checks: μ/µ→u, drop ° and all whitespace."""

    normalized = text.replace("μ", "u").replace("µ", "u").replace("°", "")
    return re.sub(r"\s+", "", normalized).casefold()


def _value_in_corpus(value: str, unit: str | None, corpus_compact: str) -> bool:
    """Mechanically check that ``value`` (and ``unit``) occur in one corpus.

    The corpus is the compacted content of the evidence the value claims to
    come from — never a broader collection, so a number that only exists in
    unrelated evidence is rejected. Value and unit are separate gates: a
    matching number with a contradicting unit (``3.3`` + ``mA`` against an
    evidence that says ``3.3 μs``) fails.
    """

    value_compact = _compact(value)
    if value_compact and value_compact not in corpus_compact:
        numbers = _VALUE_NUMBER.findall(value_compact)
        if not numbers or not all(number in corpus_compact for number in numbers):
            return False
    unit_compact = _compact(unit or "")
    if not unit_compact:
        return True
    if re.search(r"[a-zA-Z%Ω]", value):
        return True
    return unit_compact in corpus_compact


def _input_supported_by_evidence(item: CalculationInput, evidence: AgentEvidence) -> bool:
    return _value_in_corpus(item.value, item.unit, _compact(evidence.content))


async def calculate(state: AgentGraphState) -> dict[str, Any]:
    evidence = state.get("evidence", [])
    if not evidence:
        return {}
    context = _runtime_context()
    plan = state.get("plan")
    assert plan is not None
    try:
        calculation_plan = await context.llm.complete_structured(
            format_calculation_plan_prompt(state["question"], plan.task_type.value, evidence),
            CalculationPlan,
        )
    except AgentLLMError as exc:
        return {
            "error": AgentFlowError(
                code=AgentFlowErrorCode.LLM_UNAVAILABLE, message=f"计算规划失败: {exc}"
            )
        }
    evidence_by_id = {item.chunk_id: item for item in evidence}
    records: list[CalculationRecord] = []
    warnings: list[str] = []
    for index, request in enumerate(calculation_plan.calculations):
        calculation_id = f"calc-{index + 1}"
        inputs = _request_inputs(request)
        outside = [
            item.evidence_id
            for item in inputs
            if item.source == "evidence" and item.evidence_id not in evidence_by_id
        ]
        if outside:
            warnings.append(f"计算 {calculation_id} 引用了本轮证据白名单之外的 {outside}，已跳过。")
            continue
        unsupported = [
            item.name
            for item in inputs
            if item.source == "evidence"
            and not _input_supported_by_evidence(item, evidence_by_id[item.evidence_id])
        ]
        if unsupported:
            warnings.append(
                f"计算 {calculation_id} 的输入 {unsupported} 未能在其引用证据中"
                f"机械核验数值或单位，已跳过。"
            )
            continue
        try:
            records.append(execute_calculation(request, calculation_id=calculation_id))
        except CalculationError as exc:
            warnings.append(f"计算 {calculation_id} 失败（{exc.code.value}）: {exc.message}")
    updates: dict[str, Any] = {}
    if records:
        updates["calculations"] = records
    if warnings:
        updates["warnings"] = warnings
    return updates


def _documents(state: AgentGraphState) -> list[AgentDocumentRef]:
    document = state.get("document")
    return [document] if document is not None else []


def _build_coverage(state: AgentGraphState) -> Coverage:
    plan = state.get("plan")
    requirements = plan.evidence_requirements if plan is not None else []
    assessments = state.get("requirement_assessments") or []
    satisfied = {item.requirement_id for item in assessments if item.satisfied}
    missing = _missing_required(plan, assessments) if plan is not None else []
    rounds = state.get("retrieval_round", 0)
    notes: list[str] = []
    unsupported = plan is not None and plan.task_type not in P0_SUPPORTED_TASK_TYPES
    if unsupported:
        notes.append("exhaustive 任务一期不支持，未执行检索或章节遍历。")
    if missing:
        notes.append(f"必需槽位未满足: {', '.join(missing)}（补查 {rounds} 轮后仍未命中）。")
    return Coverage(
        complete=not missing and not unsupported,
        planned_sections=[],
        processed_sections=list(state.get("read_section_ids", [])),
        omitted_sections=[],
        evidence_requirements_total=len(requirements),
        evidence_requirements_met=sum(
            1 for item in requirements if item.requirement_id in satisfied
        ),
        retrieval_rounds=rounds,
        notes=notes,
    )


def _refusal(state: AgentGraphState, conclusion: str, warnings: list[str]) -> AgentAnswer:
    return AgentAnswer(
        answer_type=AnswerType.REFUSAL,
        conclusion=conclusion,
        coverage=_build_coverage(state),
        documents=_documents(state),
        warnings=warnings,
        confidence=AgentConfidence.LOW,
    )


async def synthesize(state: AgentGraphState) -> dict[str, Any]:
    error = state.get("error")
    plan = state.get("plan")
    if error is not None:
        return {
            "answer": _refusal(
                state, f"无法完成问答：{error.message}", [f"{error.code.value}: {error.message}"]
            )
        }
    assert plan is not None
    if plan.task_type not in P0_SUPPORTED_TASK_TYPES:
        return {
            "answer": AgentAnswer(
                answer_type=AnswerType.PARTIAL,
                conclusion=(
                    f"该问题被判定为全文任务（{plan.task_type.value}），当前版本暂不支持执行；"
                    f"本次运行未检索、未遍历章节，明确标记为部分结果，不伪装完整总结。"
                ),
                coverage=_build_coverage(state),
                documents=_documents(state),
                warnings=["exhaustive 任务一期不支持执行，返回 partial 答案。"],
                confidence=AgentConfidence.LOW,
            )
        }
    evidence = state.get("evidence", [])
    if not evidence:
        return {
            "answer": _refusal(state, "知识库未返回任何证据，无法回答该问题。", ["检索结果为空"])
        }
    context = _runtime_context()
    try:
        draft = await context.llm.complete_structured(
            format_answer_prompt(
                state["question"],
                evidence,
                state.get("calculations", []),
                state.get("document"),
            ),
            AnswerDraft,
        )
    except AgentLLMError as exc:
        return {
            "answer": _refusal(
                state,
                f"答案生成失败: {exc}",
                [f"{AgentFlowErrorCode.LLM_UNAVAILABLE.value}: {exc}"],
            )
        }
    if not draft.answerable:
        return {
            "answer": _refusal(
                state,
                draft.reason or "证据不足，无法回答该问题。",
                [f"模型拒答: {draft.reason or '未提供原因'}"],
            )
        }
    conclusion = draft.conclusion.strip()
    if not conclusion:
        return {"answer": _refusal(state, "模型未给出可验证结论。", ["答案缺少结论"])}
    by_id = {item.chunk_id: item for item in evidence}
    cited: list[AgentEvidence] = []
    invalid_citations: list[str] = []
    for chunk_id in draft.citations:
        item = by_id.get(chunk_id)
        if item is None:
            invalid_citations.append(chunk_id)
            continue
        if all(existing.chunk_id != chunk_id for existing in cited):
            cited.append(item)
    warnings = [f"引用 {chunk_id} 不在本轮证据白名单内，已剔除。" for chunk_id in invalid_citations]
    return {
        "answer": AgentAnswer(
            answer_type=AnswerType.FINAL,
            conclusion=conclusion,
            parameter_values=list(draft.parameter_values),
            conditions=dict(draft.conditions),
            calculations=list(state.get("calculations", [])),
            documents=_documents(state),
            evidence=cited,
            coverage=_build_coverage(state),
            warnings=warnings,
            confidence=draft.confidence,
        )
    }


# Guard ------------------------------------------------------------------------------


def _value_supported_in_evidence(parameter: AgentParameterValue, corpus_compact: str) -> bool:
    return _value_in_corpus(parameter.value, parameter.unit, corpus_compact)


def _render_markdown(answer: AgentAnswer) -> str:
    lines: list[str] = ["## 结论", "", answer.conclusion, ""]
    if answer.parameter_values:
        lines += [
            "## 参数值",
            "",
            "| 参数 | 值 | 单位 | 限定 | 类型 | 来源 |",
            "| --- | --- | --- | --- | --- | --- |",
        ]
        for item in answer.parameter_values:
            source = (
                f"计算 {item.calculation_id}"
                if item.kind.value == "derived"
                else ", ".join(item.evidence_ids) or "-"
            )
            lines.append(
                f"| {item.name} | {item.value} | {item.unit or '-'} | {item.qualifier.value} "
                f"| {item.kind.value} | {source} |"
            )
        lines.append("")
    if answer.conditions:
        lines += ["## 适用条件", ""]
        lines += [f"- {key}: {value}" for key, value in answer.conditions.items()]
        lines.append("")
    if answer.calculations:
        lines += ["## 计算", ""]
        lines += [
            f"- {item.calculation_id}: {item.expression} = {item.result}"
            f"{f' {item.result_unit}' if item.result_unit else ''}"
            for item in answer.calculations
        ]
        lines.append("")
    if answer.documents:
        lines += ["## 来源文档", ""]
        lines += [
            f"- {item.document_id}（revision={item.revision or '未标注'}，"
            f"artifact_version={item.artifact_version}）"
            for item in answer.documents
        ]
        lines.append("")
    if answer.evidence:
        lines += ["## 证据", ""]
        lines += [
            f"- {item.chunk_id}：第 {item.page or '?'} 页，"
            f"{item.section_title or item.section_id or '未知章节'}"
            for item in answer.evidence
        ]
        lines.append("")
    coverage = answer.coverage
    lines += [
        "## 覆盖",
        "",
        f"- 证据槽位：{coverage.evidence_requirements_met}/{coverage.evidence_requirements_total}",
        f"- 检索轮数（含补查）：{coverage.retrieval_rounds}",
        f"- 完整性：{'完整' if coverage.complete else '不完整'}",
    ]
    if coverage.processed_sections:
        lines.append(f"- 已读取章节：{', '.join(coverage.processed_sections)}")
    lines += [f"- {note}" for note in coverage.notes]
    lines.append("")
    if answer.warnings:
        lines += ["## 风险提示", ""]
        lines += [f"- {item}" for item in answer.warnings]
        lines.append("")
    return "\n".join(lines).strip()


async def guard_answer(state: AgentGraphState) -> dict[str, Any]:
    answer = state.get("answer")
    if answer is None:
        return {}
    warnings = list(answer.warnings)
    evidence_by_id = {item.chunk_id: item for item in state.get("evidence", [])}
    document = state.get("document")
    calculations = {item.calculation_id: item for item in state.get("calculations", [])}
    parameters: list[AgentParameterValue] = []
    downgraded = False

    if document is not None:
        stale = [
            item.chunk_id
            for item in answer.evidence
            if item.document_id != document.document_id
            or item.artifact_version != document.artifact_version
        ]
        if stale:
            return {
                "answer": AgentAnswer(
                    answer_type=AnswerType.REFUSAL,
                    conclusion=(
                        f"证据产物版本与运行锁定的 document_id={document.document_id} / "
                        f"artifact_version={document.artifact_version} 不一致，拒答。"
                    ),
                    coverage=answer.coverage,
                    documents=answer.documents,
                    evidence=[],
                    warnings=warnings
                    + [f"{AgentFlowErrorCode.VERSION_CONFLICT.value}: 证据版本不一致: {stale}"],
                    confidence=AgentConfidence.LOW,
                )
            }

    corpus_compact = _compact(" ".join(item.content for item in evidence_by_id.values()))

    cited_ids: list[str] = []

    def _add_cited(chunk_id: str) -> None:
        if chunk_id in evidence_by_id and chunk_id not in cited_ids:
            cited_ids.append(chunk_id)

    for cited_item in answer.evidence:
        _add_cited(cited_item.chunk_id)
    for parameter in answer.parameter_values:
        if parameter.kind.value == "derived":
            if parameter.calculation_id not in calculations:
                warnings.append(
                    f"派生参数 {parameter.name} 缺少对应计算记录"
                    f"（{parameter.calculation_id}），已移除。"
                )
                downgraded = True
                continue
            parameters.append(parameter)
            continue
        valid_ids = [chunk_id for chunk_id in parameter.evidence_ids if chunk_id in evidence_by_id]
        if len(valid_ids) != len(parameter.evidence_ids):
            warnings.append(f"参数 {parameter.name} 引用了白名单外证据，已剔除该引用。")
        if not valid_ids:
            warnings.append(f"参数 {parameter.name} 未引用任何本轮证据白名单内的证据，已移除。")
            downgraded = True
            continue
        referenced_compact = [_compact(evidence_by_id[chunk_id].content) for chunk_id in valid_ids]
        if not any(
            _value_supported_in_evidence(parameter, content) for content in referenced_compact
        ):
            warnings.append(
                f"参数 {parameter.name}={parameter.value} 未能在其引用证据中"
                f"机械核验数值或单位，已移除。"
            )
            downgraded = True
            continue
        parameters.append(parameter.model_copy(update={"evidence_ids": valid_ids}))
        for chunk_id in valid_ids:
            _add_cited(chunk_id)
    for record in calculations.values():
        for record_input in record.inputs:
            if record_input.source == "evidence" and record_input.evidence_id is not None:
                _add_cited(record_input.evidence_id)
    cited = [evidence_by_id[item] for item in cited_ids]
    if answer.answer_type is AnswerType.FINAL and not cited:
        warnings.append("答案没有引用本轮证据白名单内的任何证据，降级为拒答。")
        downgraded = True

    derived_numbers = {
        number
        for record in calculations.values()
        for number in _VALUE_NUMBER.findall(record.result)
    }
    kept_numbers = {
        number for parameter in parameters for number in _VALUE_NUMBER.findall(parameter.value)
    }
    conclusion_numbers = set(_VALUE_NUMBER.findall(_compact(answer.conclusion)))
    unsupported_conclusion = sorted(
        number
        for number in conclusion_numbers
        if number not in derived_numbers
        and number not in kept_numbers
        and number not in corpus_compact
    )
    if unsupported_conclusion:
        warnings.append(
            "结论中以下数值未在证据或计算记录中找到: " + ", ".join(unsupported_conclusion)
        )
        downgraded = True

    answer_type = answer.answer_type
    confidence = answer.confidence
    if answer_type is AnswerType.FINAL and downgraded and confidence is AgentConfidence.HIGH:
        confidence = AgentConfidence.LOW
    if answer_type is AnswerType.FINAL and not cited:
        answer_type = AnswerType.REFUSAL
        confidence = AgentConfidence.LOW
    guarded = answer.model_copy(
        update={
            "answer_type": answer_type,
            "parameter_values": parameters,
            "evidence": cited,
            "warnings": warnings,
            "confidence": confidence,
        }
    )
    return {"answer": guarded.model_copy(update={"markdown": _render_markdown(guarded)})}


# Graph assembly ---------------------------------------------------------------------


def build_agent_graph(
    *,
    checkpointer: Any = None,
    chat: bool = False,
    runtime_context: AgentRuntimeContext | None = None,
) -> Any:
    """Compile the datasheet agent state graph.

    Headless callers pass an :class:`AgentRuntimeContext` at invocation::

        graph.ainvoke(request.model_dump(), config={"configurable": {...}},
                      context=AgentRuntimeContext(...))

    LangGraph Server uses ``chat=True`` and binds per-run dependencies with
    ``runtime_context``; live clients and credentials never enter the public schema.

    Interrupt-based flows (candidate selection, headless ingestion wait) additionally
    require a checkpointer; pass one via ``checkpointer=``.
    """

    builder: StateGraph[AgentGraphState, AgentRuntimeContext, AgentGraphInput, AgentGraphOutput] = (
        StateGraph(
            AgentGraphState,
            context_schema=None if chat else AgentRuntimeContext,
            input_schema=AgentGraphInput,
            output_schema=AgentGraphOutput,
        )
    )

    def add_node(name: str, action: Callable[..., Awaitable[dict[str, Any]]]) -> None:
        if runtime_context is None:
            builder.add_node(name, action)
            return

        async def bound(state: AgentGraphState) -> dict[str, Any]:
            token = _BOUND_CONTEXT.set(runtime_context)
            try:
                return await action(state)
            finally:
                _BOUND_CONTEXT.reset(token)

        builder.add_node(name, bound)

    add_node(VALIDATE_REQUEST, validate_request)
    add_node(RESOLVE_CANDIDATES, resolve_candidates)
    add_node(SELECT_DOCUMENT, select_document)
    add_node(INGEST_IF_NEEDED, ingest_if_needed)
    add_node(ENSURE_READY, ensure_ready)
    add_node(PLAN_TASK, plan_task)
    add_node(RETRIEVE_EVIDENCE, retrieve_evidence)
    add_node(EXPAND_EVIDENCE, expand_evidence)
    add_node(VALIDATE_EVIDENCE, validate_evidence)
    add_node(OUTLINE_FALLBACK, outline_fallback)
    add_node(CALCULATE, calculate)
    add_node(SYNTHESIZE, synthesize)
    add_node(GUARD_ANSWER, guard_answer)

    if chat:
        from .chat import prepare_chat, render_answer, wait_ingestion_native

        add_node("prepare_chat", prepare_chat)
        add_node("render_answer", render_answer)
        add_node(WAIT_INGESTION, wait_ingestion_native)
        builder.add_edge(START, "prepare_chat")
        builder.add_conditional_edges(
            "prepare_chat", lambda state: VALIDATE_REQUEST if state.get("question") else END
        )
    else:
        add_node(WAIT_INGESTION, wait_ingestion)
        builder.add_edge(START, VALIDATE_REQUEST)
    builder.add_conditional_edges(
        VALIDATE_REQUEST,
        _route_after_validate,
        {
            ENSURE_READY: ENSURE_READY,
            RESOLVE_CANDIDATES: RESOLVE_CANDIDATES,
            SYNTHESIZE: SYNTHESIZE,
        },
    )
    builder.add_conditional_edges(
        RESOLVE_CANDIDATES,
        _route_after_resolve,
        {SELECT_DOCUMENT: SELECT_DOCUMENT, SYNTHESIZE: SYNTHESIZE},
    )
    builder.add_conditional_edges(
        SELECT_DOCUMENT,
        _route_after_select,
        {INGEST_IF_NEEDED: INGEST_IF_NEEDED, SYNTHESIZE: SYNTHESIZE},
    )
    builder.add_conditional_edges(
        INGEST_IF_NEEDED,
        _route_after_ingest,
        {ENSURE_READY: ENSURE_READY, SYNTHESIZE: SYNTHESIZE},
    )
    builder.add_conditional_edges(
        ENSURE_READY,
        _route_after_ensure,
        {PLAN_TASK: PLAN_TASK, WAIT_INGESTION: WAIT_INGESTION, SYNTHESIZE: SYNTHESIZE},
    )
    builder.add_conditional_edges(
        WAIT_INGESTION,
        lambda state: SYNTHESIZE if state.get("error") else ENSURE_READY,
    )
    builder.add_conditional_edges(
        PLAN_TASK,
        _route_after_plan,
        {RETRIEVE_EVIDENCE: RETRIEVE_EVIDENCE, SYNTHESIZE: SYNTHESIZE},
    )
    builder.add_conditional_edges(
        RETRIEVE_EVIDENCE,
        _route_after_retrieve,
        {EXPAND_EVIDENCE: EXPAND_EVIDENCE, SYNTHESIZE: SYNTHESIZE},
    )
    builder.add_conditional_edges(
        EXPAND_EVIDENCE,
        _route_after_expand,
        {VALIDATE_EVIDENCE: VALIDATE_EVIDENCE, SYNTHESIZE: SYNTHESIZE},
    )
    builder.add_conditional_edges(
        VALIDATE_EVIDENCE,
        _route_after_validate_evidence,
        {
            CALCULATE: CALCULATE,
            SYNTHESIZE: SYNTHESIZE,
            OUTLINE_FALLBACK: OUTLINE_FALLBACK,
            RETRIEVE_EVIDENCE: RETRIEVE_EVIDENCE,
        },
    )
    builder.add_conditional_edges(
        OUTLINE_FALLBACK,
        _route_after_outline_fallback,
        {VALIDATE_EVIDENCE: VALIDATE_EVIDENCE, SYNTHESIZE: SYNTHESIZE},
    )
    builder.add_edge(CALCULATE, SYNTHESIZE)
    builder.add_edge(SYNTHESIZE, GUARD_ANSWER)
    if chat:
        builder.add_edge(GUARD_ANSWER, "render_answer")
        builder.add_edge("render_answer", END)
    else:
        builder.add_edge(GUARD_ANSWER, END)
    return builder.compile(checkpointer=checkpointer)


def output_as_result(output: dict[str, Any]) -> AgentRunOutput:
    """Validate the raw graph output dict against the public run contract."""

    return AgentRunOutput.model_validate(
        {
            "answer": output.get("answer"),
            "document": output.get("document"),
            "tool_calls": output.get("tool_calls", 0),
            "warnings": output.get("warnings", []),
        }
    )


__all__ = [
    "CALCULATE",
    "CALCULATING_TASK_TYPES",
    "ENSURE_READY",
    "EXPAND_EVIDENCE",
    "GUARD_ANSWER",
    "INGEST_IF_NEEDED",
    "OUTLINE_FALLBACK",
    "P0_SUPPORTED_TASK_TYPES",
    "PLAN_TASK",
    "RESOLVE_CANDIDATES",
    "RETRIEVE_EVIDENCE",
    "SELECT_DOCUMENT",
    "SYNTHESIZE",
    "VALIDATE_EVIDENCE",
    "VALIDATE_REQUEST",
    "WAIT_INGESTION",
    "build_agent_graph",
    "output_as_result",
]
