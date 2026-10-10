import asyncio
import hashlib
import io
import json
import zipfile
from datetime import datetime, timezone

import pytest
from pypdf import PdfWriter

from datasheet_agent.adapters.mineru import MinerUError, MinerUResult, MinerUTask
from datasheet_agent.config import Settings
from datasheet_agent.domain import Document, DocumentStatus
from datasheet_agent.ingestion.repository import DocumentRepository
from datasheet_agent.ingestion.service import IngestionService
from datasheet_agent.ingestion.storage import DocumentStorage


def pdf_bytes() -> bytes:
    output = io.BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    writer.write(output)
    return output.getvalue()


def result_zip() -> bytes:
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        archive.writestr("manual/markdown.md", "# Parsed")
        archive.writestr(
            "manual/middle_json.json",
            json.dumps(
                {
                    "schema": "docvortex.middle",
                    "schema_version": "2.0",
                    "pages": [],
                    "is_full_document": True,
                }
            ),
        )
        archive.writestr(
            "manual/structured_content.json", json.dumps({"pages": [], "is_full_document": True})
        )
    return output.getvalue()


class FakeMinerU:
    def __init__(self) -> None:
        self.submit_calls = 0
        self.closed = False

    async def submit(self, _pdf_path) -> MinerUTask:
        self.submit_calls += 1
        return MinerUTask(task_id="task-1", status="queued")

    async def get_task(self, task_id: str) -> MinerUTask:
        return MinerUTask(task_id=task_id, status="completed")

    async def download_result(self, _task_id: str) -> MinerUResult:
        return MinerUResult(result_zip(), "application/zip")

    async def close(self) -> None:
        self.closed = True


class FakePipeline:
    def __init__(self) -> None:
        self.scheduled: list[str] = []

    def schedule(self, document_id: str) -> None:
        self.scheduled.append(document_id)


class RecoverableMinerU(FakeMinerU):
    def __init__(self, failure: str) -> None:
        super().__init__()
        self.failure = failure
        self.recovered = False
        self.resume = asyncio.Event()

    async def get_task(self, task_id: str) -> MinerUTask:
        if not self.recovered:
            if self.failure in {"failed", "partial", "canceled"}:
                return MinerUTask(task_id=task_id, status=self.failure, error="parse failed")
            if self.failure == "timeout":
                raise MinerUError("poll timed out")
        else:
            await self.resume.wait()
        return await super().get_task(task_id)

    async def download_result(self, task_id: str) -> MinerUResult:
        if not self.recovered and self.failure == "download":
            raise MinerUError("download timed out")
        return await super().download_result(task_id)


@pytest.mark.parametrize("failure", ["failed", "partial", "canceled", "timeout", "download"])
async def test_failed_duplicate_retries_and_concurrent_uploads_reuse_task(tmp_path, failure):
    settings = Settings(
        _env_file=None,
        storage_root=tmp_path / "objects",
        database_path=tmp_path / "metadata.sqlite3",
        ingestion_max_attempts=1,
        ingestion_retry_delay_seconds=0,
    )
    repository = DocumentRepository(settings.database_path)
    mineru = RecoverableMinerU(failure)
    service = IngestionService(
        settings,
        repository,
        DocumentStorage(settings.storage_root, max_upload_bytes=1_000_000, max_pages=5),
        mineru,
    )
    await service.start()
    try:
        content = pdf_bytes()
        document, _ = await service.ingest_pdf("manual.pdf", "application/pdf", io.BytesIO(content))
        await service.wait_for(document.document_id)
        failed = await service.get_document(document.document_id)
        assert failed is not None and failed.status is DocumentStatus.FAILED
        assert failed.error

        mineru.recovered = True
        duplicates = await asyncio.gather(
            *(
                service.ingest_pdf("manual.pdf", "application/pdf", io.BytesIO(content))
                for _ in range(3)
            )
        )
        for duplicate, reused in duplicates:
            assert duplicate.document_id == document.document_id
            assert duplicate.status in {DocumentStatus.UPLOADED, DocumentStatus.PARSING}
            assert duplicate.error is None
            assert reused is True

        mineru.resume.set()
        await service.wait_for(document.document_id)
        parsed = await service.get_document(document.document_id)
        assert parsed is not None and parsed.status is DocumentStatus.PARSED
        assert parsed.error is None
        assert mineru.submit_calls == (2 if failure in {"failed", "partial", "canceled"} else 1)
    finally:
        await service.close()


async def test_service_parses_and_deduplicates_upload(tmp_path) -> None:
    settings = Settings(
        _env_file=None,
        storage_root=tmp_path / "objects",
        database_path=tmp_path / "metadata.sqlite3",
        ingestion_poll_interval_seconds=0.001,
        ingestion_retry_delay_seconds=0,
    )
    repository = DocumentRepository(settings.database_path)
    storage = DocumentStorage(
        settings.storage_root,
        max_upload_bytes=settings.upload_max_bytes,
        max_pages=settings.upload_max_pages,
    )
    mineru = FakeMinerU()
    pipeline = FakePipeline()
    service = IngestionService(settings, repository, storage, mineru, downstream=pipeline)
    await service.start()

    document, reused = await service.ingest_pdf(
        "manual.pdf", "application/pdf", io.BytesIO(pdf_bytes())
    )
    await service.wait_for(document.document_id)
    parsed = await service.get_document(document.document_id)
    duplicate, duplicate_reused = await service.ingest_pdf(
        "renamed.pdf", "application/pdf", io.BytesIO(pdf_bytes())
    )
    await service.close()

    assert reused is False
    assert parsed is not None and parsed.status is DocumentStatus.PARSED
    assert parsed.markdown_path and parsed.markdown_path.exists()
    assert duplicate.document_id == document.document_id
    assert duplicate_reused is True
    assert mineru.submit_calls == 1
    assert mineru.closed is True
    assert pipeline.scheduled == [document.document_id]


async def test_service_resumes_persisted_remote_task_after_restart(tmp_path) -> None:
    settings = Settings(
        _env_file=None,
        storage_root=tmp_path / "objects",
        database_path=tmp_path / "metadata.sqlite3",
        ingestion_poll_interval_seconds=0.001,
        ingestion_retry_delay_seconds=0,
    )
    repository = DocumentRepository(settings.database_path)
    storage = DocumentStorage(
        settings.storage_root,
        max_upload_bytes=settings.upload_max_bytes,
        max_pages=settings.upload_max_pages,
    )
    repository.initialize()
    staged = storage.stage_pdf(io.BytesIO(pdf_bytes()))
    source_path = storage.commit_source(staged)
    now = datetime.now(timezone.utc)
    document = Document(
        document_id="doc-recover",
        sha256=staged.sha256,
        source_name="manual.pdf",
        source_path=source_path,
        source_type="application/pdf",
        page_count=1,
        status=DocumentStatus.PARSING,
        created_at=now,
        updated_at=now,
    )
    repository.create_document(document)
    repository.save_job(
        document.document_id,
        task_id="existing-task",
        remote_status="running",
        attempts=1,
    )
    mineru = FakeMinerU()
    service = IngestionService(settings, repository, storage, mineru)

    await service.start()
    await service.wait_for(document.document_id)
    recovered = await service.get_document(document.document_id)
    await service.close()

    assert recovered is not None and recovered.status is DocumentStatus.PARSED
    assert mineru.submit_calls == 0


async def test_native_upload_upgrades_matching_legacy_document(tmp_path) -> None:
    settings = Settings(
        _env_file=None,
        storage_root=tmp_path / "objects",
        database_path=tmp_path / "metadata.sqlite3",
        ingestion_poll_interval_seconds=0.001,
        ingestion_retry_delay_seconds=0,
    )
    repository = DocumentRepository(settings.database_path)
    repository.initialize()
    content = pdf_bytes()
    sha256 = hashlib.sha256(content).hexdigest()
    now = datetime.now(timezone.utc)
    repository.create_document(
        Document(
            document_id="legacy:manual",
            sha256=sha256,
            source_name="manual.pdf",
            source_path=tmp_path / "legacy.pdf",
            source_type="application/pdf",
            page_count=1,
            status=DocumentStatus.LEGACY,
            markdown_path=tmp_path / "legacy.md",
            is_legacy=True,
            created_at=now,
            updated_at=now,
        )
    )
    mineru = FakeMinerU()
    service = IngestionService(
        settings,
        repository,
        DocumentStorage(
            settings.storage_root,
            max_upload_bytes=settings.upload_max_bytes,
            max_pages=settings.upload_max_pages,
        ),
        mineru,
    )
    await service.start()

    upgraded, reused = await service.ingest_pdf(
        "uploaded.pdf", "application/pdf", io.BytesIO(content)
    )
    await service.wait_for(upgraded.document_id)
    parsed = await service.get_document(upgraded.document_id)
    await service.close()

    assert reused is False
    assert upgraded.document_id == "legacy:manual"
    assert parsed is not None and parsed.status is DocumentStatus.PARSED
    assert parsed.is_legacy is False
    assert mineru.submit_calls == 1
