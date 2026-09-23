"""End-to-end graph tests with a Fake LLM and a Fake knowledge base.

Every scenario drives the real LangGraph state machine (nodes, routes,
interrupts, guards) and only replaces the two ports: ``AgentLLMPort`` and
``KnowledgeBasePort``. The delegated SRM token used here is asserted to never
appear anywhere in the checkpointed state.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command
from pydantic import SecretStr

from datasheet_agent.agent.deterministic import format_decimal
from datasheet_agent.agent.graph import build_agent_graph, output_as_result
from datasheet_agent.agent.llm import AgentLLMError
from datasheet_agent.agent.mcp_client import MCPAuthHeaders
from datasheet_agent.agent.models import (
    AgentConfidence,
    AgentParameterValue,
    AnswerDraft,
    AnswerType,
    CalculationInput,
    CalculationPlan,
    DatasheetCandidate,
    DatasheetFileType,
    DocumentLifecycleStatus,
    ElementCounts,
    EvidenceEvaluation,
    EvidenceHit,
    EvidenceRecommendation,
    EvidenceRequirement,
    ExtractBitsCalculation,
    FormatBinaryCalculation,
    FormulaCalculation,
    IngestionArtifacts,
    IngestionStatusResult,
    OutlineSection,
    ParameterValueKind,
    RequirementAssessment,
    ResolveDatasheetResult,
    SearchEvidenceResult,
    SectionBlock,
    SectionElementType,
    TaskPlan,
    TaskType,
    ValueQualifier,
)
from datasheet_agent.agent.state import AgentRuntimeContext
from datasheet_agent.config import Settings

TOKEN = "tok-DO-NOT-LEAK-cafe"
NOW = datetime(2026, 9, 23, 12, 0, 0, tzinfo=UTC)


def make_settings(**overrides: Any) -> Settings:
    defaults: dict[str, Any] = {"_env_file": None}
    defaults.update(overrides)
    return Settings(**defaults)


def candidate(
    file_name: str,
    *,
    ingestible: bool,
    file_type: DatasheetFileType = DatasheetFileType.PDF,
) -> DatasheetCandidate:
    return DatasheetCandidate(
        material_code="M0001",
        item_uuid="uuid-1",
        brand_style="ACME",
        item_name="MCU datasheet",
        file_name=file_name,
        file_type=file_type,
        file_size=1024,
        ingestible=ingestible,
    )


def artifacts() -> IngestionArtifacts:
    return IngestionArtifacts(
        markdown=True,
        result_package=True,
        middle_json=True,
        content_list=True,
        images=True,
        chunks=True,
    )


class FakeKB:
    """Scripted KnowledgeBasePort; records every call for assertions."""

    def __init__(
        self,
        *,
        document_id: str = "doc-1",
        revision: str | None = "Rev. A",
        artifact_version: str = "av1",
        status_sequence: Sequence[DocumentLifecycleStatus] = (),
        candidates: Sequence[DatasheetCandidate] | None = None,
        search_hits: dict[str, Sequence[EvidenceHit]] | None = None,
        evidence_details: dict[str, str] | None = None,
        evidence_versions: dict[str, str] | None = None,
        outline_sections: Sequence[OutlineSection] | None = None,
        section_blocks: dict[str, Sequence[SectionBlock]] | None = None,
    ) -> None:
        self.document_id = document_id
        self.revision = revision
        self.artifact_version = artifact_version
        self._status_sequence = list(status_sequence)
        self.candidates = list(candidates or [])
        self.search_hits = dict(search_hits or {})
        self.evidence_details = dict(evidence_details or {})
        self.evidence_versions = dict(evidence_versions or {})
        self.outline_sections = list(outline_sections or [])
        self.section_blocks = dict(section_blocks or {})
        self.calls: dict[str, int] = {}
        self.ingest_calls: list[dict[str, Any]] = []
        self.search_calls: list[list[Any]] = []
        self.auth_headers_seen: list[dict[str, str] | None] = []

    def _record(self, name: str, auth: MCPAuthHeaders | None) -> None:
        self.calls[name] = self.calls.get(name, 0) + 1
        self.auth_headers_seen.append(auth.http_headers() if auth else None)

    async def resolve_datasheet(
        self,
        component_code: str,
        *,
        auth: MCPAuthHeaders | None = None,
        request_id: str | None = None,
    ) -> ResolveDatasheetResult:
        self._record("resolve_datasheet", auth)
        return ResolveDatasheetResult(
            trace_id="trace-resolve",
            component_code=component_code,
            total_count=len(self.candidates),
            candidates=list(self.candidates),
        )

    async def ingest_datasheet(
        self,
        component_code: str,
        *,
        file_name: str | None = None,
        auth: MCPAuthHeaders | None = None,
        request_id: str | None = None,
    ) -> Any:
        from datasheet_agent.agent.models import IngestDatasheetResult

        self._record("ingest_datasheet", auth)
        self.ingest_calls.append({"component_code": component_code, "file_name": file_name})
        return IngestDatasheetResult(
            trace_id="trace-ingest",
            document_id=self.document_id,
            mineru_task_id="task-1",
            status=DocumentLifecycleStatus.PARSING,
            reused=False,
        )

    async def get_ingestion_status(
        self,
        document_id: str,
        *,
        auth: MCPAuthHeaders | None = None,
        request_id: str | None = None,
    ) -> IngestionStatusResult:
        self._record("get_ingestion_status", auth)
        if self._status_sequence:
            status = (
                self._status_sequence.pop(0)
                if len(self._status_sequence) > 1
                else self._status_sequence[0]
            )
        else:
            status = DocumentLifecycleStatus.READY
        return IngestionStatusResult(
            trace_id="trace-status",
            document_id=document_id,
            status=status,
            mineru_task_id="task-1",
            remote_status=None,
            attempts=1,
            chunk_count=42,
            error=None,
            artifacts=artifacts(),
            updated_at=NOW,
        )

    async def search_evidence(
        self,
        document_id: str,
        queries: Sequence[Any],
        *,
        mode: Any = None,
        rerank: bool = True,
        auth: MCPAuthHeaders | None = None,
        request_id: str | None = None,
    ) -> SearchEvidenceResult:
        from datasheet_agent.agent.models import QueryEvidenceResult

        self._record("search_evidence", auth)
        self.search_calls.append(list(queries))
        results = [
            QueryEvidenceResult(
                query_id=query.query_id,
                evidence=list(self.search_hits.get(query.query_id, ())),
                truncated=False,
            )
            for query in queries
        ]
        return SearchEvidenceResult(
            trace_id="trace-search",
            document_id=self.document_id,
            revision=self.revision,
            artifact_version=self.artifact_version,
            results=results,
        )

    async def get_evidence(
        self,
        chunk_id: str,
        *,
        expected_document_id: str | None = None,
        auth: MCPAuthHeaders | None = None,
        request_id: str | None = None,
    ) -> Any:
        from datasheet_agent.agent.models import (
            EvidenceDetail,
            EvidenceDetailResult,
        )

        self._record("get_evidence", auth)
        version = self.evidence_versions.get(chunk_id, self.artifact_version)
        return EvidenceDetailResult(
            trace_id="trace-evidence",
            document_id=self.document_id,
            revision=self.revision,
            artifact_version=version,
            evidence=EvidenceDetail(
                chunk_id=chunk_id,
                content=self.evidence_details.get(chunk_id, f"fallback content {chunk_id}"),
                page=12,
                section_id="sec-1",
                section_title="Electrical Characteristics",
                element_type="table_row",
            ),
        )

    async def get_document_outline(
        self,
        document_id: str,
        *,
        cursor: str | None = None,
        limit: int | None = None,
        auth: MCPAuthHeaders | None = None,
        request_id: str | None = None,
    ) -> Any:
        from datasheet_agent.agent.models import DocumentOutlineResult

        self._record("get_document_outline", auth)
        return DocumentOutlineResult(
            trace_id="trace-outline",
            document_id=self.document_id,
            revision=self.revision,
            artifact_version=self.artifact_version,
            sections=list(self.outline_sections),
            truncated=False,
        )

    async def read_document_sections(
        self,
        document_id: str,
        section_ids: Sequence[str],
        *,
        element_types: Sequence[SectionElementType | str] | None = None,
        cursor: str | None = None,
        limit: int | None = None,
        auth: MCPAuthHeaders | None = None,
        request_id: str | None = None,
    ) -> Any:
        from datasheet_agent.agent.models import SectionReadResult

        self._record("read_document_sections", auth)
        blocks: list[SectionBlock] = []
        for section_id in section_ids:
            for index, block in enumerate(self.section_blocks.get(section_id, ())):
                blocks.append(
                    SectionBlock(
                        block_id=block.block_id,
                        chunk_id=block.chunk_id,
                        section_id=block.section_id,
                        sequence=index,
                        element_type=block.element_type,
                        content=block.content,
                        page=block.page,
                    )
                )
        return SectionReadResult(
            trace_id="trace-read",
            document_id=self.document_id,
            revision=self.revision,
            artifact_version=self.artifact_version,
            blocks=blocks,
            truncated=False,
        )

    async def get_document_artifact(self, *args: Any, **kwargs: Any) -> Any:
        raise NotImplementedError

    async def validate_tools(
        self, *, auth: MCPAuthHeaders | None = None, request_id: str | None = None
    ) -> list[str]:
        return []


class FakeLLM:
    """Scripted AgentLLMPort: pops queued responses in call order."""

    def __init__(self, responses: Sequence[Any]) -> None:
        self._queue = list(responses)
        self.prompts: list[tuple[type, str]] = []

    async def complete_structured(self, prompt: str, output_model: type) -> Any:
        self.prompts.append((output_model, prompt))
        if not self._queue:
            raise AgentLLMError(f"no scripted response for {output_model.__name__}")
        item = self._queue.pop(0)
        if isinstance(item, Exception):
            raise item
        if callable(item):
            item = item()
        assert isinstance(item, output_model), (
            f"scripted {type(item).__name__} is not {output_model.__name__}"
        )
        return item


def hit(chunk_id: str, excerpt: str) -> EvidenceHit:
    return EvidenceHit(
        chunk_id=chunk_id,
        excerpt=excerpt,
        page=12,
        section_id="sec-1",
        section_title="Electrical Characteristics",
        element_type="table_row",
        rerank_score=0.98,
    )


def requirement(
    requirement_id: str = "r1",
    query: str = "VIH EN high-level input voltage min",
    *,
    section_ids: Sequence[str] = (),
) -> EvidenceRequirement:
    return EvidenceRequirement(
        requirement_id=requirement_id,
        description="VIH 参数及测试条件",
        query=query,
        section_ids=list(section_ids),
    )


def plan(
    task_type: TaskType = TaskType.LOCAL_FACT,
    *,
    needs_calculation: bool = False,
    requirements: Sequence[EvidenceRequirement] | None = None,
) -> TaskPlan:
    return TaskPlan(
        task_type=task_type,
        reason="",
        evidence_requirements=list(requirements if requirements is not None else [requirement()]),
        needs_calculation=needs_calculation,
    )


def evaluation(
    satisfied: bool = True,
    recommendation: EvidenceRecommendation = EvidenceRecommendation.DONE,
    refined_query: str | None = None,
) -> EvidenceEvaluation:
    return EvidenceEvaluation(
        assessments=[
            RequirementAssessment(
                requirement_id="r1", satisfied=satisfied, refined_query=refined_query
            )
        ],
        recommendation=recommendation,
        reason="",
    )


def parameter(
    value: str,
    *,
    kind: str = "source",
    calculation_id: str | None = None,
    name: str = "VIH",
    evidence_ids: Sequence[str] = ("chunk-1",),
) -> AgentParameterValue:
    return AgentParameterValue(
        name=name,
        value=value,
        unit="V",
        qualifier=ValueQualifier.MIN,
        kind=ParameterValueKind(kind),
        evidence_ids=list(evidence_ids),
        calculation_id=calculation_id,
    )


def draft(
    conclusion: str = "VIH 最小值为 1.2 V。",
    *,
    answerable: bool = True,
    citations: Sequence[str] = ("chunk-1",),
    parameters: Sequence[AgentParameterValue] | None = None,
    confidence: AgentConfidence = AgentConfidence.HIGH,
) -> AnswerDraft:
    return AnswerDraft(
        answerable=answerable,
        reason="" if answerable else "证据不足",
        conclusion=conclusion if answerable else "",
        parameter_values=list(parameters if parameters is not None else [parameter("1.2")]),
        conditions={"VCC": "3.3 V"},
        applicable_mpn=["TPS5430"],
        citations=list(citations),
        confidence=confidence,
    )


def context_for(
    kb: FakeKB,
    llm: FakeLLM,
    settings: Settings | None = None,
    *,
    auth: MCPAuthHeaders | None = None,
) -> AgentRuntimeContext:
    return AgentRuntimeContext(
        kb=kb,  # type: ignore[arg-type]
        llm=llm,  # type: ignore[arg-type]
        settings=settings or make_settings(),
        auth=auth,
        request_id="req-1",
    )


def auth_headers() -> MCPAuthHeaders:
    return MCPAuthHeaders(
        coclaw_empno="10293467", coclaw_token=SecretStr(TOKEN), coclaw_appcode="app"
    )


def interrupt_payload(result: dict[str, Any]) -> dict[str, Any]:
    interrupts = result.get("__interrupt__")
    assert interrupts, f"expected an interrupt, got keys {sorted(result)}"
    payload = interrupts[0].value
    json.dumps(payload)  # payload must stay JSON serializable
    return payload


async def run_graph(
    payload: dict[str, Any],
    ctx: AgentRuntimeContext,
    thread: str = "t",
) -> dict[str, Any]:
    graph = build_agent_graph(checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": thread}}
    return await graph.ainvoke(payload, config=config, context=ctx)


async def run_graph_with_resume(
    payload: dict[str, Any],
    ctx: AgentRuntimeContext,
    resume: Any,
    thread: str = "t",
) -> tuple[dict[str, Any], dict[str, Any]]:
    graph = build_agent_graph(checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": thread}}
    first = await graph.ainvoke(payload, config=config, context=ctx)
    payload_dict = interrupt_payload(first)
    final = await graph.ainvoke(Command(resume=resume), config=config, context=ctx)
    return payload_dict, final


def walk_strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for v in value.values() for s in walk_strings(v)]
    if isinstance(value, (list, tuple)):
        return [s for v in value for s in walk_strings(v)]
    if hasattr(value, "model_dump"):
        return walk_strings(value.model_dump())
    return []


# Scenarios ------------------------------------------------------------------------


async def test_document_entry_ready_answers_with_citations() -> None:
    kb = FakeKB(
        search_hits={"r1": [hit("chunk-1", "VIH min 1.2 V")]},
        evidence_details={"chunk-1": "Electrical Characteristics | VIH | min 1.2 V | VCC=3.3 V"},
    )
    llm = FakeLLM([plan(), evaluation(), draft()])
    ctx = context_for(kb, llm)

    result = await run_graph(
        {"question": "VIH 最小值是多少？", "document_id": "doc-1", "component_code": None},
        ctx,
    )
    run = output_as_result(result)

    assert run.answer is not None
    assert run.answer.answer_type is AnswerType.FINAL
    assert run.answer.conclusion == "VIH 最小值为 1.2 V。"
    assert [item.chunk_id for item in run.answer.evidence] == ["chunk-1"]
    assert run.answer.parameter_values[0].value == "1.2"
    assert run.answer.documents[0].artifact_version == "av1"
    assert run.answer.coverage.evidence_requirements_met == 1
    assert run.answer.confidence is AgentConfidence.HIGH
    assert "1.2" in run.answer.markdown and "chunk-1" in run.answer.markdown
    # 1x get_ingestion_status + 1 search + 1 get_evidence on the document path
    assert run.tool_calls == 3
    assert kb.calls["search_evidence"] == 1
    assert [model for model, _ in llm.prompts] == [TaskPlan, EvidenceEvaluation, AnswerDraft]


async def test_component_entry_unique_candidate_auto_selects() -> None:
    kb = FakeKB(
        candidates=[
            candidate("mcu-datasheet.pdf", ingestible=True),
            candidate("mcu-datasheet.docx", ingestible=False, file_type=DatasheetFileType.DOCX),
        ],
        search_hits={"r1": [hit("chunk-1", "VIH min 1.2 V")]},
        evidence_details={"chunk-1": "VIH min 1.2 V"},
    )
    llm = FakeLLM([plan(), evaluation(), draft()])
    ctx = context_for(kb, llm, auth=auth_headers())

    result = await run_graph(
        {"question": "VIH？", "document_id": None, "component_code": "123456789012"}, ctx
    )
    run = output_as_result(result)

    assert run.answer is not None
    assert run.answer.answer_type is AnswerType.FINAL
    assert kb.ingest_calls == [{"component_code": "123456789012", "file_name": "mcu-datasheet.pdf"}]
    assert run.document is not None
    assert run.document.document_id == "doc-1"
    assert run.tool_calls == 5
    assert all(headers is not None for headers in kb.auth_headers_seen)
    assert kb.auth_headers_seen[0]["coclaw-token"] == TOKEN


async def test_multiple_candidates_interrupt_then_resume() -> None:
    kb = FakeKB(
        candidates=[
            candidate("mcu-v1.pdf", ingestible=True),
            candidate("mcu-v2.pdf", ingestible=True),
        ],
        search_hits={"r1": [hit("chunk-1", "VIH min 1.2 V")]},
        evidence_details={"chunk-1": "VIH min 1.2 V"},
    )
    llm = FakeLLM([plan(), evaluation(), draft()])
    ctx = context_for(kb, llm)

    payload, final = await run_graph_with_resume(
        {"question": "VIH？", "document_id": None, "component_code": "123456789012"},
        ctx,
        resume={"file_name": "mcu-v2.pdf"},
    )
    run = output_as_result(final)

    assert payload["type"] == "document_selection"
    assert [item["file_name"] for item in payload["candidates"]] == [
        "mcu-v1.pdf",
        "mcu-v2.pdf",
    ]
    assert kb.ingest_calls == [{"component_code": "123456789012", "file_name": "mcu-v2.pdf"}]
    assert run.answer is not None
    assert run.answer.answer_type is AnswerType.FINAL


async def test_select_document_rejects_resume_outside_candidates() -> None:
    kb = FakeKB(
        candidates=[
            candidate("mcu-v1.pdf", ingestible=True),
            candidate("mcu-v2.pdf", ingestible=True),
        ]
    )
    llm = FakeLLM([])
    ctx = context_for(kb, llm)

    _, final = await run_graph_with_resume(
        {"question": "VIH？", "document_id": None, "component_code": "123456789012"},
        ctx,
        resume={"file_name": "not-a-candidate.pdf"},
    )
    run = output_as_result(final)

    assert run.answer is not None
    assert run.answer.answer_type is AnswerType.REFUSAL
    assert "INVALID_REQUEST" in " ".join(run.answer.warnings)
    assert kb.ingest_calls == []


async def test_request_file_name_skips_selection_interrupt() -> None:
    kb = FakeKB(
        candidates=[
            candidate("mcu-v1.pdf", ingestible=True),
            candidate("mcu-v2.pdf", ingestible=True),
        ],
        search_hits={"r1": [hit("chunk-1", "VIH min 1.2 V")]},
        evidence_details={"chunk-1": "VIH min 1.2 V"},
    )
    llm = FakeLLM([plan(), evaluation(), draft()])
    ctx = context_for(kb, llm)

    result = await run_graph(
        {
            "question": "VIH？",
            "document_id": None,
            "component_code": "123456789012",
            "file_name": "mcu-v2.pdf",
        },
        ctx,
    )
    run = output_as_result(result)

    assert run.answer is not None
    assert run.answer.answer_type is AnswerType.FINAL
    assert kb.ingest_calls == [{"component_code": "123456789012", "file_name": "mcu-v2.pdf"}]


async def test_request_file_name_outside_candidates_refuses() -> None:
    kb = FakeKB(
        candidates=[
            candidate("mcu-v1.pdf", ingestible=True),
            candidate("mcu-v2.pdf", ingestible=True),
        ]
    )
    llm = FakeLLM([])
    ctx = context_for(kb, llm)

    result = await run_graph(
        {
            "question": "VIH？",
            "document_id": None,
            "component_code": "123456789012",
            "file_name": "mcu-v3.pdf",
        },
        ctx,
    )
    run = output_as_result(result)

    assert run.answer is not None
    assert run.answer.answer_type is AnswerType.REFUSAL
    assert "INVALID_REQUEST" in " ".join(run.answer.warnings)
    assert "mcu-v3.pdf" in run.answer.conclusion
    assert kb.ingest_calls == []


async def test_request_file_name_with_document_id_refuses() -> None:
    kb = FakeKB()
    llm = FakeLLM([])
    ctx = context_for(kb, llm)

    result = await run_graph(
        {"question": "VIH？", "document_id": "doc-1", "file_name": "mcu.pdf"}, ctx
    )
    run = output_as_result(result)

    assert run.answer is not None
    assert run.answer.answer_type is AnswerType.REFUSAL
    assert "file_name 仅可与 component_code 一起提供" in run.answer.conclusion
    assert kb.calls == {}


async def test_ingestion_wait_commits_every_poll_across_interrupts() -> None:
    kb = FakeKB(
        status_sequence=[
            DocumentLifecycleStatus.PARSING,
            DocumentLifecycleStatus.INDEXING,
            DocumentLifecycleStatus.READY,
        ],
        search_hits={"r1": [hit("chunk-1", "VIH min 1.2 V")]},
        evidence_details={"chunk-1": "VIH min 1.2 V"},
    )
    llm = FakeLLM([plan(), evaluation(), draft()])
    ctx = context_for(kb, llm)

    graph = build_agent_graph(checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": "wait-twice"}}
    first = await graph.ainvoke(
        {"question": "VIH？", "document_id": "doc-1", "component_code": None},
        config=config,
        context=ctx,
    )
    payload1 = interrupt_payload(first)
    assert payload1["type"] == "ingestion_wait"
    assert payload1["document_id"] == "doc-1"
    assert payload1["status"] == "parsing"
    # The poll behind the first interrupt is already committed to the checkpoint.
    assert (await graph.aget_state(config)).values["tool_calls"] == 1

    second = await graph.ainvoke(Command(resume=True), config=config, context=ctx)
    payload2 = interrupt_payload(second)
    assert payload2["type"] == "ingestion_wait"
    assert payload2["status"] == "indexing"
    assert (await graph.aget_state(config)).values["tool_calls"] == 2

    final = await graph.ainvoke(Command(resume=True), config=config, context=ctx)
    run = output_as_result(final)

    assert run.answer is not None
    assert run.answer.answer_type is AnswerType.FINAL
    assert kb.calls["get_ingestion_status"] == 3
    # 3 committed polls + 1 search + 1 evidence expansion.
    assert run.tool_calls == 5


async def test_zero_candidates_refuses_without_llm_calls() -> None:
    kb = FakeKB(candidates=[])
    llm = FakeLLM([])
    ctx = context_for(kb, llm)

    result = await run_graph(
        {"question": "VIH？", "document_id": None, "component_code": "123456789012"}, ctx
    )
    run = output_as_result(result)

    assert run.answer is not None
    assert run.answer.answer_type is AnswerType.REFUSAL
    assert "没有可入库的 PDF 候选" in run.answer.conclusion
    assert any("NO_INGESTIBLE_CANDIDATE" in item for item in run.answer.warnings)
    assert llm.prompts == []


async def test_empty_search_result_refuses_without_answer_llm() -> None:
    kb = FakeKB(search_hits={"r1": []})
    llm = FakeLLM([plan()])
    ctx = context_for(kb, llm)

    result = await run_graph(
        {"question": "VIH？", "document_id": "doc-1", "component_code": None}, ctx
    )
    run = output_as_result(result)

    assert run.answer is not None
    assert run.answer.answer_type is AnswerType.REFUSAL
    assert "未返回任何证据" in run.answer.conclusion
    # Empty evidence short-circuits validate_evidence: no evaluation LLM call.
    assert [model for model, _ in llm.prompts] == [TaskPlan]


async def test_search_never_sends_filters_or_cursor() -> None:
    # The phase-1 knowledge base MCP server rejects per-query filters/cursor
    # with INVALID_REQUEST, so even a plan full of narrowing hints must not
    # leak them into the search request.
    kb = FakeKB(
        search_hits={"r1": [hit("chunk-1", "VIH min 1.2 V")]},
        evidence_details={"chunk-1": "VIH min 1.2 V"},
    )
    llm = FakeLLM(
        [
            plan(
                requirements=[
                    EvidenceRequirement(
                        requirement_id="r1",
                        description="VIH 参数及测试条件",
                        query="VIH EN high-level input voltage min",
                        section_ids=["sec-1", "sec-2"],
                        element_types=[SectionElementType.TABLE],
                        page_from=3,
                        page_to=7,
                        applicable_mpn="TPS5430",
                    )
                ]
            ),
            evaluation(),
            draft(),
        ]
    )
    ctx = context_for(kb, llm)

    result = await run_graph(
        {"question": "VIH？", "document_id": "doc-1", "component_code": None}, ctx
    )
    run = output_as_result(result)

    assert run.answer is not None
    assert run.answer.answer_type is AnswerType.FINAL
    assert len(kb.search_calls) == 1
    for query in kb.search_calls[0]:
        assert query.filters is None
        assert query.cursor is None
        payload = query.model_dump(mode="json", exclude_none=True)
        assert "filters" not in payload
        assert "cursor" not in payload


async def test_refetch_is_bounded_by_max_retrieval_rounds() -> None:
    settings = make_settings(agent_max_retrieval_rounds=2)
    kb = FakeKB(
        search_hits={"r1": [hit("chunk-1", "VIH min 1.2 V")]},
        evidence_details={"chunk-1": "VIH min 1.2 V"},
    )
    llm = FakeLLM(
        [
            plan(),
            evaluation(False, EvidenceRecommendation.REFETCH, "VIH threshold input high"),
            evaluation(False, EvidenceRecommendation.REFETCH, "VIH input threshold voltage"),
            evaluation(False, EvidenceRecommendation.REFETCH, "logic input high level"),
            draft(answerable=False),
        ]
    )
    ctx = context_for(kb, llm, settings)

    result = await run_graph(
        {"question": "VIH？", "document_id": "doc-1", "component_code": None}, ctx
    )
    run = output_as_result(result)

    assert kb.calls["search_evidence"] == 1 + 2
    assert run.answer is not None
    assert run.answer.answer_type is AnswerType.REFUSAL
    assert run.answer.coverage.retrieval_rounds == 2
    assert any("上限" in item for item in run.warnings + run.answer.coverage.notes)


async def test_calculation_task_derives_value_from_record() -> None:
    from decimal import Decimal, localcontext

    with localcontext() as context:
        context.prec = 50
        ratio = format_decimal(Decimal("1.2") / Decimal("3.3"))

    kb = FakeKB(
        search_hits={"r1": [hit("chunk-1", "VIH min 1.2 V")]},
        evidence_details={"chunk-1": "VIH min 1.2 V"},
    )
    calc_plan = CalculationPlan(
        calculations=[
            FormulaCalculation(
                operation="formula",
                expression="vih_min / vcc",
                inputs=[
                    CalculationInput(
                        name="vih_min",
                        value="1.2",
                        unit="V",
                        source="evidence",
                        evidence_id="chunk-1",
                    ),
                    CalculationInput(
                        name="vcc",
                        value="3.3",
                        unit="V",
                        source="user_input",
                        evidence_id=None,
                    ),
                ],
                result_unit="V/V",
            )
        ]
    )
    llm = FakeLLM(
        [
            plan(TaskType.CALCULATION, needs_calculation=True),
            evaluation(),
            calc_plan,
            draft(
                conclusion=f"VIH 与 VCC 之比为 {ratio}。",
                parameters=[parameter(ratio, kind="derived", calculation_id="calc-1")],
            ),
        ]
    )
    ctx = context_for(kb, llm)

    result = await run_graph(
        {"question": "VIH 是 VCC 的多少？", "document_id": "doc-1", "component_code": None},
        ctx,
    )
    run = output_as_result(result)

    assert run.answer is not None
    assert run.answer.answer_type is AnswerType.FINAL
    assert run.answer.calculations[0].calculation_id == "calc-1"
    assert run.answer.calculations[0].result.startswith("0.3636")
    assert run.answer.parameter_values[0].value == ratio
    assert run.answer.parameter_values[0].calculation_id == "calc-1"
    assert run.tool_calls == 3


async def test_calculation_skips_unverified_evidence_inputs() -> None:
    kb = FakeKB(
        search_hits={"r1": [hit("chunk-1", "VIH min 1.2 V; tSU 3.3 μs")]},
        evidence_details={"chunk-1": "VIH min 1.2 V; tSU 3.3 μs"},
    )
    calc_plan = CalculationPlan(
        calculations=[
            # calc-1: value 1.5 never occurs in chunk-1 -> skip.
            FormulaCalculation(
                operation="formula",
                expression="vih / 1",
                inputs=[
                    CalculationInput(
                        name="vih",
                        value="1.5",
                        unit="V",
                        source="evidence",
                        evidence_id="chunk-1",
                    )
                ],
            ),
            # calc-2: value 3.3 occurs, but the unit mA contradicts the
            # evidence's μs/V -> skip.
            FormulaCalculation(
                operation="formula",
                expression="tsu * 1",
                inputs=[
                    CalculationInput(
                        name="tsu",
                        value="3.3",
                        unit="mA",
                        source="evidence",
                        evidence_id="chunk-1",
                    )
                ],
            ),
            # calc-3: "us" must fold with the evidence's "μs" -> execute.
            FormulaCalculation(
                operation="formula",
                expression="vih + tsu",
                inputs=[
                    CalculationInput(
                        name="vih",
                        value="1.2",
                        unit="V",
                        source="evidence",
                        evidence_id="chunk-1",
                    ),
                    CalculationInput(
                        name="tsu",
                        value="3.3",
                        unit="us",
                        source="evidence",
                        evidence_id="chunk-1",
                    ),
                ],
            ),
        ]
    )
    llm = FakeLLM(
        [
            plan(TaskType.CALCULATION, needs_calculation=True),
            evaluation(),
            calc_plan,
            draft(
                conclusion="VIH 与 tSU 之和为 4.5。",
                parameters=[parameter("4.5", kind="derived", calculation_id="calc-3")],
            ),
        ]
    )
    ctx = context_for(kb, llm)

    result = await run_graph(
        {"question": "VIH 加 tSU 是多少？", "document_id": "doc-1", "component_code": None},
        ctx,
    )
    run = output_as_result(result)

    assert run.answer is not None
    assert run.answer.answer_type is AnswerType.FINAL
    assert [item.calculation_id for item in run.answer.calculations] == ["calc-3"]
    assert run.answer.calculations[0].result == "4.5"
    skip_warnings = " ".join(run.warnings)
    assert "calc-1" in skip_warnings and "calc-2" in skip_warnings
    assert "机械核验" in skip_warnings


async def test_calculation_input_evidence_joins_final_citations() -> None:
    from decimal import Decimal, localcontext

    with localcontext() as context:
        context.prec = 50
        ratio = format_decimal(Decimal("1.2") / Decimal("3.3"))

    kb = FakeKB(
        search_hits={"r1": [hit("chunk-1", "VIH min 1.2 V"), hit("chunk-2", "VCC typ 3.3 V")]},
        evidence_details={"chunk-1": "VIH min 1.2 V", "chunk-2": "VCC typ 3.3 V"},
    )
    calc_plan = CalculationPlan(
        calculations=[
            FormulaCalculation(
                operation="formula",
                expression="vih_min / vcc",
                inputs=[
                    CalculationInput(
                        name="vih_min",
                        value="1.2",
                        unit="V",
                        source="evidence",
                        evidence_id="chunk-1",
                    ),
                    CalculationInput(
                        name="vcc",
                        value="3.3",
                        unit="V",
                        source="evidence",
                        evidence_id="chunk-2",
                    ),
                ],
            )
        ]
    )
    llm = FakeLLM(
        [
            plan(TaskType.CALCULATION, needs_calculation=True),
            evaluation(),
            calc_plan,
            draft(
                conclusion=f"VIH 与 VCC 之比为 {ratio}。",
                citations=["chunk-1"],
                parameters=[parameter(ratio, kind="derived", calculation_id="calc-1")],
            ),
        ]
    )
    ctx = context_for(kb, llm)

    result = await run_graph(
        {"question": "VIH 是 VCC 的多少？", "document_id": "doc-1", "component_code": None},
        ctx,
    )
    run = output_as_result(result)

    assert run.answer is not None
    assert run.answer.answer_type is AnswerType.FINAL
    # chunk-2 backs a calculation input, so the guard must cite it too.
    assert [item.chunk_id for item in run.answer.evidence] == ["chunk-1", "chunk-2"]


async def test_register_decode_uses_bitfield_tools() -> None:
    kb = FakeKB(
        search_hits={"r1": [hit("chunk-1", "CONFIG register 0x00000185")]},
        evidence_details={"chunk-1": "CONFIG register default 0x00000185, bits[2:0] mode"},
    )
    calc_plan = CalculationPlan(
        calculations=[
            ExtractBitsCalculation(
                operation="extract_bits",
                input=CalculationInput(
                    name="reg",
                    value="0x00000185",
                    source="evidence",
                    evidence_id="chunk-1",
                ),
                bit_offset=0,
                bit_width=3,
            ),
            FormatBinaryCalculation(
                operation="format_binary",
                input=CalculationInput(
                    name="reg",
                    value="0x185",
                    source="evidence",
                    evidence_id="chunk-1",
                ),
                width=9,
            ),
        ]
    )
    llm = FakeLLM(
        [
            plan(TaskType.REGISTER_DECODE, needs_calculation=True),
            evaluation(),
            calc_plan,
            draft(
                conclusion=(
                    "CONFIG 默认值 0x00000185，bits[2:0]=5（0b101），9 位二进制 0b110000101。"
                ),
                citations=["chunk-1"],
                parameters=[
                    parameter("5", kind="derived", calculation_id="calc-1", name="MODE"),
                    parameter(
                        "0b110000101", kind="derived", calculation_id="calc-2", name="CONFIG_BIN"
                    ),
                ],
            ),
        ]
    )
    ctx = context_for(kb, llm)

    result = await run_graph(
        {"question": "CONFIG 寄存器默认值的位域？", "document_id": "doc-1", "component_code": None},
        ctx,
    )
    run = output_as_result(result)

    assert run.answer is not None
    assert run.answer.answer_type is AnswerType.FINAL
    by_id = {item.calculation_id: item for item in run.answer.calculations}
    assert by_id["calc-1"].result == "5"
    assert by_id["calc-1"].detail["binary"] == "0b101"
    assert by_id["calc-2"].result == "0b110000101"
    assert [item.name for item in run.answer.parameter_values] == ["MODE", "CONFIG_BIN"]


async def test_exhaustive_task_returns_partial_without_retrieval() -> None:
    kb = FakeKB()
    llm = FakeLLM([plan(TaskType.EXHAUSTIVE, requirements=[])])
    ctx = context_for(kb, llm)

    result = await run_graph(
        {"question": "总结整本手册", "document_id": "doc-1", "component_code": None}, ctx
    )
    run = output_as_result(result)

    assert run.answer is not None
    assert run.answer.answer_type is AnswerType.PARTIAL
    assert run.answer.coverage.complete is False
    assert "全文任务" in run.answer.conclusion
    assert kb.calls.get("search_evidence", 0) == 0
    assert len(llm.prompts) == 1


async def test_guard_drops_invalid_citation_and_unrecorded_derived_value() -> None:
    kb = FakeKB(
        search_hits={"r1": [hit("chunk-1", "VIH min 1.2 V")]},
        evidence_details={"chunk-1": "VIH min 1.2 V"},
    )
    llm = FakeLLM(
        [
            plan(),
            evaluation(),
            draft(
                citations=["chunk-1", "chunk-ghost"],
                parameters=[
                    parameter("1.2"),
                    parameter("9.9", kind="derived", calculation_id="calc-9", name="FAKE"),
                ],
            ),
        ]
    )
    ctx = context_for(kb, llm)

    result = await run_graph(
        {"question": "VIH？", "document_id": "doc-1", "component_code": None}, ctx
    )
    run = output_as_result(result)

    assert run.answer is not None
    assert run.answer.answer_type is AnswerType.FINAL
    assert [item.chunk_id for item in run.answer.evidence] == ["chunk-1"]
    assert [item.name for item in run.answer.parameter_values] == ["VIH"]
    assert any("chunk-ghost" in item for item in run.answer.warnings)
    assert any("calc-9" in item for item in run.answer.warnings)
    assert run.answer.confidence is AgentConfidence.LOW


async def test_guard_checks_parameters_against_referenced_evidence_only() -> None:
    kb = FakeKB(
        search_hits={"r1": [hit("chunk-1", "VIH min 1.2 V"), hit("chunk-2", "VIL max 0.8 V")]},
        evidence_details={"chunk-1": "VIH min 1.2 V", "chunk-2": "VIL max 0.8 V"},
    )
    llm = FakeLLM(
        [
            plan(),
            evaluation(),
            draft(
                citations=["chunk-1"],
                parameters=[
                    parameter("1.2", evidence_ids=["chunk-1"]),
                    parameter("0.8", name="VIL", evidence_ids=["chunk-2"]),
                    # 0.8 exists in chunk-2, but this parameter only cites
                    # chunk-1 — the global corpus must not rescue it.
                    parameter("0.8", name="BOGUS", evidence_ids=["chunk-1"]),
                    # No valid evidence id at all.
                    parameter("2.5", name="GHOST", evidence_ids=["chunk-ghost"]),
                ],
            ),
        ]
    )
    ctx = context_for(kb, llm)

    result = await run_graph(
        {"question": "VIH 和 VIL？", "document_id": "doc-1", "component_code": None}, ctx
    )
    run = output_as_result(result)

    assert run.answer is not None
    assert run.answer.answer_type is AnswerType.FINAL
    assert [item.name for item in run.answer.parameter_values] == ["VIH", "VIL"]
    # The kept VIL parameter pulls chunk-2 into the final citations.
    assert [item.chunk_id for item in run.answer.evidence] == ["chunk-1", "chunk-2"]
    warnings_text = " ".join(run.answer.warnings)
    assert "BOGUS" in warnings_text
    assert "GHOST" in warnings_text
    assert run.answer.confidence is AgentConfidence.LOW


async def test_guard_downgrades_to_refusal_without_valid_citation() -> None:
    kb = FakeKB(
        search_hits={"r1": [hit("chunk-1", "VIH min 1.2 V")]},
        evidence_details={"chunk-1": "VIH min 1.2 V"},
    )
    llm = FakeLLM(
        [
            plan(),
            evaluation(),
            draft(
                citations=["chunk-ghost"],
                parameters=[parameter("1.2", evidence_ids=["chunk-ghost"])],
            ),
        ]
    )
    ctx = context_for(kb, llm)

    result = await run_graph(
        {"question": "VIH？", "document_id": "doc-1", "component_code": None}, ctx
    )
    run = output_as_result(result)

    assert run.answer is not None
    assert run.answer.answer_type is AnswerType.REFUSAL
    assert run.answer.evidence == []
    assert run.answer.parameter_values == []
    assert any("白名单" in item for item in run.answer.warnings)


async def test_artifact_version_conflict_refuses() -> None:
    kb = FakeKB(
        search_hits={"r1": [hit("chunk-1", "VIH min 1.2 V")]},
        evidence_details={"chunk-1": "VIH min 1.2 V"},
        evidence_versions={"chunk-1": "av2"},
    )
    llm = FakeLLM([plan(), evaluation(), draft()])
    ctx = context_for(kb, llm)

    result = await run_graph(
        {"question": "VIH？", "document_id": "doc-1", "component_code": None}, ctx
    )
    run = output_as_result(result)

    assert run.answer is not None
    assert run.answer.answer_type is AnswerType.REFUSAL
    assert any("VERSION_CONFLICT" in item for item in run.answer.warnings)
    assert run.answer.evidence == []


async def test_tool_budget_exceeded_refuses() -> None:
    settings = make_settings(agent_max_tool_calls=2)
    kb = FakeKB(
        search_hits={
            "r1": [hit("chunk-1", "VIH"), hit("chunk-2", "VIH 1.2 V")],
        },
        evidence_details={"chunk-1": "VIH min 1.2 V", "chunk-2": "VIH 1.2 V"},
    )
    llm = FakeLLM([plan(), evaluation()])
    ctx = context_for(kb, llm, settings)

    result = await run_graph(
        {"question": "VIH？", "document_id": "doc-1", "component_code": None}, ctx
    )
    run = output_as_result(result)

    assert run.answer is not None
    assert run.answer.answer_type is AnswerType.REFUSAL
    assert any("TOOL_BUDGET_EXCEEDED" in item for item in run.answer.warnings)
    # The budget check fires before the call, so no evidence expansion happens.
    assert kb.calls.get("get_evidence", 0) == 0


async def test_outline_fallback_reads_sections_for_missing_slot() -> None:
    kb = FakeKB(
        # First search returns only a weak hit: enough to reach the LLM
        # evaluation, which then asks for a section-read fallback.
        search_hits={"r1": [hit("chunk-1", "electrical characteristics overview")]},
        evidence_details={"chunk-1": "Electrical Characteristics overview table"},
        outline_sections=[
            OutlineSection(
                section_id="sec-pin",
                parent_section_id=None,
                title="Pin Functions",
                level=2,
                page_from=5,
                page_to=6,
                element_counts=ElementCounts(text=1, table=1, image=0, code_block=0, equation=0),
            )
        ],
        section_blocks={
            "sec-pin": [
                SectionBlock(
                    block_id="blk-1",
                    chunk_id="chunk-pin-1",
                    section_id="sec-pin",
                    sequence=0,
                    element_type=SectionElementType.TABLE,
                    content="Pin 1 EN: input enable, VIH min 1.2 V",
                    page=5,
                )
            ]
        },
    )
    llm = FakeLLM(
        [
            # The plan pins the wanted section by id; the fallback must read it
            # even though keyword matching alone would also find it.
            plan(TaskType.PIN, requirements=[requirement(section_ids=["sec-pin"])]),
            evaluation(False, EvidenceRecommendation.READ_SECTIONS, "pin EN input high"),
            evaluation(True, EvidenceRecommendation.DONE),
            draft(
                conclusion="EN 引脚 VIH 最小值为 1.2 V。",
                citations=["chunk-pin-1"],
                parameters=[parameter("1.2", evidence_ids=["chunk-pin-1"])],
            ),
        ]
    )
    ctx = context_for(kb, llm)

    result = await run_graph(
        {"question": "EN 引脚的输入高电平阈值？", "document_id": "doc-1", "component_code": None},
        ctx,
    )
    run = output_as_result(result)

    assert run.answer is not None
    assert run.answer.answer_type is AnswerType.FINAL
    assert kb.calls["get_document_outline"] == 1
    assert kb.calls["read_document_sections"] == 1
    assert run.answer.coverage.processed_sections == ["sec-pin"]
    assert [item.chunk_id for item in run.answer.evidence] == ["chunk-pin-1"]
    assert run.answer.coverage.complete is True


async def test_delegated_token_never_enters_checkpointed_state() -> None:
    kb = FakeKB(
        candidates=[candidate("mcu-datasheet.pdf", ingestible=True)],
        search_hits={"r1": [hit("chunk-1", "VIH min 1.2 V")]},
        evidence_details={"chunk-1": "VIH min 1.2 V"},
    )
    llm = FakeLLM([plan(), evaluation(), draft()])
    ctx = context_for(kb, llm, auth=auth_headers())

    graph = build_agent_graph(checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": "secret-check"}}
    await graph.ainvoke(
        {"question": "VIH？", "document_id": None, "component_code": "123456789012"},
        config=config,
        context=ctx,
    )
    snapshot = await graph.aget_state(config)

    strings = walk_strings(snapshot.values)
    assert TOKEN not in strings
    assert "coclaw-token" not in " ".join(strings)
