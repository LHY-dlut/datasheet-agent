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
from datasheet_agent.ingestion.service import IngestionService, ReprocessConflictError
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


async def test_unknown_submission_is_saved_and_never_automatically_resubmitted(tmp_path, database):
    class LostCreateResponse(FakeMinerU):
        async def submit(self, path):
            self.submit_calls += 1
            raise MinerUError("create response lost", submission_outcome_unknown=True)

    settings = Settings(
        _env_file=None,
        storage_root=tmp_path / "objects",
        ingestion_max_attempts=3,
        ingestion_retry_delay_seconds=0,
    )
    repository = DocumentRepository(database)
    mineru = LostCreateResponse()
    service = IngestionService(
        settings,
        repository,
        DocumentStorage(settings.storage_root, max_upload_bytes=1_000_000, max_pages=5),
        mineru,
    )
    await service.start()
    try:
        document, _ = await service.ingest_pdf(
            "manual.pdf", "application/pdf", io.BytesIO(pdf_bytes())
        )
        await service.wait_for(document.document_id)
        failed = await service.get_document(document.document_id)
        assert failed.status is DocumentStatus.FAILED
        job = repository.get_job(document.document_id)
        assert (
            job.remote_status == "submission_unknown" and job.attempts == 1 and job.task_id is None
        )
        with pytest.raises(RuntimeError, match="reconcile remote job"):
            await service.retry(document.document_id)
        assert mineru.submit_calls == 1
    finally:
        await service.close()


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
async def test_failed_duplicate_does_not_retry_until_explicit_retry(
    tmp_path, failure, database
):
    settings = Settings(
        _env_file=None,
        storage_root=tmp_path / "objects",
        ingestion_max_attempts=1,
        ingestion_retry_delay_seconds=0,
    )
    repository = DocumentRepository(database)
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
            # 重复上传不自动重试：保持 failed 与原错误，等待显式 retry
            assert duplicate.status is DocumentStatus.FAILED
            assert duplicate.error
            assert reused is True
        assert mineru.submit_calls == 1

        retried = await service.retry(document.document_id)
        assert retried.status is DocumentStatus.UPLOADED

        mineru.resume.set()
        await service.wait_for(document.document_id)
        parsed = await service.get_document(document.document_id)
        assert parsed is not None and parsed.status is DocumentStatus.PARSED
        assert parsed.error is None
        assert mineru.submit_calls == (2 if failure in {"failed", "partial", "canceled"} else 1)
    finally:
        await service.close()


async def test_service_parses_and_deduplicates_upload(tmp_path, database) -> None:
    settings = Settings(
        _env_file=None,
        storage_root=tmp_path / "objects",
        ingestion_poll_interval_seconds=0.001,
        ingestion_retry_delay_seconds=0,
    )
    repository = DocumentRepository(database)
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


async def test_service_resumes_persisted_remote_task_after_restart(tmp_path, database) -> None:
    settings = Settings(
        _env_file=None,
        storage_root=tmp_path / "objects",
        ingestion_poll_interval_seconds=0.001,
        ingestion_retry_delay_seconds=0,
    )
    repository = DocumentRepository(database)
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


def _seed_legacy_document(repository, tmp_path, content):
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


@pytest.mark.parametrize("component_code", [None, "002010300023"])
async def test_duplicate_upload_reuses_legacy_document_without_reparse(
    tmp_path, database, component_code
) -> None:
    settings = Settings(
        _env_file=None,
        storage_root=tmp_path / "objects",
        ingestion_poll_interval_seconds=0.001,
        ingestion_retry_delay_seconds=0,
    )
    repository = DocumentRepository(database)
    repository.initialize()
    content = pdf_bytes()
    _seed_legacy_document(repository, tmp_path, content)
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

    reused_document, reused = await service.ingest_pdf(
        "uploaded.pdf", "application/pdf", io.BytesIO(content), component_code=component_code
    )
    await service.close()

    assert reused is True
    assert reused_document.document_id == "legacy:manual"
    assert reused_document.is_legacy is True
    assert reused_document.markdown_path == tmp_path / "legacy.md"
    assert reused_document.status is DocumentStatus.LEGACY
    assert reused_document.component_code == component_code
    assert mineru.submit_calls == 0


@pytest.mark.parametrize("component_code", [None, "002010300023"])
async def test_force_reparse_upgrades_legacy_document(
    tmp_path, database, component_code
) -> None:
    settings = Settings(
        _env_file=None,
        storage_root=tmp_path / "objects",
        ingestion_poll_interval_seconds=0.001,
        ingestion_retry_delay_seconds=0,
    )
    repository = DocumentRepository(database)
    repository.initialize()
    content = pdf_bytes()
    _seed_legacy_document(repository, tmp_path, content)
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
        "uploaded.pdf",
        "application/pdf",
        io.BytesIO(content),
        component_code=component_code,
        force_reparse=True,
    )
    await service.wait_for(upgraded.document_id)
    parsed = await service.get_document(upgraded.document_id)
    await service.close()

    assert reused is False
    assert upgraded.document_id == "legacy:manual"
    assert parsed is not None and parsed.status is DocumentStatus.PARSED
    assert parsed.is_legacy is False
    assert parsed.component_code == component_code
    assert mineru.submit_calls == 1


async def test_force_reparse_conflicts_while_task_is_active(tmp_path, database) -> None:
    class SlowMinerU(FakeMinerU):
        def __init__(self) -> None:
            super().__init__()
            self.release = asyncio.Event()

        async def get_task(self, task_id: str) -> MinerUTask:
            await self.release.wait()
            return await super().get_task(task_id)

    settings = Settings(
        _env_file=None,
        storage_root=tmp_path / "objects",
        ingestion_poll_interval_seconds=0.001,
        ingestion_retry_delay_seconds=0,
    )
    repository = DocumentRepository(database)
    mineru = SlowMinerU()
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
        with pytest.raises(ReprocessConflictError):
            await service.ingest_pdf(
                "manual.pdf", "application/pdf", io.BytesIO(content), force_reparse=True
            )
        mineru.release.set()
        await service.wait_for(document.document_id)
        assert mineru.submit_calls == 1
    finally:
        await service.close()


async def test_same_name_different_content_creates_new_document(tmp_path, database) -> None:
    settings = Settings(
        _env_file=None,
        storage_root=tmp_path / "objects",
        ingestion_poll_interval_seconds=0.001,
        ingestion_retry_delay_seconds=0,
    )
    repository = DocumentRepository(database)
    mineru = FakeMinerU()
    service = IngestionService(
        settings,
        repository,
        DocumentStorage(settings.storage_root, max_upload_bytes=1_000_000, max_pages=5),
        mineru,
    )
    await service.start()
    try:
        first, first_reused = await service.ingest_pdf(
            "manual.pdf", "application/pdf", io.BytesIO(pdf_bytes())
        )
        await service.wait_for(first.document_id)
        second, second_reused = await service.ingest_pdf(
            "manual.pdf", "application/pdf", io.BytesIO(pdf_bytes() + b"% different")
        )
        await service.wait_for(second.document_id)
    finally:
        await service.close()

    assert first_reused is False and second_reused is False
    assert first.document_id != second.document_id
    assert mineru.submit_calls == 2


@pytest.mark.parametrize(
    "status",
    [
        DocumentStatus.UPLOADED,
        DocumentStatus.PARSING,
        DocumentStatus.READY,
        DocumentStatus.FAILED,
    ],
)
async def test_srm_binds_preuploaded_document_before_reuse(
    tmp_path, database, monkeypatch, status
):
    from datasheet_agent.errors import AppError

    settings = Settings(_env_file=None, storage_root=tmp_path)
    repository = DocumentRepository(database)
    repository.initialize()
    storage = DocumentStorage(tmp_path, max_upload_bytes=1_000_000, max_pages=5)
    mineru = FakeMinerU()
    service = IngestionService(settings, repository, storage, mineru)
    scheduled = []
    monkeypatch.setattr(service, "_schedule", scheduled.append)
    content = pdf_bytes()
    document, reused = await service.ingest_pdf("upload.pdf", None, io.BytesIO(content))
    assert not reused and document.component_code is None
    repository.update_document(document.document_id, status=status)
    scheduled.clear()

    bound, reused = await service.ingest_pdf(
        "srm.pdf", None, io.BytesIO(content), component_code="002010300023"
    )
    assert reused and bound.document_id == document.document_id
    assert bound.component_code == "002010300023"
    # 重复入库只绑定来源，不自动重试；failed 需显式 retry
    assert scheduled == []
    scheduled.clear()
    again, _ = await service.ingest_pdf(
        "srm.pdf", None, io.BytesIO(content), component_code="002010300023"
    )
    manual, _ = await service.ingest_pdf("upload.pdf", None, io.BytesIO(content))
    assert again.component_code == manual.component_code == "002010300023"
    assert not scheduled
    # A conflicting owner must not restart a failed document.
    repository.update_document(bound.document_id, status=DocumentStatus.FAILED)
    with pytest.raises(AppError):
        await service.ingest_pdf(
            "srm.pdf", None, io.BytesIO(content), component_code="002010300024"
        )
    assert repository.get_document(bound.document_id).status is DocumentStatus.FAILED
    assert not scheduled and mineru.submit_calls == 0
    assert not list((tmp_path / "tmp").iterdir())


@pytest.mark.parametrize("existing_code", [None, "002010300023", "002010300024"])
async def test_srm_checks_owner_after_insert_deduplication_race(
    tmp_path, database, monkeypatch, existing_code, srm_source
):
    from datasheet_agent.errors import AppError

    repository = DocumentRepository(database)
    repository.initialize()
    storage = DocumentStorage(tmp_path, max_upload_bytes=1_000_000, max_pages=5)
    service = IngestionService(Settings(_env_file=None), repository, storage, FakeMinerU())
    scheduled = []
    monkeypatch.setattr(service, "_schedule", scheduled.append)
    content = pdf_bytes()
    existing, _ = await service.ingest_pdf(
        "manual.pdf", None, io.BytesIO(content), component_code=existing_code
    )
    assert existing.component_code == existing_code
    scheduled.clear()
    # Another process inserts between the initial lookup and CREATE ... ON CONFLICT.
    monkeypatch.setattr(repository, "get_by_sha256", lambda _: None)
    if existing_code == "002010300024":
        with pytest.raises(AppError):
            await service.ingest_pdf(
                "srm.pdf",
                None,
                io.BytesIO(content),
                component_code="002010300023",
                srm_sources=[srm_source],
            )
        assert repository.get_document(existing.document_id).component_code == existing_code
    else:
        bound, reused = await service.ingest_pdf(
            "srm.pdf",
            None,
            io.BytesIO(content),
            component_code="002010300023",
            srm_sources=[srm_source],
        )
        assert reused and bound.document_id == existing.document_id
        assert bound.component_code == "002010300023"
        assert bound.srm_sources == [srm_source]
        assert repository.get_document(bound.document_id).srm_sources == [srm_source]
    assert not scheduled
