"""Behaviour tests for the persistent agent run manager.

Every scenario drives the real graph, checkpointer (AsyncSqliteSaver on a
temp SQLite file) and event repository; only the two ports (knowledge base,
structured LLM) are fakes. The delegated SRM token used across these tests
is asserted to never reach the database file, the events or the checkpoint.
"""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from datasheet_agent.agent.manager import (
    AgentRunManager,
    CredentialsRequiredError,
    RunNotFoundError,
    RunStateError,
    sanitize_event_payload,
)
from datasheet_agent.agent.mcp_client import MCPAuthHeaders
from datasheet_agent.agent.models import (
    AgentConfidence,
    AgentParameterValue,
    AgentRequest,
    AnswerDraft,
    AnswerType,
    DatasheetCandidate,
    DatasheetFileType,
    DocumentLifecycleStatus,
    ElementCounts,
    EvidenceEvaluation,
    EvidenceHit,
    EvidenceRecommendation,
    EvidenceRequirement,
    IngestionArtifacts,
    IngestionStatusResult,
    OutlineSection,
    ParameterValueKind,
    RequirementAssessment,
    ResolveDatasheetResult,
    SearchEvidenceResult,
    TaskPlan,
    TaskType,
    ValueQualifier,
)
from datasheet_agent.agent.repository import AgentRunRepository, RunStatus
from datasheet_agent.config import Settings

TOKEN = "tok-DO-NOT-LEAK-cafe"
NOW = datetime(2026, 9, 23, 12, 0, 0, tzinfo=UTC)


def make_settings(database: Path, **overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "_env_file": None,
        "environment": "test",
        "agent_database_path": database,
        "agent_ingestion_poll_interval_seconds": 0.02,
        "agent_ingestion_timeout_seconds": 10.0,
        "agent_run_timeout_seconds": 30.0,
    }
    values.update(overrides)
    return Settings(**values)


def auth_headers(token: str = TOKEN) -> MCPAuthHeaders:
    return MCPAuthHeaders(coclaw_empno="10293467", coclaw_token=token)


def candidate(file_name: str, *, ingestible: bool = True) -> DatasheetCandidate:
    return DatasheetCandidate(
        material_code="M0001",
        item_uuid=f"uuid-{file_name}",
        brand_style="ACME",
        item_name="MCU datasheet",
        file_name=file_name,
        file_type=DatasheetFileType.PDF if ingestible else DatasheetFileType.DOCX,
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
    """Scripted KnowledgeBasePort with optional per-call delay."""

    def __init__(
        self,
        *,
        document_id: str = "doc-1",
        revision: str | None = "Rev. A",
        artifact_version: str = "av1",
        candidates: Sequence[DatasheetCandidate] = (),
        status_sequence: Sequence[DocumentLifecycleStatus] = (),
        search_hits: dict[str, Sequence[EvidenceHit]] | None = None,
        evidence_details: dict[str, str] | None = None,
        delay_seconds: float = 0.0,
    ) -> None:
        self.document_id = document_id
        self.revision = revision
        self.artifact_version = artifact_version
        self.candidates = list(candidates)
        self._status_sequence = list(status_sequence)
        self.search_hits = dict(search_hits or {})
        self.evidence_details = dict(evidence_details or {})
        self.delay_seconds = delay_seconds
        self.calls: dict[str, int] = {}
        self.auth_seen: list[dict[str, str] | None] = []
        self.ingest_calls: list[dict[str, Any]] = []

    def _record(self, name: str, auth: MCPAuthHeaders | None) -> None:
        self.calls[name] = self.calls.get(name, 0) + 1
        self.auth_seen.append(auth.http_headers() if auth else None)

    async def _maybe_delay(self) -> None:
        if self.delay_seconds:
            await asyncio.sleep(self.delay_seconds)

    async def resolve_datasheet(
        self,
        component_code: str,
        *,
        auth: MCPAuthHeaders | None = None,
        request_id: str | None = None,
    ) -> ResolveDatasheetResult:
        self._record("resolve_datasheet", auth)
        await self._maybe_delay()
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
        await self._maybe_delay()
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
        from datasheet_agent.agent.models import EvidenceDetail, EvidenceDetailResult

        self._record("get_evidence", auth)
        return EvidenceDetailResult(
            trace_id="trace-evidence",
            document_id=self.document_id,
            revision=self.revision,
            artifact_version=self.artifact_version,
            evidence=EvidenceDetail(
                chunk_id=chunk_id,
                content=self.evidence_details.get(
                    chunk_id, f"fallback content {chunk_id}"
                ),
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
            sections=[
                OutlineSection(
                    section_id="sec-1",
                    parent_section_id=None,
                    title="Electrical Characteristics",
                    level=1,
                    page_from=10,
                    page_to=12,
                    element_counts=ElementCounts(
                        text=2, table=1, image=0, code_block=0, equation=0
                    ),
                )
            ],
            truncated=False,
        )

    async def read_document_sections(
        self,
        document_id: str,
        section_ids: Sequence[Any],
        *,
        element_types: Sequence[Any] | None = None,
        cursor: str | None = None,
        limit: int | None = None,
        auth: MCPAuthHeaders | None = None,
        request_id: str | None = None,
    ) -> Any:
        from datasheet_agent.agent.models import SectionBlock, SectionReadResult

        self._record("read_document_sections", auth)
        blocks = [
            SectionBlock(
                block_id=f"{section_id}-b1",
                chunk_id=f"{section_id}-c1",
                section_id=str(section_id),
                sequence=0,
                element_type="table",
                content="VIH | 2.0 | V | min",
                page=12,
            )
            for section_id in section_ids
        ]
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
    """Scripted AgentLLMPort popping queued responses in call order."""

    def __init__(self, responses: Sequence[Any] = ()) -> None:
        self._queue = list(responses)

    async def complete_structured(self, prompt: str, output_model: type) -> Any:
        if not self._queue:
            raise AssertionError(f"no scripted response for {output_model.__name__}")
        item = self._queue.pop(0)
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


def script_llm() -> FakeLLM:
    plan = TaskPlan(
        task_type=TaskType.LOCAL_FACT,
        reason="",
        evidence_requirements=[
            EvidenceRequirement(
                requirement_id="r1",
                description="VIH 参数及测试条件",
                query="VIH EN high-level input voltage min",
            )
        ],
    )
    evaluation = EvidenceEvaluation(
        assessments=[
            RequirementAssessment(requirement_id="r1", satisfied=True, refined_query=None)
        ],
        recommendation=EvidenceRecommendation.DONE,
        reason="",
    )
    draft = AnswerDraft(
        answerable=True,
        reason="",
        conclusion="在默认条件下 VIH 最小值为 2.0 V。",
        parameter_values=[
            AgentParameterValue(
                name="VIH",
                value="2.0",
                unit="V",
                qualifier=ValueQualifier.MIN,
                kind=ParameterValueKind.SOURCE,
                evidence_ids=["chunk-1"],
            )
        ],
        conditions={},
        citations=["chunk-1"],
        confidence=AgentConfidence.HIGH,
    )
    return FakeLLM([plan, evaluation, draft])


def ready_kb(**kwargs: Any) -> FakeKB:
    return FakeKB(
        search_hits={"r1": [hit("chunk-1", "VIH 2.0 V min at VCC=3.3 V")]},
        evidence_details={"chunk-1": "VIH | 2.0 | - | - | V | min at VCC=3.3 V"},
        **kwargs,
    )


def make_manager(database: Path, kb: FakeKB, llm: FakeLLM, **settings: Any) -> AgentRunManager:
    return AgentRunManager(
        make_settings(database, **settings),
        kb=kb,
        llm=llm,
        repository=AgentRunRepository(database),
    )


async def wait_for_status(
    manager: AgentRunManager,
    run_id: str,
    statuses: set[RunStatus],
    *,
    timeout: float = 10.0,
) -> Any:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        record = await manager.get_run(run_id)
        if record.status in statuses:
            await _drain_tasks(manager)
            return record
        await asyncio.sleep(0.01)
    record = await manager.get_run(run_id)
    raise AssertionError(
        f"run {run_id} stuck in {record.status.value}, expected "
        f"{[status.value for status in statuses]}"
    )


async def _drain_tasks(manager: AgentRunManager) -> None:
    """Let spawned follow-up tasks (e.g. polls) settle briefly."""

    for _ in range(20):
        if not manager._tasks:
            return
        await asyncio.sleep(0.01)


async def event_types(manager: AgentRunManager, run_id: str) -> list[str]:
    events, _ = await manager.list_events(run_id, limit=500)
    return [event.type for event in events]


async def event_payloads(manager: AgentRunManager, run_id: str) -> list[dict[str, Any]]:
    events, _ = await manager.list_events(run_id, limit=500)
    return [event.payload for event in events]


# Scenarios ----------------------------------------------------------------------


async def test_ready_document_run_completes(tmp_path: Path) -> None:
    database = tmp_path / "agent.sqlite3"
    kb = ready_kb()
    manager = make_manager(database, kb, script_llm())
    await manager.start()
    try:
        record, created = await manager.submit(
            AgentRequest(question="VIH 最小值是多少？", document_id="doc-1"),
            client_request_id="client-ready",
        )
        assert created is True
        assert record.status is RunStatus.QUEUED

        finished = await wait_for_status(
            manager, record.run_id, {RunStatus.COMPLETED, RunStatus.PARTIAL}
        )
        assert finished.status is RunStatus.COMPLETED
        assert finished.answer is not None
        assert finished.answer["answer_type"] == AnswerType.FINAL.value
        assert finished.answer["conclusion"].startswith("在默认条件下")
        assert finished.document == {
            "document_id": "doc-1",
            "revision": "Rev. A",
            "artifact_version": "av1",
            "resolved_from": "document_id",
        }
        assert finished.tool_calls >= 2
        assert finished.error is None
        assert finished.waiting_reason is None

        types = await event_types(manager, record.run_id)
        assert types[0] == "run_submitted"
        assert "run_started" in types
        assert "node_started" in types and "node_completed" in types
        assert "mcp_call" in types and "llm_call" in types
        assert types[-1] == "run_completed"

        mcp_events = [
            payload for payload in await event_payloads(manager, record.run_id)
        ]
        search_events = [
            payload
            for payload in mcp_events
            if payload.get("tool") == "search_evidence" and payload.get("ok")
        ]
        assert search_events and search_events[0]["result_count"] == 1
        assert search_events[0]["trace_id"] == "trace-search"
        assert TOKEN not in json.dumps(mcp_events, ensure_ascii=False)
    finally:
        await manager.close()
    assert manager._tasks == {}


async def test_multi_candidate_run_waits_for_user_and_resumes(tmp_path: Path) -> None:
    database = tmp_path / "agent.sqlite3"
    kb = ready_kb(
        candidates=[candidate("a.pdf"), candidate("b.pdf")],
    )
    manager = make_manager(database, kb, script_llm())
    await manager.start()
    try:

        record, _ = await manager.submit(
            AgentRequest(question="引脚功能？", component_code="123456789012"),
            auth=auth_headers(),
        )
        waiting = await wait_for_status(manager, record.run_id, {RunStatus.WAITING_USER})
        assert waiting.waiting_reason == "document_selection"
        assert waiting.interrupt is not None
        assert waiting.interrupt["type"] == "document_selection"
        assert len(waiting.interrupt["candidates"]) == 2
        assert kb.calls["resolve_datasheet"] == 1
        assert kb.auth_seen[0] is not None and "coclaw-token" in kb.auth_seen[0]

        with pytest.raises(CredentialsRequiredError):
            await manager.resume_with_message(record.run_id, selected_file_name="a.pdf")

        resumed = await manager.resume_with_message(
            record.run_id, selected_file_name="b.pdf", auth=auth_headers()
        )
        assert resumed.status is RunStatus.RUNNING
        finished = await wait_for_status(manager, record.run_id, {RunStatus.COMPLETED})
        assert finished.answer is not None
        assert kb.ingest_calls == [
            {"component_code": "123456789012", "file_name": "b.pdf"}
        ]
        # auth forwarded on both the SRM resolve (submit) and the ingest (resume)
        assert all(header is not None for header in kb.auth_seen[:2])
    finally:
        await manager.close()


async def test_ingestion_wait_auto_resumes_via_poll(tmp_path: Path) -> None:
    database = tmp_path / "agent.sqlite3"
    kb = ready_kb(
        status_sequence=[DocumentLifecycleStatus.PARSING, DocumentLifecycleStatus.READY]
    )
    manager = make_manager(database, kb, script_llm())
    await manager.start()
    try:

        record, _ = await manager.submit(
            AgentRequest(question="VIH？", document_id="doc-1")
        )
        waiting = await wait_for_status(
            manager, record.run_id, {RunStatus.WAITING_INGESTION}
        )
        assert waiting.waiting_reason == "ingestion_wait"
        assert waiting.interrupt is not None
        assert waiting.interrupt["type"] == "ingestion_wait"
        assert waiting.next_poll_at is not None
        assert waiting.ingestion_deadline_at is not None

        finished = await wait_for_status(manager, record.run_id, {RunStatus.COMPLETED})
        assert finished.answer is not None
        assert kb.calls["get_ingestion_status"] >= 2
        types = await event_types(manager, record.run_id)
        assert "ingestion_poll" in types
        assert types[-1] == "run_completed"
    finally:
        await manager.close()


async def test_restart_recovers_waiting_ingestion_run(tmp_path: Path) -> None:
    database = tmp_path / "agent.sqlite3"
    stuck_kb = FakeKB(
        status_sequence=[DocumentLifecycleStatus.PARSING],
        search_hits={},
        evidence_details={},
    )
    request = AgentRequest(question="VIH？", document_id="doc-1")
    first = make_manager(database, stuck_kb, FakeLLM())
    await first.start()
    record, _ = await first.submit(request)
    await wait_for_status(first, record.run_id, {RunStatus.WAITING_INGESTION})
    await first.close()

    second_kb = ready_kb()
    second = make_manager(database, second_kb, script_llm())
    await second.start()
    try:
        finished = await wait_for_status(second, record.run_id, {RunStatus.COMPLETED})
        assert finished.answer is not None
        types = await event_types(second, record.run_id)
        assert "run_recovered" in types
        assert types[-1] == "run_completed"
    finally:
        await second.close()


async def test_restart_recovers_crashed_run_from_checkpoint(tmp_path: Path) -> None:
    database = tmp_path / "agent.sqlite3"
    request = AgentRequest(question="VIH？", document_id="doc-1")
    slow_kb = FakeKB(delay_seconds=1.0, search_hits={}, evidence_details={})
    first = make_manager(database, slow_kb, FakeLLM())
    await first.start()
    record, _ = await first.submit(request)
    # Wait until the run is inside ensure_ready's delayed status call, then
    # shut the manager down: the task aborts back to `queued` with a
    # checkpoint pointing at the next node.
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and "get_ingestion_status" not in slow_kb.calls:
        await asyncio.sleep(0.01)
    await first.close()
    repository = AgentRunRepository(database)
    await repository.initialize()
    try:
        stored = await repository.get_run(record.run_id)
        assert stored is not None
        assert stored.status is RunStatus.QUEUED
    finally:
        await repository.close()

    second_kb = ready_kb()
    second = make_manager(database, second_kb, script_llm())
    await second.start()
    try:
        finished = await wait_for_status(second, record.run_id, {RunStatus.COMPLETED})
        assert finished.answer is not None
        assert second_kb.calls["get_ingestion_status"] == 1
    finally:
        await second.close()


async def test_restart_marks_component_run_credentials_required(tmp_path: Path) -> None:
    database = tmp_path / "agent.sqlite3"
    repository = AgentRunRepository(database)
    await repository.initialize()
    request = AgentRequest(question="引脚功能？", component_code="123456789012")
    record, _ = await repository.create_run(request)
    await repository.close()

    kb = ready_kb(candidates=[candidate("a.pdf")])
    manager = make_manager(database, kb, script_llm())
    await manager.start()
    try:
        waiting = await manager.get_run(record.run_id)
        assert waiting.status is RunStatus.WAITING_USER
        assert waiting.waiting_reason == "credentials_required"

        with pytest.raises(CredentialsRequiredError):
            await manager.resume_with_message(record.run_id, message="continue")

        resumed = await manager.resume_with_message(
            record.run_id, selected_file_name="a.pdf", auth=auth_headers()
        )
        assert resumed.status is RunStatus.RUNNING
        finished = await wait_for_status(manager, record.run_id, {RunStatus.COMPLETED})
        assert finished.answer is not None
    finally:
        await manager.close()


async def test_run_timeout_fails_the_run(tmp_path: Path) -> None:
    database = tmp_path / "agent.sqlite3"
    kb = FakeKB(delay_seconds=2.0, search_hits={}, evidence_details={})
    manager = make_manager(database, kb, FakeLLM(), agent_run_timeout_seconds=0.15)
    await manager.start()
    try:

        record, _ = await manager.submit(
            AgentRequest(question="VIH？", document_id="doc-1")
        )
        failed = await wait_for_status(manager, record.run_id, {RunStatus.FAILED})
        assert failed.error is not None
        assert failed.error["code"] == "RUN_TIMEOUT"
        types = await event_types(manager, record.run_id)
        assert types[-1] == "run_failed"
    finally:
        await manager.close()


async def test_cancel_running_run_is_cooperative(tmp_path: Path) -> None:
    database = tmp_path / "agent.sqlite3"
    kb = FakeKB(delay_seconds=5.0, search_hits={}, evidence_details={})
    manager = make_manager(database, kb, FakeLLM())
    await manager.start()
    try:

        record, _ = await manager.submit(
            AgentRequest(question="VIH？", document_id="doc-1")
        )
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and "get_ingestion_status" not in kb.calls:
            await asyncio.sleep(0.01)
        cancelling = await manager.cancel(record.run_id)
        assert cancelling.cancel_requested is True
        cancelled = await wait_for_status(manager, record.run_id, {RunStatus.CANCELLED})
        assert cancelled.status is RunStatus.CANCELLED
        types = await event_types(manager, record.run_id)
        assert types[-1] == "run_cancelled"

        with pytest.raises(RunStateError):
            await manager.cancel(record.run_id)
    finally:
        await manager.close()


async def test_cancel_waiting_ingestion_finalizes_immediately(tmp_path: Path) -> None:
    database = tmp_path / "agent.sqlite3"
    kb = FakeKB(status_sequence=[DocumentLifecycleStatus.PARSING])
    manager = make_manager(
        database, kb, FakeLLM(), agent_ingestion_poll_interval_seconds=5.0
    )
    await manager.start()
    try:
        record, _ = await manager.submit(
            AgentRequest(question="VIH？", document_id="doc-1")
        )
        await wait_for_status(manager, record.run_id, {RunStatus.WAITING_INGESTION})

        cancelled = await manager.cancel(record.run_id)

        assert cancelled.status is RunStatus.CANCELLED
        assert cancelled.cancel_requested is True
        assert cancelled.next_poll_at is None
        assert (await manager.get_run(record.run_id)).status is RunStatus.CANCELLED
        assert (await event_types(manager, record.run_id))[-1] == "run_cancelled"
    finally:
        await manager.close()


async def test_graph_flow_error_marks_run_failed(tmp_path: Path) -> None:
    database = tmp_path / "agent.sqlite3"
    manager = make_manager(database, FakeKB(candidates=[]), FakeLLM())
    await manager.start()
    try:
        record, _ = await manager.submit(
            AgentRequest(question="引脚功能？", component_code="123456789012"),
            auth=auth_headers(),
        )

        failed = await wait_for_status(manager, record.run_id, {RunStatus.FAILED})

        assert failed.answer is not None
        assert failed.error is not None
        assert failed.error["code"] == "NO_INGESTIBLE_CANDIDATE"
        assert (await event_types(manager, record.run_id))[-1] == "run_failed"
    finally:
        await manager.close()


async def test_concurrent_resume_only_starts_one_execution(tmp_path: Path) -> None:
    database = tmp_path / "agent.sqlite3"
    kb = ready_kb(candidates=[candidate("a.pdf"), candidate("b.pdf")])
    manager = make_manager(database, kb, script_llm())
    await manager.start()
    try:
        record, _ = await manager.submit(
            AgentRequest(question="引脚功能？", component_code="123456789012"),
            auth=auth_headers(),
        )
        await wait_for_status(manager, record.run_id, {RunStatus.WAITING_USER})

        results = await asyncio.gather(
            manager.resume_with_message(
                record.run_id, selected_file_name="a.pdf", auth=auth_headers()
            ),
            manager.resume_with_message(
                record.run_id, selected_file_name="a.pdf", auth=auth_headers()
            ),
            return_exceptions=True,
        )

        assert sum(not isinstance(item, Exception) for item in results) == 1
        assert sum(isinstance(item, RunStateError) for item in results) == 1
        await wait_for_status(manager, record.run_id, {RunStatus.COMPLETED})
        assert kb.ingest_calls == [
            {"component_code": "123456789012", "file_name": "a.pdf"}
        ]
    finally:
        await manager.close()


async def test_duplicate_message_on_finished_run_rejected(tmp_path: Path) -> None:
    database = tmp_path / "agent.sqlite3"
    kb = ready_kb()
    manager = make_manager(database, kb, script_llm())
    await manager.start()
    try:

        record, _ = await manager.submit(
            AgentRequest(question="VIH？", document_id="doc-1")
        )
        await wait_for_status(manager, record.run_id, {RunStatus.COMPLETED})
        with pytest.raises(RunStateError):
            await manager.resume_with_message(record.run_id, message="chunk-1")
    finally:
        await manager.close()


async def test_unknown_run_operations_raise_not_found(tmp_path: Path) -> None:
    manager = make_manager(tmp_path / "agent.sqlite3", ready_kb(), script_llm())
    await manager.start()
    try:
        with pytest.raises(RunNotFoundError):
            await manager.get_run("run-missing")
        with pytest.raises(RunNotFoundError):
            await manager.list_events("run-missing")
        with pytest.raises(RunNotFoundError):
            await manager.cancel("run-missing")
    finally:
        await manager.close()


async def test_delegated_token_never_reaches_storage(tmp_path: Path) -> None:
    database = tmp_path / "agent.sqlite3"
    kb = ready_kb(candidates=[candidate("only.pdf")])
    manager = make_manager(database, kb, script_llm())
    await manager.start()
    try:

        record, _ = await manager.submit(
            AgentRequest(question="引脚功能？", component_code="123456789012"),
            auth=auth_headers(),
        )
        await wait_for_status(
            manager, record.run_id, {RunStatus.COMPLETED, RunStatus.FAILED}
        )
        payloads = json.dumps(await event_payloads(manager, record.run_id), ensure_ascii=False)
        assert TOKEN not in payloads
        raw = database.read_bytes()
        assert TOKEN.encode() not in raw
        # WAL side files may still hold recently written frames.
        for side in ("-wal", "-shm"):
            wal = Path(str(database) + side)
            if wal.exists():
                assert TOKEN.encode() not in wal.read_bytes()
    finally:
        await manager.close()


def test_sanitize_event_payload_masks_keys_values_and_truncates() -> None:
    sanitized = sanitize_event_payload(
        {
            "authorization": "Bearer abc",
            "nested": {"api_key": "k", "safe": "v" * 300, "list": ["SECRET", 1, None]},
            "password": "p",
        },
        secrets=["SECRET"],
    )
    assert sanitized["authorization"] == "***"
    assert sanitized["password"] == "***"
    assert sanitized["nested"]["api_key"] == "***"
    assert len(sanitized["nested"]["safe"]) == 200
    assert sanitized["nested"]["list"] == ["***", 1, None]
