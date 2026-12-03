from __future__ import annotations

import asyncio
import logging
import re
from pathlib import Path

from datasheet_agent.adapters.elasticsearch import ElasticsearchChunkStore
from datasheet_agent.adapters.xinference import XinferenceClient
from datasheet_agent.config import Settings
from datasheet_agent.domain import Chunk, Document, DocumentStatus
from datasheet_agent.ingestion.repository import DocumentRepository
from datasheet_agent.normalization import DatasheetNormalizer
from datasheet_agent.observability import trace_stage

logger = logging.getLogger(__name__)

# --- Embedding input boundary -------------------------------------------------
# The Xinference/OpenAI-compatible /v1/embeddings endpoint has no request-level
# truncation flag and this deployment rejects inputs above the model's
# max_tokens instead of clipping them (case54: one 27,457-char table row was
# tokenized to 8,193 tokens and failed the whole document, even at batch=1).
# Inputs are therefore bounded deterministically on the client side.
#
# bge-m3's XLM-RoBERTa sentencepiece tokenizer is neither bundled with this
# project nor reachable without downloading a model, so the token count is
# *estimated* from the character mix instead of being treated as 1 char = 1
# token.  Measured on this corpus, ASCII-dominated datasheet text runs
# ~3.3-4 chars/token (case54: 27,457 chars -> 8,193 tokens) while CJK runs
# ~1-1.5, so charging one token per CJK character and one token per three
# other characters estimates at or above the true count.  The 10% margin
# absorbs rarer multi-piece characters and the truncation marker itself.
_CJK_CHARACTERS = re.compile(
    # CJK punctuation/kana, ext-A, unified ideographs, Hangul syllables,
    # compatibility ideographs and fullwidth forms -- the ranges a datasheet
    # mixes into otherwise ASCII technical prose.
    "[\u3000-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af\uf900-\ufaff\uff00-\uffef]"
)
_TOKEN_ESTIMATE_MARGIN = 0.9
_EMBEDDING_TRUNCATION_MARKER = " ...[embedding input truncated]... "


def _estimate_tokens(text: str) -> int:
    """Conservative token estimate for the embedding model (never under-counts)."""
    cjk = len(_CJK_CHARACTERS.findall(text))
    return cjk + (len(text) - cjk + 2) // 3


def _char_prefix_for_tokens(text: str, tokens: int) -> int:
    """Length of the longest ``text`` prefix worth at most ``tokens`` tokens."""
    remaining = tokens * 3
    for index, char in enumerate(text):
        weight = 3 if _CJK_CHARACTERS.match(char) else 1
        if remaining < weight:
            return index
        remaining -= weight
    return len(text)


def _limit_embedding_input(text: str, max_tokens: int) -> str:
    """Deterministically head-tail bound ``text`` to an estimated token budget.

    Keeping both ends preserves the leading context (heading, table title,
    real column headers) and the trailing cells where datasheets park units
    and conditions, which a plain tail cut would silently drop.  The marker's
    own tokens are reserved up front, so the result never exceeds the budget.
    Text within the budget is returned unchanged (same object).
    """
    marker_tokens = _estimate_tokens(_EMBEDDING_TRUNCATION_MARKER)
    budget = int(max_tokens * _TOKEN_ESTIMATE_MARGIN) - marker_tokens
    if budget <= 0 or _estimate_tokens(text) <= budget:
        return text
    head_end = _char_prefix_for_tokens(text, (budget + 1) // 2)
    tail_start = len(text) - _char_prefix_for_tokens(text[::-1], budget // 2)
    if tail_start <= head_end:
        return text[: _char_prefix_for_tokens(text, budget)]
    return f"{text[:head_end].rstrip()}{_EMBEDDING_TRUNCATION_MARKER}{text[tail_start:].lstrip()}"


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
                with trace_stage("normalize", document_id=document_id):
                    result = await asyncio.to_thread(self.normalizer.normalize, document)
                if not result.chunks:
                    raise ValueError("normalization produced no searchable chunks")
                chunks_path = self._chunks_path(document)
                with trace_stage("chunks.write", document_id=document_id):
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
                with trace_stage("embedding", document_id=document_id):
                    embedded = await self._embed(result.chunks)
                with trace_stage("index.write", document_id=document_id):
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
                logger.exception(
                    "document indexing failed",
                    extra={
                        "document_id": document_id,
                        "stage": "indexing",
                        "event": "failed",
                        "error_type": type(exc).__name__,
                    },
                )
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
                [self._embedding_input(chunk) for chunk in batch],
                self.settings.embedding_model or "",
            )
            dimension = self.settings.embedding_dimension
            if dimension and any(len(vector) != dimension for vector in vectors):
                raise ValueError("embedding service returned an unexpected vector dimension")
            embedded.extend(
                chunk.model_copy(update={"text_vector": vector})
                for chunk, vector in zip(batch, vectors, strict=True)
            )
        return embedded

    def _embedding_input(self, chunk: Chunk) -> str:
        """Return the embedding input, bounded to the configured token budget.

        Truncation only affects the string sent to the model: the chunk id,
        the reference text and the retrieval_text indexed for BM25 stay
        untouched, so a normalization gap can degrade one embedding but never
        fail the whole document again.
        """
        max_tokens = self.settings.embedding_max_input_tokens
        text = chunk.retrieval_text
        if max_tokens is None:
            return text
        limited = _limit_embedding_input(text, max_tokens)
        if limited is not text:
            # Lengths and ids only -- never log chunk content.
            logger.warning(
                "embedding input truncated to fit the %d token limit: "
                "document_id=%s chunk_id=%s original_chars=%d truncated_chars=%d",
                max_tokens,
                chunk.document_id,
                chunk.chunk_id,
                len(text),
                len(limited),
            )
        return limited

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
            document.structured_content_path or document.markdown_path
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
