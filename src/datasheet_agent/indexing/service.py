from __future__ import annotations

import asyncio
import logging
from pathlib import Path

from datasheet_agent.adapters.elasticsearch import ElasticsearchChunkStore
from datasheet_agent.adapters.xinference import XinferenceClient
from datasheet_agent.config import Settings
from datasheet_agent.domain import Chunk, Document, DocumentStatus
from datasheet_agent.ingestion.repository import DocumentRepository
from datasheet_agent.normalization import DatasheetNormalizer

logger = logging.getLogger(__name__)


class DocumentPipeline:
    """Stage 3/4 coordinator: normalize, embed, and atomically replace one document."""

    def __init__(
        self,
        settings: Settings,
        repository: DocumentRepository,
        store: ElasticsearchChunkStore,
        models: XinferenceClient,
        normalizer: DatasheetNormalizer | None = None,
    ) -> None:
        if not settings.embedding_model:
            raise ValueError("embedding model is not configured")
        self.settings = settings
        self.repository = repository
        self.store = store
        self.models = models
        self.normalizer = normalizer or DatasheetNormalizer()
        self._tasks: dict[str, asyncio.Task[Document]] = {}
        self._locks: dict[str, asyncio.Lock] = {}

    async def start(self) -> None:
        await asyncio.to_thread(self.repository.initialize)
        await self.store.initialize()
        interrupted = await asyncio.to_thread(
            self.repository.list_by_status,
            DocumentStatus.NORMALIZING,
            DocumentStatus.NORMALIZED,
            DocumentStatus.INDEXING,
        )
        for document in interrupted:
            if not document.is_legacy:
                self.schedule(document.document_id)

    async def close(self) -> None:
        tasks = list(self._tasks.values())
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        await self.store.close()
        await self.models.close()

    def schedule(self, document_id: str) -> None:
        current = self._tasks.get(document_id)
        if current and not current.done():
            return
        task = asyncio.create_task(self.process(document_id), name=f"index-{document_id}")
        self._tasks[document_id] = task
        task.add_done_callback(lambda done: self._forget(document_id, done))

    async def wait_for(self, document_id: str) -> None:
        task = self._tasks.get(document_id)
        if task:
            await task

    async def process(self, document_id: str) -> Document:
        lock = self._locks.setdefault(document_id, asyncio.Lock())
        async with lock:
            document = await asyncio.to_thread(self.repository.get_document, document_id)
            if document is None:
                raise KeyError(document_id)
            if not self._can_process(document):
                raise RuntimeError(f"document status {document.status.value} cannot be indexed")
            try:
                await asyncio.to_thread(
                    self.repository.update_document,
                    document_id,
                    status=DocumentStatus.NORMALIZING,
                    error=None,
                )
                result = await asyncio.to_thread(self.normalizer.normalize, document)
                if not result.chunks:
                    raise ValueError("normalization produced no searchable chunks")
                chunks_path = self._chunks_path(document)
                await asyncio.to_thread(self.normalizer.write_jsonl, result, chunks_path)
                await asyncio.to_thread(
                    self.repository.update_document,
                    document_id,
                    status=DocumentStatus.NORMALIZED,
                    chunks_path=chunks_path,
                    chunk_count=len(result.chunks),
                    error=None,
                )
                await asyncio.to_thread(
                    self.repository.update_document,
                    document_id,
                    status=DocumentStatus.INDEXING,
                )
                embedded = await self._embed(result.chunks)
                await self.store.replace_document(document_id, embedded)
                return await asyncio.to_thread(
                    self.repository.update_document,
                    document_id,
                    status=DocumentStatus.READY,
                    error=None,
                )
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.exception("document indexing failed", extra={"document_id": document_id})
                await asyncio.to_thread(
                    self.repository.update_document,
                    document_id,
                    status=DocumentStatus.FAILED,
                    error=str(exc),
                )
                raise

    async def _embed(self, chunks: list[Chunk]) -> list[Chunk]:
        embedded: list[Chunk] = []
        batch_size = self.settings.embedding_batch_size
        for offset in range(0, len(chunks), batch_size):
            batch = chunks[offset : offset + batch_size]
            vectors = await self.models.embed(
                [chunk.retrieval_text for chunk in batch], self.settings.embedding_model or ""
            )
            dimension = self.settings.embedding_dimension
            if dimension and any(len(vector) != dimension for vector in vectors):
                raise ValueError("embedding service returned an unexpected vector dimension")
            embedded.extend(
                chunk.model_copy(update={"text_vector": vector})
                for chunk, vector in zip(batch, vectors, strict=True)
            )
        return embedded

    @staticmethod
    def _can_process(document: Document) -> bool:
        if document.status in {
            DocumentStatus.PARSED,
            DocumentStatus.LEGACY,
            DocumentStatus.NORMALIZING,
            DocumentStatus.NORMALIZED,
            DocumentStatus.INDEXING,
            DocumentStatus.READY,
        }:
            return True
        return document.status is DocumentStatus.FAILED and bool(
            document.content_list_path or document.markdown_path
        )

    def _chunks_path(self, document: Document) -> Path:
        if document.markdown_path:
            return document.markdown_path.parent / "chunks.jsonl"
        return self.settings.storage_root / "normalized" / document.document_id / "chunks.jsonl"

    def _forget(self, document_id: str, task: asyncio.Task[Document]) -> None:
        if self._tasks.get(document_id) is task:
            self._tasks.pop(document_id, None)
        if not task.cancelled():
            task.exception()
