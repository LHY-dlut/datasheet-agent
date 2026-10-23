"""The same SRM intake behavior must survive both transport adapters."""

import asyncio
import io
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from fastmcp import Client
from pypdf import PdfWriter

from datasheet_agent.adapters.mineru import MinerUTask
from datasheet_agent.adapters.srm import SRMAttachment, SRMClient, SRMError
from datasheet_agent.api.documents import get_ingestion_service
from datasheet_agent.api.srm import get_srm_client
from datasheet_agent.config import Settings
from datasheet_agent.domain import Document, DocumentStatus
from datasheet_agent.ingestion.repository import DocumentRepository, IngestionJob
from datasheet_agent.ingestion.service import IngestionService
from datasheet_agent.ingestion.storage import DocumentStorage
from datasheet_agent.main import create_app
from datasheet_agent.mcp.server import create_mcp_server

COMPONENT_CODE = "002010300023"
AUTH_HEADERS = {"coclaw-empno": "000001", "coclaw-token": "delegated-token"}


def attachment(file_name: str = "manual.pdf", file_type: str = "PDF") -> SRMAttachment:
    return SRMAttachment(
        material_code=COMPONENT_CODE,
        item_uuid="uuid-1",
        brand_style="ABC",
        item_name="part",
        file_name=file_name,
        file_url=f"https://files.test/{file_name}",
        file_type=file_type,
    )


def pdf_bytes(pages: int = 1) -> bytes:
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=100, height=100)
    with io.BytesIO() as output:
        writer.write(output)
        return output.getvalue()


class FakeSRM:
    """Fake discovery; downloads go through the real size-limited SRM client."""

    def __init__(self, client: SRMClient) -> None:
        self.client = client
        self.documents = [attachment()]
        self.query_error = None
        self.downloads = []

    async def query_documents(self, material_codes, auth):
        assert material_codes == [COMPONENT_CODE]
        assert auth.employee_number == AUTH_HEADERS["coclaw-empno"]
        assert auth.token == AUTH_HEADERS["coclaw-token"]
        if self.query_error:
            raise self.query_error
        return self.documents

    async def download(self, selected, auth, *, max_bytes):
        self.downloads.append(selected.file_name)
        return await self.client.download(selected, auth, max_bytes=max_bytes)


class FakeIngestion:
    """Real PDF validation; represent a pending or reused ingestion result."""

    def __init__(self, storage: DocumentStorage) -> None:
        self.storage = storage
        self.reused = False
        self.calls = 0

    async def ingest_pdf(
        self, source_name, content_type, stream, *, component_code=None, srm_sources=None
    ):
        assert component_code == COMPONENT_CODE
        assert content_type == "application/pdf"
        self.calls += 1
        staged = self.storage.stage_pdf(stream)
        self.storage.discard_staged(staged)
        now = datetime.now(timezone.utc)
        return (
            Document(
                document_id="doc-srm",
                component_code=component_code,
                sha256=staged.sha256,
                source_name=source_name,
                source_path=self.storage.root / "source.pdf",
                source_type="application/pdf",
                status=DocumentStatus.READY if self.reused else DocumentStatus.PARSING,
                page_count=staged.page_count,
                created_at=now,
                updated_at=now,
            ),
            self.reused,
        )

    async def get_job(self, document_id):
        now = datetime.now(timezone.utc)
        return IngestionJob(document_id, "task-1", "running", 1, None, now, now)


class IntakeHarness:
    def __init__(self, tmp_path: Path) -> None:
        self.body = pdf_bytes()
        self.download_status = 200
        self.settings = Settings(
            _env_file=None,
            environment="test",
            mineru_url=None,
            upload_max_bytes=1_000_000,
        )
        self.client = SRMClient(
            httpx.URL("https://srm.test/query"),
            httpx.URL("https://srm.test/signature"),
            tenant_id="tenant",
            timeout_seconds=1,
            transport=httpx.MockTransport(self.download),
        )
        self.srm = FakeSRM(self.client)
        self.ingestion = FakeIngestion(
            DocumentStorage(tmp_path, max_upload_bytes=1_000_000, max_pages=5)
        )

    def download(self, request):
        assert request.headers["X-Auth-Value"] == AUTH_HEADERS["coclaw-token"]
        return httpx.Response(self.download_status, content=self.body)

    async def call(self, adapter: str, *, resolve: bool = False, file_name: str | None = None):
        if adapter == "rest":
            app = create_app(self.settings)
            app.dependency_overrides[get_srm_client] = lambda: self.srm
            app.dependency_overrides[get_ingestion_service] = lambda: self.ingestion
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app), base_url="http://test"
            ) as client:
                if resolve:
                    response = await client.get(
                        f"/v1/components/{COMPONENT_CODE}/documents", headers=AUTH_HEADERS
                    )
                else:
                    payload = {"component_code": COMPONENT_CODE}
                    if file_name is not None:
                        payload["file_name"] = file_name
                    response = await client.post(
                        "/v1/srm/documents:ingest", json=payload, headers=AUTH_HEADERS
                    )
            return response.status_code, response.json()

        state = SimpleNamespace(
            settings=self.settings,
            srm_client=self.srm,
            ingestion_service=self.ingestion,
            reading_service=None,
        )
        server = create_mcp_server(fixed_state=state)
        async with Client(server) as session:
            arguments = {"component_code": COMPONENT_CODE}
            if file_name is not None:
                arguments["file_name"] = file_name
            result = await session.call_tool_mcp(
                "resolve_datasheet" if resolve else "ingest_datasheet", arguments
            )
        if result.is_error:
            return "error", json.loads(result.content[0].text)
        assert result.structured_content is not None
        return "ok", result.structured_content


@pytest.fixture(params=["rest", "mcp"])
def adapter(request, monkeypatch):
    # The in-memory MCP transport uses the existing stdio credential fallback.
    monkeypatch.setenv("coclaw_empno", AUTH_HEADERS["coclaw-empno"])
    monkeypatch.setenv("coclaw_token", AUTH_HEADERS["coclaw-token"])
    return request.param


@asynccontextmanager
async def harness(tmp_path: Path) -> AsyncIterator[IntakeHarness]:
    value = IntakeHarness(tmp_path)
    try:
        yield value
    finally:
        await value.client.close()


def assert_error(adapter, result, status, rest_code, mcp_code):
    outcome, payload = result
    if adapter == "rest":
        assert outcome == status
        assert payload["error"]["code"] == rest_code
        return payload["error"]
    assert outcome == "error"
    assert payload["code"] == mcp_code
    assert payload["trace_id"]
    assert payload["retryable"] is (mcp_code == "DEPENDENCY_UNAVAILABLE")
    return payload


async def test_candidates_keep_non_pdf_without_download_urls(adapter, tmp_path):
    async with harness(tmp_path) as value:
        value.srm.documents = [attachment(), attachment("manual.docx", "DOCX")]
        outcome, payload = await value.call(adapter, resolve=True)
        assert outcome == (200 if adapter == "rest" else "ok")
        candidates = payload["documents" if adapter == "rest" else "candidates"]
        assert payload["total_count"] == 2
        assert [item["ingestible"] for item in candidates] == [True, False]
        assert "file_url" not in json.dumps(payload)
        assert "files.test" not in json.dumps(payload)
        assert not value.srm.downloads


@pytest.mark.parametrize("reused", [False, True])
async def test_submit_returns_current_status_and_reuse_without_waiting(adapter, tmp_path, reused):
    async with harness(tmp_path) as value:
        value.ingestion.reused = reused
        value.srm.documents = [attachment(), attachment("manual.docx", "DOCX")]
        outcome, payload = await value.call(adapter)
        assert outcome == (202 if adapter == "rest" else "ok")
        assert payload["document_id"] == "doc-srm"
        assert payload["component_code"] == COMPONENT_CODE
        assert payload["mineru_task_id"] == "task-1"
        assert payload["status"] == ("ready" if reused else "parsing")
        assert payload["reused"] is reused
        assert value.srm.downloads == ["manual.pdf"]


async def test_failed_intake_restarts_without_rest_retry(adapter, tmp_path, database):
    class PendingMinerU:
        def __init__(self):
            self.submit_calls = 0
            self.started = asyncio.Event()
            self.release = asyncio.Event()

        async def submit(self, pdf_path):
            self.submit_calls += 1
            self.started.set()
            await self.release.wait()
            return MinerUTask(task_id="new-task", status="queued")

        async def close(self):
            pass

    async with harness(tmp_path) as value:
        repository = DocumentRepository(database)
        repository.initialize()
        storage = value.ingestion.storage
        staged = storage.stage_pdf(io.BytesIO(value.body))
        source_path = storage.commit_source(staged)
        now = datetime.now(timezone.utc)
        repository.create_document(
            Document(
                document_id="doc-failed",
                sha256=staged.sha256,
                source_name="manual.pdf",
                source_path=source_path,
                source_type="application/pdf",
                status=DocumentStatus.FAILED,
                error="parse failed",
                created_at=now,
                updated_at=now,
            )
        )
        repository.save_job("doc-failed", task_id="old-task", remote_status="failed", attempts=3)
        mineru = PendingMinerU()
        value.ingestion = IngestionService(value.settings, repository, storage, mineru)
        try:
            outcome, payload = await value.call(adapter)
            assert outcome == (202 if adapter == "rest" else "ok")
            assert payload["document_id"] == "doc-failed"
            assert payload["component_code"] == COMPONENT_CODE
            assert payload["status"] == "uploaded"
            assert payload["reused"] is True
            assert payload["mineru_task_id"] is None
            await asyncio.wait_for(mineru.started.wait(), timeout=5)

            _, duplicate = await value.call(adapter)
            assert duplicate["document_id"] == "doc-failed"
            assert duplicate["status"] == "parsing"
            assert mineru.submit_calls == 1
        finally:
            await value.ingestion.close()


@pytest.mark.parametrize("file_name", [None, "missing.pdf", "MANUAL.pdf", "manual.docx"])
async def test_no_matching_pdf_does_not_download(adapter, tmp_path, file_name):
    async with harness(tmp_path) as value:
        value.srm.documents = [attachment("manual.docx", "DOCX")] if file_name else []
        if file_name and file_name != "manual.docx":
            value.srm.documents.append(attachment())
        error = assert_error(
            adapter, await value.call(adapter, file_name=file_name), 404, "not_found", "NOT_FOUND"
        )
        assert error["details"] == {"component_code": COMPONENT_CODE, "file_name": file_name}
        assert not value.srm.downloads
        assert value.ingestion.calls == 0


async def test_multiple_pdfs_require_exact_selection(adapter, tmp_path):
    async with harness(tmp_path) as value:
        value.srm.documents = [attachment(), attachment("other.pdf")]
        error = assert_error(
            adapter, await value.call(adapter), 409, "conflict", "AMBIGUOUS_DOCUMENT"
        )
        assert error["details"]["file_names"] == ["manual.pdf", "other.pdf"]
        assert not value.srm.downloads
        outcome, _ = await value.call(adapter, file_name="other.pdf")
        assert outcome == (202 if adapter == "rest" else "ok")
        assert value.srm.downloads == ["other.pdf"]


async def test_duplicate_srm_records_collapse_to_one_candidate(adapter, tmp_path):
    async with harness(tmp_path) as value:
        value.srm.documents = [attachment(), attachment()]
        outcome, payload = await value.call(adapter, resolve=True)
        assert outcome == (200 if adapter == "rest" else "ok")
        assert payload["total_count"] == 1
        outcome, _ = await value.call(adapter)
        assert outcome == (202 if adapter == "rest" else "ok")
        assert value.srm.downloads == ["manual.pdf"]


@pytest.mark.parametrize("operation", ["query", "download"])
@pytest.mark.parametrize("status", [401, 403, 500])
async def test_srm_failure_category_survives_both_adapters(adapter, tmp_path, operation, status):
    async with harness(tmp_path) as value:
        if operation == "query":
            value.srm.query_error = SRMError("query failed", status_code=status)
        else:
            value.download_status = status
        denied = status in {401, 403}
        assert_error(
            adapter,
            await value.call(adapter),
            status if denied else 502,
            "unauthorized" if denied else "dependency_unavailable",
            "ACCESS_DENIED" if denied else "DEPENDENCY_UNAVAILABLE",
        )
        assert value.ingestion.calls == 0


@pytest.mark.parametrize("limit_stage", ["download", "upload_bytes", "upload_pages"])
async def test_size_limits_are_not_dependency_errors(adapter, tmp_path, limit_stage):
    async with harness(tmp_path) as value:
        if limit_stage == "download":
            value.settings.upload_max_bytes = 10
        elif limit_stage == "upload_bytes":
            value.ingestion.storage.max_upload_bytes = 10
        else:
            value.body = pdf_bytes(2)
            value.ingestion.storage.max_pages = 1
        assert_error(
            adapter, await value.call(adapter), 413, "payload_too_large", "PAYLOAD_TOO_LARGE"
        )


@pytest.mark.parametrize("body", [b"not a PDF", b"%PDF-corrupt"])
async def test_invalid_pdf_is_not_a_dependency_error(adapter, tmp_path, body):
    async with harness(tmp_path) as value:
        value.body = body
        assert_error(adapter, await value.call(adapter), 422, "invalid_request", "INVALID_REQUEST")


@pytest.mark.parametrize("preuploaded", [False, True])
async def test_srm_persists_owner_and_returns_it_in_status(
    adapter, tmp_path, database, monkeypatch, preuploaded, srm_source
):
    async with harness(tmp_path) as value:
        other_supplier = srm_source.model_copy(
            update={"supplier_record_id": "second-supplier", "supplier_name": "另一供应商"}
        )
        # Duplicate attachment candidates must collapse without losing source records.
        value.srm.documents = [
            replace(attachment(), srm_sources=[srm_source]),
            replace(attachment(), srm_sources=[other_supplier]),
        ]
        repository = DocumentRepository(database)
        repository.initialize()
        value.ingestion = IngestionService(
            value.settings, repository, value.ingestion.storage, SimpleNamespace()
        )
        scheduled = []
        monkeypatch.setattr(value.ingestion, "_schedule", scheduled.append)
        if preuploaded:
            previous, _ = await value.ingestion.ingest_pdf(
                "uploaded.pdf", "application/pdf", io.BytesIO(value.body)
            )
            assert previous.component_code is None
            scheduled.clear()
        outcome, payload = await value.call(adapter)
        assert outcome == (202 if adapter == "rest" else "ok")
        assert payload["component_code"] == COMPONENT_CODE
        assert payload["reused"] is preuploaded
        document_id = payload["document_id"]
        assert repository.get_document(document_id).component_code == COMPONENT_CODE
        assert repository.get_document(document_id).srm_sources == [srm_source, other_supplier]
        _, repeated = await value.call(adapter)
        assert repeated["reused"] is True
        assert repository.get_document(document_id).srm_sources == [srm_source, other_supplier]
        if preuploaded:
            assert document_id == previous.document_id
            assert not scheduled

        if adapter == "rest":
            app = create_app(value.settings)
            app.dependency_overrides[get_ingestion_service] = lambda: value.ingestion
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app), base_url="http://test"
            ) as client:
                response = await client.get(f"/v1/documents/{document_id}")
                assert response.status_code == 200
                status = response.json()
                repository.update_document(document_id, status=DocumentStatus.FAILED)
                retry = await client.post(f"/v1/documents/{document_id}/retry")
                assert retry.status_code == 202
                assert retry.json()["component_code"] == COMPONENT_CODE
        else:
            state = SimpleNamespace(repository=repository, settings=value.settings)
            async with Client(create_mcp_server(fixed_state=state)) as session:
                result = await session.call_tool_mcp(
                    "get_ingestion_status", {"document_id": document_id}
                )
                assert not result.is_error
                status = result.structured_content
        assert status["component_code"] == COMPONENT_CODE


async def test_component_owner_conflict_survives_both_adapters(
    adapter, tmp_path, database, monkeypatch, srm_source
):
    async with harness(tmp_path) as value:
        value.srm.documents = [replace(attachment(), srm_sources=[srm_source])]
        repository = DocumentRepository(database)
        repository.initialize()
        value.ingestion = IngestionService(
            value.settings, repository, value.ingestion.storage, SimpleNamespace()
        )
        scheduled = []
        monkeypatch.setattr(value.ingestion, "_schedule", scheduled.append)
        existing, _ = await value.ingestion.ingest_pdf(
            "manual.pdf", "application/pdf", io.BytesIO(value.body), component_code="002010300024"
        )
        scheduled.clear()
        repository.update_document(existing.document_id, status=DocumentStatus.FAILED)
        error = assert_error(
            adapter,
            await value.call(adapter),
            409,
            "document_component_conflict",
            "DOCUMENT_COMPONENT_CONFLICT",
        )
        assert error["details"] == {
            "document_id": existing.document_id,
            "existing_component_code": "002010300024",
            "requested_component_code": COMPONENT_CODE,
        }
        stored = repository.get_document(existing.document_id)
        assert stored.component_code == "002010300024"
        assert stored.status is DocumentStatus.FAILED
        assert stored.srm_sources == []
        assert not scheduled and repository.get_job(existing.document_id) is None
