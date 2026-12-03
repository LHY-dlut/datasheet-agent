import asyncio
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from time import monotonic
from typing import BinaryIO, Protocol

from datasheet_agent.adapters.mineru import MinerUError, MinerUResult, MinerUTask
from datasheet_agent.config import Settings
from datasheet_agent.domain import Document, DocumentStatus, SRMSource
from datasheet_agent.domain.srm import merge_srm_sources
from datasheet_agent.errors import AppError
from datasheet_agent.ingestion.repository import DocumentRepository, IngestionJob
from datasheet_agent.ingestion.storage import DocumentStorage, UploadValidationError
from datasheet_agent.observability import trace_stage

logger = logging.getLogger(__name__)


class MinerUGateway(Protocol):
    async def submit(self, pdf_path: Path) -> MinerUTask: ...

    async def get_task(self, task_id: str) -> MinerUTask: ...

    async def download_result(self, task_id: str) -> MinerUResult: ...

    async def close(self) -> None: ...


class DownstreamPipeline(Protocol):
    def schedule(self, document_id: str) -> None: ...


class IngestionService:
    def __init__(
        self,
        settings: Settings,
        repository: DocumentRepository,
        storage: DocumentStorage,
        mineru: MinerUGateway,
        downstream: DownstreamPipeline | None = None,
    ) -> None:
        self.settings = settings
        self.repository = repository
        self.storage = storage
        self.mineru = mineru
        self.downstream = downstream
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._upload_lock = asyncio.Lock()
        self._worker_slots = asyncio.Semaphore(settings.ingestion_max_concurrency)

    async def start(self) -> None:
        await asyncio.to_thread(self.repository.initialize)
        await asyncio.to_thread(self.storage.initialize)
        recoverable = await asyncio.to_thread(self.repository.list_recoverable)
        for document in recoverable:
            self._schedule(document.document_id)

    async def close(self) -> None:
        tasks = list(self._tasks.values())
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        await self.mineru.close()

    async def ingest_document(
        self,
        source_name: str,
        content_type: str | None,
        stream: BinaryIO,
        *,
        component_code: str | None = None,
        srm_sources: list[SRMSource] | None = None,
    ) -> tuple[Document, bool]:
        if component_code is not None and re.fullmatch(r"[0-9]{12}", component_code) is None:
            raise UploadValidationError("component_code must contain exactly 12 digits")
        if srm_sources and any(source.item_no != component_code for source in srm_sources):
            raise UploadValidationError("SRM sources must match component_code")
        suffix = Path(source_name).suffix.lower()
        if suffix == ".pdf":
            source_type = "application/pdf"
            allowed_types = {"application/pdf", "application/octet-stream", None, ""}
        elif suffix == ".docx":
            source_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            allowed_types = {source_type, "application/octet-stream", None, ""}
        else:
            raise UploadValidationError("only .pdf and .docx uploads are supported")
        if content_type not in allowed_types:
            raise UploadValidationError(f"unsupported content type: {content_type}")

        staged = await asyncio.to_thread(self.storage.stage_document, stream, source_name)
        async with self._upload_lock:
            existing = await asyncio.to_thread(self.repository.get_by_sha256, staged.sha256)
            if existing is not None:
                if component_code is not None:
                    try:
                        existing = await asyncio.to_thread(
                            self.repository.bind_component_code,
                            existing.document_id,
                            component_code,
                            srm_sources=srm_sources,
                        )
                    except AppError:
                        await asyncio.to_thread(self.storage.discard_staged, staged)
                        raise
                if not existing.is_legacy:
                    await asyncio.to_thread(self.storage.discard_staged, staged)
                    if existing.status is DocumentStatus.FAILED:
                        return await self._retry_failed(existing.document_id), True
                    return existing, True
                source_path = await asyncio.to_thread(self.storage.commit_source, staged)
                existing = await asyncio.to_thread(
                    self.repository.update_document,
                    existing.document_id,
                    source_name=Path(source_name).name,
                    source_path=source_path,
                    source_type=source_type,
                    page_count=staged.page_count,
                    status=DocumentStatus.UPLOADED,
                    markdown_path=None,
                    artifact_path=None,
                    middle_json_path=None,
                    structured_content_path=None,
                    images_path=None,
                    chunks_path=None,
                    chunk_count=None,
                    is_legacy=False,
                    error=None,
                )
                self._schedule(existing.document_id)
                return existing, False

            source_path = await asyncio.to_thread(self.storage.commit_source, staged)
            now = datetime.now(timezone.utc)
            document = Document(
                document_id=f"doc-{staged.sha256[:32]}",
                sha256=staged.sha256,
                component_code=component_code,
                srm_sources=merge_srm_sources([], srm_sources or []),
                source_name=Path(source_name).name,
                source_path=source_path,
                source_type=source_type,
                page_count=staged.page_count,
                status=DocumentStatus.UPLOADED,
                created_at=now,
                updated_at=now,
            )
            document, created = await asyncio.to_thread(self.repository.create_document, document)
            if not created and component_code is not None:
                document = await asyncio.to_thread(
                    self.repository.bind_component_code,
                    document.document_id,
                    component_code,
                    srm_sources=srm_sources,
                )
        if created:
            self._schedule(document.document_id)
        return document, not created

    async def ingest_pdf(
        self,
        source_name: str,
        content_type: str | None,
        stream: BinaryIO,
        *,
        component_code: str | None = None,
        srm_sources: list[SRMSource] | None = None,
    ) -> tuple[Document, bool]:
        """Compatibility entry point for the PDF-only SRM intake path."""
        return await self.ingest_document(
            source_name,
            content_type,
            stream,
            component_code=component_code,
            srm_sources=srm_sources,
        )

    async def get_document(self, document_id: str) -> Document | None:
        return await asyncio.to_thread(self.repository.get_document, document_id)

    async def get_job(self, document_id: str) -> IngestionJob | None:
        return await asyncio.to_thread(self.repository.get_job, document_id)

    async def retry(self, document_id: str) -> Document:
        async with self._upload_lock:
            return await self._retry_failed(document_id)

    async def _retry_failed(self, document_id: str) -> Document:
        document = await self.get_document(document_id)
        if document is None:
            raise KeyError(document_id)
        if document.status is not DocumentStatus.FAILED:
            raise RuntimeError("only failed documents can be retried")
        job = await asyncio.to_thread(self.repository.get_job, document_id)
        task_id = (
            job.task_id
            if job and job.remote_status not in {"failed", "partial", "canceled", "not_found"}
            else None
        )
        attempts = job.attempts if job and task_id else 0
        await asyncio.to_thread(
            self.repository.save_job,
            document_id,
            task_id=task_id,
            remote_status="retrying",
            attempts=attempts,
            error=None,
        )
        updated = await asyncio.to_thread(
            self.repository.update_document,
            document_id,
            status=DocumentStatus.UPLOADED,
            error=None,
        )
        self._schedule(document_id)
        return updated

    async def wait_for(self, document_id: str) -> None:
        task = self._tasks.get(document_id)
        if task:
            await task

    def _schedule(self, document_id: str) -> None:
        existing = self._tasks.get(document_id)
        if existing and not existing.done():
            return
        task = asyncio.create_task(self._process(document_id), name=f"ingest-{document_id}")
        self._tasks[document_id] = task
        task.add_done_callback(lambda completed: self._forget_task(document_id, completed))

    def _forget_task(self, document_id: str, task: asyncio.Task[None]) -> None:
        if self._tasks.get(document_id) is task:
            self._tasks.pop(document_id, None)

    async def _process(self, document_id: str) -> None:
        async with self._worker_slots:
            await self._process_document(document_id)

    async def _process_document(self, document_id: str) -> None:
        started = monotonic()
        last_remote_status = None
        logger.info(
            "Parsing started",
            extra={
                "stage": "parse_total",
                "event": "started",
                "document_id": document_id,
                "tier": self.settings.mineru_tier,
            },
        )
        try:
            document = await self.get_document(document_id)
            if document is None:
                return
            await asyncio.to_thread(
                self.repository.update_document,
                document_id,
                status=DocumentStatus.PARSING,
                error=None,
            )
            job = await asyncio.to_thread(self.repository.get_job, document_id)
            task_id = job.task_id if job else None
            attempts = job.attempts if job else 0

            while True:
                if task_id is None:
                    if attempts >= self.settings.ingestion_max_attempts:
                        raise MinerUError("MinerU submission retry limit reached")
                    attempts += 1
                    await asyncio.to_thread(
                        self.repository.save_job,
                        document_id,
                        task_id=None,
                        remote_status="submitting",
                        attempts=attempts,
                    )
                    try:
                        with trace_stage(
                            "mineru.submit", document_id=document_id, tier=self.settings.mineru_tier
                        ):
                            submitted = await self.mineru.submit(document.source_path)
                    except MinerUError:
                        if attempts >= self.settings.ingestion_max_attempts:
                            raise
                        await asyncio.sleep(self.settings.ingestion_retry_delay_seconds)
                        continue
                    task_id = submitted.task_id
                    await asyncio.to_thread(
                        self.repository.save_job,
                        document_id,
                        task_id=task_id,
                        remote_status=submitted.status,
                        attempts=attempts,
                    )

                try:
                    remote = await self.mineru.get_task(task_id)
                except MinerUError as exc:
                    if exc.status_code == 404 and attempts < self.settings.ingestion_max_attempts:
                        await asyncio.to_thread(
                            self.repository.save_job,
                            document_id,
                            task_id=None,
                            remote_status="not_found",
                            attempts=attempts,
                            error=str(exc),
                        )
                        task_id = None
                        continue
                    raise

                await asyncio.to_thread(
                    self.repository.save_job,
                    document_id,
                    task_id=task_id,
                    remote_status=remote.status,
                    attempts=attempts,
                    error=remote.error,
                )
                if remote.status != last_remote_status:
                    logger.info(
                        "MinerU state changed",
                        extra={
                            "stage": "mineru.state",
                            "document_id": document_id,
                            "task_id": task_id,
                            "remote_status": remote.status,
                            "duration_ms": round((monotonic() - started) * 1000, 2),
                        },
                    )
                    last_remote_status = remote.status
                if remote.status in {"queued", "running"}:
                    await asyncio.sleep(self.settings.ingestion_poll_interval_seconds)
                    continue
                if remote.status == "failed":
                    if attempts < self.settings.ingestion_max_attempts:
                        task_id = None
                        await asyncio.sleep(self.settings.ingestion_retry_delay_seconds)
                        continue
                    raise MinerUError(remote.error or "MinerU task failed")
                if remote.status in {"partial", "canceled"}:
                    raise MinerUError(remote.error or f"MinerU task {remote.status}")
                if remote.status != "completed":
                    raise MinerUError(f"unsupported MinerU task status: {remote.status}")

                with trace_stage("mineru.download", document_id=document_id, task_id=task_id):
                    result = await self.mineru.download_result(task_id)
                with trace_stage("parse.materialize", document_id=document_id, task_id=task_id):
                    artifacts = await asyncio.to_thread(
                        self.storage.materialize_result,
                        document.sha256,
                        result.body,
                        result.content_type,
                    )
                await asyncio.to_thread(
                    self.repository.update_document,
                    document_id,
                    status=DocumentStatus.PARSED,
                    markdown_path=artifacts.markdown_path,
                    artifact_path=artifacts.artifact_path,
                    middle_json_path=artifacts.middle_json_path,
                    structured_content_path=artifacts.structured_content_path,
                    images_path=artifacts.images_path,
                    error=None,
                )
                if self.downstream is not None:
                    self.downstream.schedule(document_id)
                logger.info(
                    "Parsing completed",
                    extra={
                        "stage": "parse_total",
                        "event": "completed",
                        "document_id": document_id,
                        "task_id": task_id,
                        "tier": self.settings.mineru_tier,
                        "duration_ms": round((monotonic() - started) * 1000, 2),
                    },
                )
                return
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.exception(
                "document ingestion failed",
                extra={
                    "document_id": document_id,
                    "stage": "parse_total",
                    "event": "failed",
                    "error_type": type(exc).__name__,
                    "tier": self.settings.mineru_tier,
                    "duration_ms": round((monotonic() - started) * 1000, 2),
                },
            )
            await asyncio.to_thread(
                self.repository.update_document,
                document_id,
                status=DocumentStatus.FAILED,
                error=str(exc),
            )
