"""Application service orchestrating parameter extraction, caching, and comparison."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import uuid
from collections.abc import Sequence
from datetime import datetime, timezone
from typing import Protocol

from datasheet_agent.config import Settings
from datasheet_agent.domain import Document
from datasheet_agent.errors import AppError, ErrorCode
from datasheet_agent.extraction.comparator import ComparisonService
from datasheet_agent.extraction.extractor import LLMExtractionClient, LLMParameterExtractor
from datasheet_agent.extraction.locator import CandidateLocator, RetrievalGateway
from datasheet_agent.extraction.models import (
    ComparisonMode,
    DocumentExtractionResult,
    DocumentParametersPage,
    ExtractedParameterFact,
    ExtractionJobRecord,
    ExtractionStatus,
    JobStatus,
    ParameterComparisonResult,
    ParameterProfile,
    ParameterSpec,
    SectionDomain,
)
from datasheet_agent.extraction.normalizer import _mpn_matches, validate_and_merge_candidates
from datasheet_agent.extraction.profiles import ProfileRegistry
from datasheet_agent.ingestion.repository import DocumentRepository
from datasheet_agent.reading.service import (
    ReadingError,
    ReadingService,
    decode_cursor,
    encode_cursor,
    query_fingerprint,
)

logger = logging.getLogger(__name__)
_CURSOR_VERSION = 1


class ExtractionStore(Protocol):
    def save_job(self, job: ExtractionJobRecord) -> None: ...

    def get_job(self, job_id: str) -> ExtractionJobRecord | None: ...

    def replace_facts(
        self,
        *,
        document_id: str,
        artifact_version: str,
        schema_version: str,
        extractor_version: str,
        parameter_keys: Sequence[str],
        facts: Sequence[ExtractedParameterFact],
    ) -> None: ...

    def list_facts(
        self,
        document_id: str,
        *,
        artifact_version: str,
        schema_version: str,
        extractor_version: str,
        parameter_keys: Sequence[str] | None = None,
        section_domain: SectionDomain | None = None,
        include_not_found: bool = True,
    ) -> list[ExtractedParameterFact]: ...

    def list_covered_parameter_keys(
        self,
        document_id: str,
        *,
        artifact_version: str,
        schema_version: str,
        extractor_version: str,
    ) -> list[str]: ...


class ExtractionService:
    """Shared orchestration layer consumed by both RESTful API and MCP Server."""

    def __init__(
        self,
        *,
        settings: Settings,
        document_repository: DocumentRepository,
        reading_service: ReadingService,
        extraction_repository: ExtractionStore,
        retrieval_service: RetrievalGateway | None = None,
        llm_client: LLMExtractionClient | None = None,
        profile_registry: ProfileRegistry | None = None,
        comparison_service: ComparisonService | None = None,
    ) -> None:
        self.settings = settings
        self.document_repository = document_repository
        self.reading_service = reading_service
        self.extraction_repository = extraction_repository
        self.profile_registry = profile_registry or ProfileRegistry()
        self.comparison_service = comparison_service or ComparisonService()
        self.locator = CandidateLocator(
            reading=reading_service,
            retrieval=retrieval_service,
            batch_max_chars=settings.extraction_batch_max_chars,
        )
        self.llm_client = llm_client
        self.extractor = (
            LLMParameterExtractor(
                llm_client,
                max_batch_concurrency=settings.extraction_max_concurrency,
            )
            if llm_client is not None
            else None
        )
        self._tasks: dict[str, asyncio.Task[ExtractionJobRecord]] = {}
        self._doc_slots = asyncio.Semaphore(settings.extraction_max_concurrency)

    async def close(self) -> None:
        tasks = list(self._tasks.values())
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        if self.llm_client is not None:
            await self.llm_client.close()

    def list_profiles(self, *, device_type: str | None = None) -> list[ParameterProfile]:
        return self.profile_registry.list_profiles(device_type=device_type)

    async def start_extraction(
        self,
        *,
        document_ids: Sequence[str] | None = None,
        component_code: str | None = None,
        profile_id: str | None = None,
        parameter_keys: Sequence[str] | None = None,
        parameter_names: Sequence[str] | None = None,
        custom_parameters: Sequence[ParameterSpec] | None = None,
        target_mpn: str | None = None,
        force_refresh: bool = False,
        wait: bool = False,
        wait_timeout_seconds: float | None = None,
    ) -> ExtractionJobRecord:
        specs = self.profile_registry.resolve_parameters(
            profile_id=profile_id,
            parameter_keys=parameter_keys,
            parameter_names=parameter_names,
            custom_parameters=custom_parameters,
        )
        documents = await self._resolve_documents(
            document_ids=document_ids,
            component_code=component_code,
        )
        resolved_ids = [doc.document_id for doc in documents]
        fingerprint = self._request_fingerprint(
            document_ids=resolved_ids,
            specs=specs,
            target_mpn=target_mpn,
        )
        now = datetime.now(timezone.utc)
        job = ExtractionJobRecord(
            job_id=f"ext-{uuid.uuid4().hex[:16]}",
            request_fingerprint=fingerprint,
            document_ids=resolved_ids,
            profile_id=profile_id,
            parameter_keys=[spec.key for spec in specs],
            target_mpn=target_mpn,
            status=JobStatus.PENDING,
            schema_version=self.settings.extraction_schema_version,
            extractor_version=self.settings.extraction_extractor_version,
            created_at=now,
            updated_at=now,
        )
        await asyncio.to_thread(self.extraction_repository.save_job, job)

        task = asyncio.create_task(
            self._execute_job(
                job=job,
                documents=documents,
                specs=specs,
                target_mpn=target_mpn,
                force_refresh=force_refresh,
            ),
            name=f"extract-{job.job_id}",
        )
        self._tasks[job.job_id] = task
        task.add_done_callback(lambda done: self._forget_task(job.job_id, done))

        timeout = (
            wait_timeout_seconds
            if wait_timeout_seconds is not None
            else (self.settings.extraction_default_wait_seconds if wait else 0.0)
        )
        if timeout > 0:
            try:
                return await asyncio.wait_for(asyncio.shield(task), timeout=timeout)
            except TimeoutError:
                latest = await self.get_job(job.job_id)
                return latest or job
        return job

    async def get_job(self, job_id: str) -> ExtractionJobRecord | None:
        return await asyncio.to_thread(self.extraction_repository.get_job, job_id)

    async def get_document_parameters(
        self,
        document_id: str,
        *,
        parameter_keys: Sequence[str] | None = None,
        section_domain: SectionDomain | None = None,
        mpn: str | None = None,
        include_not_found: bool = False,
        cursor: str | None = None,
        limit: int = 50,
    ) -> DocumentParametersPage:
        outline = await asyncio.to_thread(self.reading_service.get_outline, document_id, limit=1)
        doc = outline.document
        artifact_version = outline.artifact_version
        schema_version = self.settings.extraction_schema_version
        extractor_version = self.settings.extraction_extractor_version

        query_fp = query_fingerprint(
            sorted(parameter_keys) if parameter_keys else None,
            section_domain.value if section_domain else None,
            mpn,
            include_not_found,
        )
        offset = 0
        if cursor is not None:
            offset = self._decode_offset_cursor(cursor, doc.document_id, artifact_version, query_fp)

        facts = await asyncio.to_thread(
            self.extraction_repository.list_facts,
            doc.document_id,
            artifact_version=artifact_version,
            schema_version=schema_version,
            extractor_version=extractor_version,
            parameter_keys=parameter_keys,
            section_domain=section_domain,
            include_not_found=include_not_found,
        )
        if mpn:
            facts = [fact for fact in facts if _mpn_matches(fact.applicable_mpn, mpn)]

        covered = await asyncio.to_thread(
            self.extraction_repository.list_covered_parameter_keys,
            doc.document_id,
            artifact_version=artifact_version,
            schema_version=schema_version,
            extractor_version=extractor_version,
        )
        window = facts[offset : offset + limit]
        truncated = offset + limit < len(facts)
        next_cursor = None
        if truncated:
            next_cursor = encode_cursor(
                {
                    "v": _CURSOR_VERSION,
                    "document_id": doc.document_id,
                    "artifact_version": artifact_version,
                    "query_fingerprint": query_fp,
                    "offset": offset + limit,
                }
            )
        return DocumentParametersPage(
            document_id=doc.document_id,
            revision=doc.revision,
            artifact_version=artifact_version,
            parameter_keys_covered=covered,
            facts=window,
            truncated=truncated,
            next_cursor=next_cursor,
        )

    async def compare_parameters(
        self,
        *,
        mode: ComparisonMode,
        document_ids: Sequence[str] | None = None,
        component_code: str | None = None,
        profile_id: str | None = None,
        parameter_keys: Sequence[str] | None = None,
        parameter_names: Sequence[str] | None = None,
        custom_parameters: Sequence[ParameterSpec] | None = None,
        target_mpn: str | None = None,
        auto_extract: bool = True,
        force_refresh: bool = False,
    ) -> ParameterComparisonResult:
        specs = self.profile_registry.resolve_parameters(
            profile_id=profile_id,
            parameter_keys=parameter_keys,
            parameter_names=parameter_names,
            custom_parameters=custom_parameters,
        )
        documents = await self._resolve_documents(
            document_ids=document_ids,
            component_code=component_code,
        )
        if len(documents) < 2:
            raise AppError(
                code=ErrorCode.INVALID_REQUEST,
                message="parameter comparison requires at least 2 documents",
                status_code=422,
                details={"document_count": len(documents)},
            )

        async def gather_for_doc(doc: Document) -> DocumentExtractionResult:
            return await self._extract_or_load_document(
                document=doc,
                specs=specs,
                target_mpn=target_mpn,
                auto_extract=auto_extract,
                force_refresh=force_refresh,
            )

        results = list(await asyncio.gather(*(gather_for_doc(doc) for doc in documents)))
        return self.comparison_service.compare(
            mode=mode,
            specs=specs,
            documents=documents,
            extraction_results=results,
            profile_id=profile_id,
        )

    async def _resolve_documents(
        self,
        *,
        document_ids: Sequence[str] | None,
        component_code: str | None,
    ) -> list[Document]:
        ordered_ids: list[str] = []
        if document_ids:
            ordered_ids.extend(document_ids)
        if component_code is not None:
            by_code = await asyncio.to_thread(
                self.document_repository.list_by_component_code, component_code
            )
            if not by_code and not ordered_ids:
                raise AppError(
                    code=ErrorCode.NOT_FOUND,
                    message="no ingested documents found for this component_code",
                    status_code=404,
                    details={"component_code": component_code},
                )
            ordered_ids.extend(doc.document_id for doc in by_code)

        unique_ids = list(dict.fromkeys(ordered_ids))
        if not unique_ids:
            raise AppError(
                code=ErrorCode.INVALID_REQUEST,
                message="at least one document_id or component_code is required",
                status_code=422,
            )

        documents: list[Document] = []
        missing: list[str] = []
        for doc_id in unique_ids:
            doc = await asyncio.to_thread(self.document_repository.get_document, doc_id)
            if doc is None:
                missing.append(doc_id)
            else:
                documents.append(doc)
        if missing:
            raise AppError(
                code=ErrorCode.NOT_FOUND,
                message="one or more documents were not found",
                status_code=404,
                details={"missing_document_ids": missing},
            )
        return documents

    async def _execute_job(
        self,
        *,
        job: ExtractionJobRecord,
        documents: Sequence[Document],
        specs: Sequence[ParameterSpec],
        target_mpn: str | None,
        force_refresh: bool,
    ) -> ExtractionJobRecord:
        running_job = job.model_copy(
            update={"status": JobStatus.RUNNING, "updated_at": datetime.now(timezone.utc)}
        )
        await asyncio.to_thread(self.extraction_repository.save_job, running_job)

        try:
            doc_results = list(
                await asyncio.gather(
                    *(
                        self._extract_or_load_document(
                            document=doc,
                            specs=specs,
                            target_mpn=target_mpn,
                            auto_extract=True,
                            force_refresh=force_refresh,
                        )
                        for doc in documents
                    )
                )
            )
            completed_count = sum(res.status is JobStatus.COMPLETED for res in doc_results)
            if completed_count == len(doc_results):
                final_status = JobStatus.COMPLETED
            elif completed_count > 0:
                final_status = JobStatus.PARTIAL
            else:
                final_status = JobStatus.FAILED
            warnings = [w for res in doc_results for w in res.warnings]
            error_msg = (
                "; ".join(f"{res.document_id}: {res.error}" for res in doc_results if res.error)
                or None
            )
            finished = running_job.model_copy(
                update={
                    "status": final_status,
                    "results": doc_results,
                    "warnings": warnings,
                    "error": error_msg,
                    "updated_at": datetime.now(timezone.utc),
                }
            )
            await asyncio.to_thread(self.extraction_repository.save_job, finished)
            return finished
        except asyncio.CancelledError:
            # 正常关停必须结束已落库任务，避免客户端永远轮询running；不增加自动重放。
            cancelled = running_job.model_copy(
                update={
                    "status": JobStatus.FAILED,
                    "error": "service stopped before extraction completed",
                    "updated_at": datetime.now(timezone.utc),
                }
            )
            await asyncio.to_thread(self.extraction_repository.save_job, cancelled)
            raise
        except Exception as exc:
            logger.exception("parameter extraction job failed", extra={"job_id": job.job_id})
            failed = running_job.model_copy(
                update={
                    "status": JobStatus.FAILED,
                    "error": str(exc),
                    "updated_at": datetime.now(timezone.utc),
                }
            )
            await asyncio.to_thread(self.extraction_repository.save_job, failed)
            return failed

    async def _extract_or_load_document(
        self,
        *,
        document: Document,
        specs: Sequence[ParameterSpec],
        target_mpn: str | None,
        auto_extract: bool,
        force_refresh: bool,
    ) -> DocumentExtractionResult:
        try:
            outline = await asyncio.to_thread(
                self.reading_service.get_outline, document.document_id, limit=1
            )
        except ReadingError as exc:
            return DocumentExtractionResult(
                document_id=document.document_id,
                source_name=document.source_name,
                component_code=document.component_code,
                revision=document.revision,
                status=JobStatus.FAILED,
                error=exc.message,
            )

        resolved_doc = outline.document
        artifact_version = outline.artifact_version
        schema_version = self.settings.extraction_schema_version
        extractor_version = self.settings.extraction_extractor_version
        requested_keys = [spec.key for spec in specs]
        cacheable = target_mpn is None and all(
            self.profile_registry.get_spec(spec.key) == spec for spec in specs
        )

        cached_facts: list[ExtractedParameterFact] = []
        missing_specs: list[ParameterSpec] = list(specs)
        # 当前事实缓存按parameter_key隔离；自定义同名规格可能含不同语义，不能串用。
        if not force_refresh and cacheable:
            cached_facts = await asyncio.to_thread(
                self.extraction_repository.list_facts,
                resolved_doc.document_id,
                artifact_version=artifact_version,
                schema_version=schema_version,
                extractor_version=extractor_version,
                parameter_keys=requested_keys,
                include_not_found=True,
            )
            cached_keys = {fact.parameter_key for fact in cached_facts}
            missing_specs = [spec for spec in specs if spec.key not in cached_keys]

        if not missing_specs:
            return DocumentExtractionResult(
                document_id=resolved_doc.document_id,
                source_name=resolved_doc.source_name,
                component_code=resolved_doc.component_code,
                revision=resolved_doc.revision,
                artifact_version=artifact_version,
                status=JobStatus.COMPLETED,
                cached=True,
                facts=cached_facts,
            )

        if not auto_extract:
            return DocumentExtractionResult(
                document_id=resolved_doc.document_id,
                source_name=resolved_doc.source_name,
                component_code=resolved_doc.component_code,
                revision=resolved_doc.revision,
                artifact_version=artifact_version,
                status=JobStatus.COMPLETED,
                cached=bool(cached_facts),
                facts=cached_facts,
                warnings=[
                    f"uncached parameters skipped (auto_extract=false): "
                    f"{[spec.key for spec in missing_specs]}"
                ],
            )

        if self.extractor is None:
            raise AppError(
                code=ErrorCode.CONFIGURATION_ERROR,
                message="parameter extraction LLM is not configured",
                status_code=503,
            )

        async with self._doc_slots:
            try:
                batches = await self.locator.locate(resolved_doc.document_id, missing_specs)
                if batches:
                    raw_candidates = await self.extractor.extract_batches(
                        document_name=resolved_doc.source_name,
                        batches=batches,
                        specs=missing_specs,
                        target_mpn=target_mpn,
                    )
                else:
                    raw_candidates = []

                assert resolved_doc.chunks_path is not None
                catalog = await asyncio.to_thread(
                    self.reading_service.catalog.load,
                    resolved_doc.document_id,
                    resolved_doc.chunks_path,
                )
                extracted_facts = await asyncio.to_thread(
                    validate_and_merge_candidates,
                    document=resolved_doc,
                    catalog=catalog,
                    specs=missing_specs,
                    candidates=raw_candidates,
                    known_symbols=self.profile_registry.all_known_symbols(),
                    target_mpn=target_mpn,
                    schema_version=schema_version,
                    extractor_version=extractor_version,
                )

                # Stage-2 on-demand fallback: only scan APPLICATION_NOTES / OTHER for parameters
                # still missing after Stage-1 primary table extraction.
                found_keys = {
                    fact.parameter_key
                    for fact in extracted_facts
                    if fact.status is ExtractionStatus.FOUND
                }
                unresolved_specs = [spec for spec in missing_specs if spec.key not in found_keys]
                if unresolved_specs:
                    seen_chunk_ids = {block.chunk_id for batch in batches for block in batch.blocks}
                    fallback_batches = await self.locator.locate_fallback(
                        resolved_doc.document_id,
                        unresolved_specs,
                        exclude_chunk_ids=seen_chunk_ids,
                    )
                    if fallback_batches:
                        fallback_candidates = await self.extractor.extract_batches(
                            document_name=resolved_doc.source_name,
                            batches=fallback_batches,
                            specs=unresolved_specs,
                            target_mpn=target_mpn,
                        )
                        if fallback_candidates:
                            extracted_facts = await asyncio.to_thread(
                                validate_and_merge_candidates,
                                document=resolved_doc,
                                catalog=catalog,
                                specs=missing_specs,
                                candidates=[*raw_candidates, *fallback_candidates],
                                known_symbols=self.profile_registry.all_known_symbols(),
                                target_mpn=target_mpn,
                                schema_version=schema_version,
                                extractor_version=extractor_version,
                            )
                if cacheable:
                    await asyncio.to_thread(
                        self.extraction_repository.replace_facts,
                        document_id=resolved_doc.document_id,
                        artifact_version=artifact_version,
                        schema_version=schema_version,
                        extractor_version=extractor_version,
                        parameter_keys=[spec.key for spec in missing_specs],
                        facts=extracted_facts,
                    )
                combined = [*cached_facts, *extracted_facts]
                return DocumentExtractionResult(
                    document_id=resolved_doc.document_id,
                    source_name=resolved_doc.source_name,
                    component_code=resolved_doc.component_code,
                    revision=resolved_doc.revision,
                    artifact_version=artifact_version,
                    status=JobStatus.COMPLETED,
                    cached=False,
                    facts=combined,
                )
            except AppError:
                raise
            except Exception as exc:
                logger.exception(
                    "single-document parameter extraction failed",
                    extra={"document_id": resolved_doc.document_id},
                )
                return DocumentExtractionResult(
                    document_id=resolved_doc.document_id,
                    source_name=resolved_doc.source_name,
                    component_code=resolved_doc.component_code,
                    revision=resolved_doc.revision,
                    artifact_version=artifact_version,
                    status=JobStatus.FAILED,
                    facts=cached_facts,
                    error=str(exc),
                )

    def _forget_task(self, job_id: str, task: asyncio.Task[ExtractionJobRecord]) -> None:
        if self._tasks.get(job_id) is task:
            self._tasks.pop(job_id, None)
        if not task.cancelled():
            task.exception()

    @staticmethod
    def _request_fingerprint(
        *,
        document_ids: Sequence[str],
        specs: Sequence[ParameterSpec],
        target_mpn: str | None,
    ) -> str:
        payload = {
            "document_ids": list(document_ids),
            "parameter_specs": [spec.model_dump(mode="json") for spec in specs],
            "target_mpn": target_mpn,
        }
        return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()[:16]

    @staticmethod
    def _decode_offset_cursor(
        cursor: str,
        document_id: str,
        artifact_version: str,
        query_fp: str,
    ) -> int:
        try:
            payload = decode_cursor(cursor)
        except (ValueError, KeyError, TypeError) as exc:
            raise ReadingError(kind="invalid", message="malformed cursor") from exc
        if payload.get("v") != _CURSOR_VERSION:
            raise ReadingError(kind="invalid", message="unsupported cursor version")
        if payload.get("document_id") != document_id:
            raise ReadingError(kind="invalid", message="cursor belongs to a different document")
        if payload.get("artifact_version") != artifact_version:
            raise ReadingError(
                kind="stale",
                message="document artifact changed since the cursor was issued",
            )
        if payload.get("query_fingerprint") != query_fp:
            raise ReadingError(kind="stale", message="cursor query parameters changed")
        offset = payload.get("offset")
        if not isinstance(offset, int) or isinstance(offset, bool) or offset < 0:
            raise ReadingError(kind="invalid", message="cursor offset must be a non-negative int")
        return offset
