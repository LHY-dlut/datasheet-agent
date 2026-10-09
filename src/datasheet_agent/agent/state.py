"""LangGraph state and runtime context for the datasheet agent.

The state is the checkpointed part of the run and therefore holds only data:
request fields, resolved document identity, plan, evidence, calculation
records and the guarded answer. Delegated credentials (``MCPAuthHeaders``)
and live clients never enter the state — they live in the per-invocation
:class:`AgentRuntimeContext` handed to ``graph.ainvoke(..., context=...)``,
or are bound per run by the native server factory; neither is checkpointed.
"""

from __future__ import annotations

import operator
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Annotated, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph import add_messages

from datasheet_agent.config import Settings

from .llm import AgentLLMPort
from .mcp_client import KnowledgeBasePort, MCPAuthHeaders
from .models import (
    AgentAnswer,
    AgentDocumentRef,
    AgentEvidence,
    AgentFlowError,
    CalculationRecord,
    DatasheetCandidate,
    OutlineSection,
    RequirementAssessment,
    TaskPlan,
)


def merge_evidence(
    existing: list[AgentEvidence], incoming: list[AgentEvidence]
) -> list[AgentEvidence]:
    """Merge evidence by ``chunk_id``; later entries replace earlier ones."""

    merged = {item.chunk_id: item for item in existing}
    for item in incoming:
        merged[item.chunk_id] = item
    return list(merged.values())


class AgentGraphInput(TypedDict, total=False):
    """Messages or a direct question/document selector at graph entry."""

    messages: Annotated[list[AnyMessage], add_messages]
    question: str
    document_id: str | None
    component_code: str | None
    file_name: str | None


class AgentGraphOutput(TypedDict, total=False):
    """Channels exposed as the graph result; validates as ``AgentRunOutput``."""

    messages: Annotated[list[AnyMessage], add_messages]
    answer: AgentAnswer | None
    document: AgentDocumentRef | None
    tool_calls: int
    warnings: list[str]


class AgentGraphState(AgentGraphInput, total=False):
    """Full checkpointed state of one agent run.

    Mirrors the output channels (``answer``, ``document``, ``tool_calls``,
    ``warnings``) but attaches reducers to the additive ones. List channels
    append across retrieval rounds; everything else is last-value-wins.
    """

    selected_file_name: str | None
    candidates: list[DatasheetCandidate]
    ingestion_status: str | None
    ingestion_started_at: float | None
    error: AgentFlowError | None
    plan: TaskPlan | None
    evidence: Annotated[list[AgentEvidence], merge_evidence]
    requirement_assessments: list[RequirementAssessment]
    evidence_recommendation: str
    evidence_next: str
    retrieval_round: int
    fallback_used: bool
    outline_sections: list[OutlineSection]
    read_section_ids: list[str]
    pending_chunk_ids: list[str]
    pending_matches: dict[str, list[str]]
    calculations: Annotated[list[CalculationRecord], operator.add]
    tool_calls: Annotated[int, operator.add]
    warnings: Annotated[list[str], operator.add]
    answer: AgentAnswer | None
    document: AgentDocumentRef | None


@dataclass(frozen=True)
class AgentRuntimeContext:
    """Per-invocation dependencies; never checkpointed.

    ``auth`` carries the delegated SRM identity for MCP calls; ``kb`` and
    ``llm`` are live clients; ``settings`` supplies the run budgets.
    """

    kb: KnowledgeBasePort
    llm: AgentLLMPort
    settings: Settings
    auth: MCPAuthHeaders | None = None
    request_id: str | None = None
    auth_loader: Callable[[], Awaitable[MCPAuthHeaders]] | None = None


__all__ = [
    "AgentGraphInput",
    "AgentGraphOutput",
    "AgentGraphState",
    "AgentRuntimeContext",
    "merge_evidence",
]
