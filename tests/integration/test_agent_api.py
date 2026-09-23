"""HTTP integration tests for the /v1/agent/runs API.

The app runs without its lifespan; a real :class:`AgentRunManager` (real
graph, SQLite checkpointer and run repository) is injected onto
``app.state`` with only the two external ports faked, so every request goes
through routing, validation, error mapping and serialization.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Sequence
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from datasheet_agent.adapters.zte_sso import LocalSSOCredentials
from datasheet_agent.agent.manager import AgentRunManager
from datasheet_agent.agent.mcp_client import MCPAuthHeaders
from datasheet_agent.agent.models import (
    AgentConfidence,
    AgentParameterValue,
    AnswerDraft,
    DatasheetFileType,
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
from datasheet_agent.agent.models import (
    DatasheetCandidate as Candidate,
)
from datasheet_agent.agent.repository import AgentRunRepository
from datasheet_agent.config import Settings
from datasheet_agent.main import create_app

NOW = datetime(2026, 9, 23, 12, 0, 0, tzinfo=UTC)
TOKEN = "tok-API-DO-NOT-LEAK-bEEF"
AUTH_HEADERS = {"coclaw-empno": "10293467", "coclaw-token": TOKEN}


class FakeLocalSSO:
    async def get_credentials(self) -> LocalSSOCredentials:
        return LocalSSOCredentials(
            employee_number="10293467",
            token=TOKEN,
            app_code="agent-ui",
        )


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


class FakeKB:
    """Minimal ready-document KnowledgeBasePort for the happy path."""

    def __init__(self) -> None:
        self.auth_seen: list[dict[str, str] | None] = []

    def _record(self, auth: MCPAuthHeaders | None) -> None:
        self.auth_seen.append(auth.http_headers() if auth else None)

    async def resolve_datasheet(
        self,
        component_code: str,
        *,
        auth: MCPAuthHeaders | None = None,
        request_id: str | None = None,
    ) -> ResolveDatasheetResult:
        self._record(auth)
        return ResolveDatasheetResult(
            trace_id="trace-resolve",
            component_code=component_code,
            total_count=1,
            candidates=[
                Candidate(
                    material_code="M0001",
                    item_uuid="uuid-a",
                    brand_style="ACME",
                    item_name="MCU datasheet",
                    file_name="a.pdf",
                    file_type=DatasheetFileType.PDF,
                    file_size=1024,
                    ingestible=True,
                )
            ],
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

        self._record(auth)
        return IngestDatasheetResult(
            trace_id="trace-ingest",
            document_id="doc-1",
            mineru_task_id="task-1",
            status="parsing",
            reused=False,
        )

    async def get_ingestion_status(
        self,
        document_id: str,
        *,
        auth: MCPAuthHeaders | None = None,
        request_id: str | None = None,
    ) -> IngestionStatusResult:
        self._record(auth)
        return IngestionStatusResult(
            trace_id="trace-status",
            document_id=document_id,
            status="ready",
            mineru_task_id="task-1",
            remote_status=None,
            attempts=1,
            chunk_count=42,
            error=None,
            artifacts=IngestionArtifacts(
                markdown=True,
                result_package=True,
                middle_json=True,
                content_list=True,
                images=True,
                chunks=True,
            ),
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

        self._record(auth)
        return SearchEvidenceResult(
            trace_id="trace-search",
            document_id=document_id,
            revision="Rev. A",
            artifact_version="av1",
            results=[
                QueryEvidenceResult(
                    query_id=query.query_id,
                    evidence=[
                        EvidenceHit(
                            chunk_id="chunk-1",
                            excerpt="VIH 2.0 V min at VCC=3.3 V",
                            page=12,
                            section_id="sec-1",
                            section_title="Electrical Characteristics",
                            element_type="table_row",
                            rerank_score=0.98,
                        )
                    ],
                    truncated=False,
                )
                for query in queries
            ],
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

        self._record(auth)
        return EvidenceDetailResult(
            trace_id="trace-evidence",
            document_id="doc-1",
            revision="Rev. A",
            artifact_version="av1",
            evidence=EvidenceDetail(
                chunk_id=chunk_id,
                content="VIH | 2.0 | - | - | V | min at VCC=3.3 V",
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

        self._record(auth)
        return DocumentOutlineResult(
            trace_id="trace-outline",
            document_id=document_id,
            revision="Rev. A",
            artifact_version="av1",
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

        self._record(auth)
        return SectionReadResult(
            trace_id="trace-read",
            document_id=document_id,
            revision="Rev. A",
            artifact_version="av1",
            blocks=[
                SectionBlock(
                    block_id="sec-1-b1",
                    chunk_id="sec-1-c1",
                    section_id=str(section_id),
                    sequence=0,
                    element_type="table",
                    content="VIH | 2.0 | V | min",
                    page=12,
                )
                for section_id in section_ids
            ],
            truncated=False,
        )

    async def get_document_artifact(self, *args: Any, **kwargs: Any) -> Any:
        raise NotImplementedError

    async def validate_tools(
        self, *, auth: MCPAuthHeaders | None = None, request_id: str | None = None
    ) -> list[str]:
        return []


class FakeLLM:
    """Scripted AgentLLMPort: one plan, one evaluation, one draft."""

    def __init__(self) -> None:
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
        self._queue: list[Any] = [plan, evaluation, draft]

    async def complete_structured(self, prompt: str, output_model: type) -> Any:
        assert self._queue, f"no scripted response for {output_model.__name__}"
        return self._queue.pop(0)


def make_manager(database: Path) -> tuple[AgentRunManager, FakeKB]:
    kb = FakeKB()
    manager = AgentRunManager(
        make_settings(database),
        kb=kb,
        llm=FakeLLM(),
        repository=AgentRunRepository(database),
    )
    return manager, kb


@asynccontextmanager
async def agent_app(database: Path):  # type: ignore[no-untyped-def]
    manager, kb = make_manager(database)
    await manager.start()
    settings = make_settings(database)
    app = create_app(settings)
    app.state.agent_manager = manager
    try:
        yield app, manager, kb
    finally:
        await manager.close()


async def wait_for_run(
    client: httpx.AsyncClient,
    run_id: str,
    statuses: set[str],
    *,
    timeout: float = 15.0,
) -> dict[str, Any]:
    for _ in range(int(timeout / 0.02)):
        run = (await client.get(f"/v1/agent/runs/{run_id}")).json()
        if run["status"] in statuses:
            return run
        await asyncio.sleep(0.02)
    raise AssertionError(f"run {run_id} stuck in {run['status']}, expected {statuses}")


def no_manager_app() -> Any:
    settings = Settings(_env_file=None, environment="test", mineru_url=None)
    app = create_app(settings)
    return app


# Tests ----------------------------------------------------------------------------


async def test_returns_503_when_agent_manager_not_configured() -> None:
    transport = httpx.ASGITransport(app=no_manager_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            "/v1/agent/runs", json={"question": "VIH？", "document_id": "doc-1"}
        )
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "configuration_error"


async def test_document_run_lifecycle_from_submit_to_completed(tmp_path: Path) -> None:
    async with agent_app(tmp_path / "agent.sqlite3") as (_app, _manager, _kb):
        transport = httpx.ASGITransport(app=_app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            created = await client.post(
                "/v1/agent/runs", json={"question": "VIH 最小值是多少？", "document_id": "doc-1"}
            )
            assert created.status_code == 202
            body = created.json()
            assert body["status"] in {"queued", "running"}
            assert body["answer"] is None
            run_id = body["run_id"]

            finished = await wait_for_run(client, run_id, {"completed", "partial"})
            assert finished["status"] == "completed"
            assert finished["answer"]["answer_type"] == "final"
            assert finished["answer"]["conclusion"].startswith("在默认条件下")
            assert finished["document"] == {
                "document_id": "doc-1",
                "revision": "Rev. A",
                "artifact_version": "av1",
                "resolved_from": "document_id",
            }
            assert finished["error"] is None


async def test_create_run_is_idempotent_and_conflicts_on_different_payload(
    tmp_path: Path,
) -> None:
    async with agent_app(tmp_path / "agent.sqlite3") as (_app, _manager, _kb):
        transport = httpx.ASGITransport(app=_app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            payload = {
                "question": "VIH？",
                "document_id": "doc-1",
                "client_request_id": "client-api-1",
            }
            first = await client.post("/v1/agent/runs", json=payload)
            assert first.status_code == 202
            again = await client.post("/v1/agent/runs", json=payload)
            assert again.status_code == 202
            assert again.json()["run_id"] == first.json()["run_id"]

            payload["question"] = "另一个问题"
            conflict = await client.post("/v1/agent/runs", json=payload)
            assert conflict.status_code == 409
            assert conflict.json()["error"]["code"] == "conflict"


async def test_request_body_requires_exactly_one_document_reference(
    tmp_path: Path,
) -> None:
    async with agent_app(tmp_path / "agent.sqlite3") as (_app, _manager, _kb):
        transport = httpx.ASGITransport(app=_app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            both = await client.post(
                "/v1/agent/runs",
                json={
                    "question": "VIH？",
                    "document_id": "doc-1",
                    "component_code": "123456789012",
                },
            )
            assert both.status_code == 422
            neither = await client.post("/v1/agent/runs", json={"question": "VIH？"})
            assert neither.status_code == 422
            bad_code = await client.post(
                "/v1/agent/runs",
                json={"question": "VIH？", "component_code": "12345"},
            )
            assert bad_code.status_code == 422


async def test_coclaw_headers_must_arrive_paired(tmp_path: Path) -> None:
    async with agent_app(tmp_path / "agent.sqlite3") as (_app, _manager, _kb):
        transport = httpx.ASGITransport(app=_app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            empno_only = await client.post(
                "/v1/agent/runs",
                json={"question": "VIH？", "document_id": "doc-1"},
                headers={"coclaw-empno": "10293467"},
            )
            assert empno_only.status_code == 401
            token_only = await client.post(
                "/v1/agent/runs",
                json={"question": "VIH？", "document_id": "doc-1"},
                headers={"coclaw-token": TOKEN},
            )
            assert token_only.status_code == 401


async def test_component_run_requires_credentials_and_token_stays_out_of_responses(
    tmp_path: Path,
) -> None:
    database = tmp_path / "agent.sqlite3"
    async with agent_app(database) as (app, _manager, _kb):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            missing = await client.post(
                "/v1/agent/runs",
                json={"question": "引脚功能？", "component_code": "123456789012"},
            )
            assert missing.status_code == 401
            assert missing.json()["error"]["code"] == "unauthorized"

            accepted = await client.post(
                "/v1/agent/runs",
                json={"question": "引脚功能？", "component_code": "123456789012"},
                headers=AUTH_HEADERS,
            )
            assert accepted.status_code == 202
            run_id = accepted.json()["run_id"]
            finished = await wait_for_run(client, run_id, {"completed", "waiting_user"})

            # The token appears neither in run payloads, event payloads nor
            # the persisted database bytes.
            assert TOKEN not in json.dumps(finished, ensure_ascii=False)
            events_text = json.dumps(
                (await client.get(f"/v1/agent/runs/{run_id}/events", params={"limit": 500})).json(),
                ensure_ascii=False,
            )
            assert TOKEN not in events_text
    assert TOKEN.encode() not in database.read_bytes()


async def test_development_component_run_uses_local_sso_without_browser_headers(
    tmp_path: Path,
) -> None:
    async with agent_app(tmp_path / "agent.sqlite3") as (app, _manager, kb):
        app.state.settings = make_settings(tmp_path / "agent.sqlite3", environment="development")
        app.state.local_sso_client = FakeLocalSSO()
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.post(
                "/v1/agent/runs",
                json={
                    "question": "这个器件是什么？",
                    "component_code": "123456789012",
                },
            )

            assert response.status_code == 202
            finished = await wait_for_run(
                client, response.json()["run_id"], {"completed", "partial", "failed"}
            )
            assert TOKEN not in json.dumps(finished, ensure_ascii=False)
            assert kb.auth_seen
            assert kb.auth_seen[0]["coclaw-token"] == TOKEN


async def test_events_page_with_ascending_cursor(tmp_path: Path) -> None:
    async with agent_app(tmp_path / "agent.sqlite3") as (_app, _manager, _kb):
        transport = httpx.ASGITransport(app=_app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            created = await client.post(
                "/v1/agent/runs", json={"question": "VIH？", "document_id": "doc-1"}
            )
            run_id = created.json()["run_id"]
            await wait_for_run(client, run_id, {"completed", "partial"})

            first = (
                await client.get(f"/v1/agent/runs/{run_id}/events", params={"limit": 3})
            ).json()
            assert [event["id"] for event in first["events"]] == [1, 2, 3]
            assert first["next_cursor"] == 3
            assert first["events"][0]["type"] == "run_submitted"

            second = (
                await client.get(
                    f"/v1/agent/runs/{run_id}/events",
                    params={"limit": 3, "cursor": first["next_cursor"]},
                )
            ).json()
            assert [event["id"] for event in second["events"]] == [4, 5, 6]
            assert second["next_cursor"] == 6

            tail = (
                await client.get(
                    f"/v1/agent/runs/{run_id}/events",
                    params={"limit": 500, "cursor": second["next_cursor"]},
                )
            ).json()
            assert tail["events"], "expected the remaining events"
            assert all(event["id"] > second["next_cursor"] for event in tail["events"])
            if tail["next_cursor"] is None:
                # Page drained: last event is run_completed for a successful run.
                assert tail["events"][-1]["type"] == "run_completed"


async def test_message_and_cancel_reject_wrong_states_and_unknown_runs(
    tmp_path: Path,
) -> None:
    async with agent_app(tmp_path / "agent.sqlite3") as (_app, _manager, _kb):
        transport = httpx.ASGITransport(app=_app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            created = await client.post(
                "/v1/agent/runs", json={"question": "VIH？", "document_id": "doc-1"}
            )
            run_id = created.json()["run_id"]
            await wait_for_run(client, run_id, {"completed", "partial"})

            message = await client.post(
                f"/v1/agent/runs/{run_id}/messages", json={"message": "继续"}
            )
            assert message.status_code == 409
            cancel = await client.post(f"/v1/agent/runs/{run_id}/cancel")
            assert cancel.status_code == 409

            for path in (
                "/v1/agent/runs/run-missing",
                "/v1/agent/runs/run-missing/messages",
                "/v1/agent/runs/run-missing/cancel",
                "/v1/agent/runs/run-missing/events",
            ):
                if path.endswith("/messages"):
                    response = await client.post(path, json={"message": "hi"})
                elif path.endswith("/cancel"):
                    response = await client.post(path)
                else:
                    response = await client.get(path)
                assert response.status_code == 404, path
                assert response.json()["error"]["code"] == "not_found"


async def test_cancel_running_run_returns_202_and_finalizes(tmp_path: Path) -> None:
    async with agent_app(tmp_path / "agent.sqlite3") as (_app, _manager, _kb):
        transport = httpx.ASGITransport(app=_app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            created = await client.post(
                "/v1/agent/runs", json={"question": "VIH？", "document_id": "doc-1"}
            )
            run_id = created.json()["run_id"]
            response = await client.post(f"/v1/agent/runs/{run_id}/cancel")
            # The run may already be finished (fast fake) or cancelling.
            assert response.status_code in {202, 409}
            if response.status_code == 202:
                cancelled = await wait_for_run(client, run_id, {"cancelled"})
                assert cancelled["status"] == "cancelled"
                assert cancelled["cancel_requested"] is True


async def test_lifespan_initializes_manager_only_with_full_configuration(
    tmp_path: Path,
) -> None:
    from datasheet_agent.main import create_app as build

    base = {
        "_env_file": None,
        "environment": "test",
        "database_path": tmp_path / "metadata.sqlite3",
        "mineru_url": None,
        "elasticsearch_url": None,
        "embedding_url": None,
        "agent_database_path": tmp_path / "agent.sqlite3",
    }

    unconfigured = build(Settings(**base))
    async with unconfigured.router.lifespan_context(unconfigured):
        assert getattr(unconfigured.state, "agent_manager", None) is None

    agent_settings = Settings(
        **base,
        agent_mcp_url="http://127.0.0.1:9/mcp",
        llm_url="http://127.0.0.1:9/v1",
        llm_model="test-model",
    )
    disabled = build(agent_settings, enable_agent=False)
    async with disabled.router.lifespan_context(disabled):
        assert disabled.state.agent_manager is None

    configured = build(agent_settings)
    async with configured.router.lifespan_context(configured):
        assert configured.state.agent_manager is not None
        assert isinstance(configured.state.agent_manager, AgentRunManager)
    # Exiting the lifespan closes the manager; its connection is gone.
    assert configured.state.agent_manager._conn is None
