"""Reading services: full evidence lookup, outline, and paged section reads."""

from __future__ import annotations

import base64
import hashlib
import json
from dataclasses import dataclass
from typing import Any

from datasheet_agent.domain import Chunk, Document, ElementType
from datasheet_agent.ingestion.repository import DocumentRepository
from datasheet_agent.reading.catalog import (
    BLOCK_KINDS,
    CatalogEntry,
    ChunkCatalog,
    DocumentCatalog,
    SectionRecord,
    countable_block_kind,
)

_CURSOR_VERSION = 1
_MAX_LAZY_DOCUMENT_PROBES = 500


class ReadingError(Exception):
    """Domain error raised by the reading services and mapped by the API layer."""

    def __init__(self, *, kind: str, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.kind = kind  # not_found | not_ready | invalid | stale
        self.message = message
        self.details = details or {}


@dataclass(frozen=True)
class TableRowRef:
    chunk_id: str
    page: int | None
    row_text: str


@dataclass(frozen=True)
class TableContext:
    table_title: str | None
    column_headers: list[str]
    footnotes: list[str]
    row_index: int
    row_count: int
    rows: list[TableRowRef]
    truncated: bool


@dataclass(frozen=True)
class EvidenceDetail:
    document: Document
    artifact_version: str
    chunk: Chunk
    entry: CatalogEntry
    section: SectionRecord | None
    table: TableContext | None


@dataclass(frozen=True)
class OutlinePage:
    document: Document
    artifact_version: str
    section_count: int
    sections: list[SectionRecord]
    truncated: bool
    next_cursor: str | None


@dataclass(frozen=True)
class SectionBlock:
    chunk: Chunk
    entry: CatalogEntry
    section: SectionRecord
    row_index: int | None
    row_count: int | None


@dataclass(frozen=True)
class SectionPage:
    document: Document
    artifact_version: str
    blocks: list[SectionBlock]
    truncated: bool
    next_cursor: str | None


def encode_cursor(payload: dict[str, Any]) -> str:
    return base64.urlsafe_b64encode(json.dumps(payload, sort_keys=True).encode()).decode()


def decode_cursor(cursor: str) -> dict[str, Any]:
    padded = cursor + "=" * (-len(cursor) % 4)
    payload = json.loads(base64.urlsafe_b64decode(padded.encode()))
    if not isinstance(payload, dict):
        raise ValueError("cursor payload must be an object")
    return payload


def query_fingerprint(*parts: Any) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()[:12]


class ReadingService:
    """Evidence, outline, and section reads backed by the chunk catalog.

    The service depends only on PostgreSQL and the local chunks artifacts; it stays
    available when MinerU, Elasticsearch, or the LLM services are down.
    """

    def __init__(self, repository: DocumentRepository, catalog: ChunkCatalog) -> None:
        self.repository = repository
        self.catalog = catalog

    # --- evidence ---------------------------------------------------------------

    def locate_sections(
        self, document_id: str, chunk_ids: list[str], *, artifact_version: str
    ) -> dict[str, SectionRecord]:
        """从同版阅读目录批量定位检索命中；ES的parent_id不是阅读API章节ID。"""
        _, catalog = self._resolve_document(document_id)
        if catalog.fingerprint != artifact_version:
            raise ReadingError(kind="stale", message="document artifact changed during search")
        result = {}
        for key in chunk_ids:
            entry = catalog.chunk_by_id.get(key)
            if entry and entry.section_id in catalog.section_by_id:
                result[key] = catalog.section_by_id[entry.section_id]
        return result

    def get_evidence(
        self,
        chunk_id: str,
        *,
        expected_document_id: str | None = None,
        max_table_rows: int = 200,
    ) -> EvidenceDetail:
        if expected_document_id is not None:
            document, catalog = self._resolve_document(expected_document_id)
            entry = catalog.chunk_by_id.get(chunk_id)
            if entry is None:
                raise ReadingError(
                    kind="not_found",
                    message="evidence chunk not found in the expected document",
                    details={
                        "chunk_id": chunk_id,
                        "document_id": document.document_id,
                        "expected_document_id": expected_document_id,
                    },
                )
        else:
            document, catalog, entry = self._locate_chunk(chunk_id)

        chunk = catalog.read_chunk(entry)
        section = catalog.section_by_id.get(entry.section_id)
        table = (
            self._table_context(catalog, entry, chunk, max_table_rows)
            if chunk.element_type is ElementType.TABLE_ROW
            else None
        )
        return EvidenceDetail(
            document=document,
            artifact_version=catalog.fingerprint,
            chunk=chunk,
            entry=entry,
            section=section,
            table=table,
        )

    def _locate_chunk(self, chunk_id: str) -> tuple[Document, DocumentCatalog, CatalogEntry]:
        """Find a chunk without a document hint: index first, then lazy probes."""
        owner = self.catalog.find_chunk_document(chunk_id)
        if owner is not None:
            document, catalog = self._resolve_document(owner)
            entry = catalog.chunk_by_id.get(chunk_id)
            if entry is not None:
                return document, catalog, entry
        for document_id in self.catalog.catalogable_document_ids()[:_MAX_LAZY_DOCUMENT_PROBES]:
            document, catalog = self._resolve_document(document_id)
            entry = catalog.chunk_by_id.get(chunk_id)
            if entry is not None:
                return document, catalog, entry
        raise ReadingError(
            kind="not_found",
            message="evidence chunk not found",
            details={"chunk_id": chunk_id},
        )

    def _table_context(
        self, catalog: DocumentCatalog, entry: CatalogEntry, chunk: Chunk, max_table_rows: int
    ) -> TableContext:
        """Full table around one row, bounded by the table-ownership check."""
        start, end = self._table_run(catalog, entry)
        row_count = end - start + 1
        row_index = entry.seq - start
        truncated = row_count > max_table_rows
        window_from, window_to = start, end
        if truncated:
            window_from = min(max(start, entry.seq - max_table_rows // 2), end - max_table_rows + 1)
            window_to = window_from + max_table_rows - 1
        entries = catalog.entries
        rows = [
            TableRowRef(
                chunk_id=entries[seq].chunk_id,
                page=entries[seq].page,
                row_text=self._row_text(catalog, entries[seq]),
            )
            for seq in range(window_from, window_to + 1)
        ]
        return TableContext(
            table_title=chunk.table_title,
            column_headers=list(chunk.column_headers),
            footnotes=list(chunk.footnotes),
            row_index=row_index,
            row_count=row_count,
            rows=rows,
            truncated=truncated,
        )

    def _row_text(self, catalog: DocumentCatalog, entry: CatalogEntry) -> str:
        chunk = catalog.read_chunk(entry)
        return chunk.row_text or chunk.text

    def _table_run(self, catalog: DocumentCatalog, entry: CatalogEntry) -> tuple[int, int]:
        """Inclusive entry span of the table that owns ``entry``.

        Adjacent table rows extend the run only while they provably belong to
        the same table (see ``_same_table``); two different tables that merely
        sit next to each other stop the scan, while a continuation of one
        table across pages still merges.
        """
        entries = catalog.entries
        chunks: dict[int, Chunk] = {}

        def chunk_at(seq: int) -> Chunk:
            cached = chunks.get(seq)
            if cached is None:
                cached = catalog.read_chunk(entries[seq])
                chunks[seq] = cached
            return cached

        start = entry.seq
        while start > 0 and entries[start - 1].element_type is ElementType.TABLE_ROW:
            if not self._same_table(chunk_at(start - 1), chunk_at(start)):
                break
            start -= 1
        end = entry.seq
        while end + 1 < len(entries) and entries[end + 1].element_type is ElementType.TABLE_ROW:
            if not self._same_table(chunk_at(end), chunk_at(end + 1)):
                break
            end += 1
        return start, end

    @staticmethod
    def _table_signature(chunk: Chunk) -> tuple[str | None, tuple[str, ...]]:
        """Table identity fields carried by a row: title plus column headers."""
        return (chunk.table_title or None, tuple(chunk.column_headers))

    @classmethod
    def _same_table(cls, previous: Chunk, current: Chunk) -> bool:
        """Whether two adjacent table-row chunks belong to the same table.

        Different titles or column headers always mean different tables. With
        a matching signature, an equal ``parent_id`` (the normalizer derives
        it from page plus heading path) settles it directly. A different or
        missing parent only merges as a strict cross-page continuation of one
        table: same heading path, forward page order, and a non-empty
        signature as positive evidence, so rows without any table metadata
        never merge across parents.
        """
        if cls._table_signature(previous) != cls._table_signature(current):
            return False
        if previous.parent_id is not None and previous.parent_id == current.parent_id:
            return True
        if tuple(previous.heading_path) != tuple(current.heading_path):
            return False
        if previous.page is not None and current.page is not None and current.page < previous.page:
            return False
        return bool(previous.table_title or previous.column_headers)

    # --- outline ----------------------------------------------------------------

    def get_outline(
        self,
        document_id: str,
        *,
        cursor: str | None = None,
        limit: int = 100,
    ) -> OutlinePage:
        document, catalog = self._resolve_document(document_id)
        offset = 0
        if cursor is not None:
            payload = self._cursor_payload(cursor, document, catalog.fingerprint)
            offset = self._cursor_int(payload, "offset")
        window = catalog.sections[offset : offset + limit]
        truncated = offset + limit < len(catalog.sections)
        next_cursor = None
        if truncated:
            next_cursor = encode_cursor(
                {
                    "v": _CURSOR_VERSION,
                    "document_id": document.document_id,
                    "artifact_version": catalog.fingerprint,
                    "offset": offset + limit,
                }
            )
        return OutlinePage(
            document=document,
            artifact_version=catalog.fingerprint,
            section_count=len(catalog.sections),
            sections=window,
            truncated=truncated,
            next_cursor=next_cursor,
        )

    # --- section reads -----------------------------------------------------------

    def read_sections(
        self,
        document_id: str,
        *,
        section_ids: list[str],
        element_types: list[str] | None = None,
        cursor: str | None = None,
        limit: int = 50,
    ) -> SectionPage:
        document, catalog = self._resolve_document(document_id)
        kinds = self._block_kinds(element_types)
        query_fp = query_fingerprint(sorted(section_ids), sorted(kinds) if kinds else None)
        position = 0
        if cursor is not None:
            payload = self._cursor_payload(cursor, document, catalog.fingerprint)
            if payload.get("query_fingerprint") != query_fp:
                raise ReadingError(
                    kind="stale",
                    message="cursor was issued for a different section query",
                    details={"cursor_query_fingerprint": payload.get("query_fingerprint")},
                )
            position = self._cursor_int(payload, "position")

        targets: list[SectionRecord] = []
        unknown: list[str] = []
        for section_id in section_ids:
            section = catalog.section_by_id.get(section_id)
            if section is None:
                unknown.append(section_id)
            elif section not in targets:
                targets.append(section)
        if unknown:
            raise ReadingError(
                kind="not_found",
                message="unknown section ids for this document",
                details={"unknown_section_ids": unknown, "document_id": document.document_id},
            )
        targets.sort(key=lambda section: section.ordinal)

        def matches(entry: CatalogEntry) -> bool:
            kind = countable_block_kind(entry.element_type)
            return kind is not None and (kinds is None or kind in kinds)

        blocks: list[SectionBlock] = []
        cursor_seq = position
        exhausted = True
        for section in targets:
            for entry in catalog.entries[section.chunk_seq_from : section.chunk_seq_to + 1]:
                if entry.seq < position or not matches(entry):
                    continue
                if len(blocks) >= limit:
                    exhausted = False
                    break
                blocks.append(self._section_block(catalog, entry, section))
                cursor_seq = entry.seq
            if not exhausted:
                break
        # ``exhausted`` only says the limit was reached; whether a next page
        # exists is decided by the remaining matching entries alone.  When a
        # page yields no blocks the resume position stays at the incoming one,
        # so already-read entries behind the cursor are never recounted.
        next_position = cursor_seq + 1 if blocks else position
        truncated = self._has_more_matching(catalog, targets, next_position, matches)
        next_cursor = None
        if truncated:
            next_cursor = encode_cursor(
                {
                    "v": _CURSOR_VERSION,
                    "document_id": document.document_id,
                    "artifact_version": catalog.fingerprint,
                    "query_fingerprint": query_fp,
                    "position": next_position,
                }
            )
        return SectionPage(
            document=document,
            artifact_version=catalog.fingerprint,
            blocks=blocks,
            truncated=truncated,
            next_cursor=next_cursor,
        )

    def _has_more_matching(
        self,
        catalog: DocumentCatalog,
        targets: list[SectionRecord],
        from_position: int,
        matches: Any,
    ) -> bool:
        for section in targets:
            if section.chunk_seq_to < from_position:
                continue
            for entry in catalog.entries[
                max(section.chunk_seq_from, from_position) : section.chunk_seq_to + 1
            ]:
                if matches(entry):
                    return True
        return False

    def _section_block(
        self, catalog: DocumentCatalog, entry: CatalogEntry, section: SectionRecord
    ) -> SectionBlock:
        chunk = catalog.read_chunk(entry)
        row_index = row_count = None
        if chunk.element_type is ElementType.TABLE_ROW:
            start, end = self._table_run(catalog, entry)
            row_index = entry.seq - start
            row_count = end - start + 1
        return SectionBlock(
            chunk=chunk,
            entry=entry,
            section=section,
            row_index=row_index,
            row_count=row_count,
        )

    # --- shared helpers ----------------------------------------------------------

    def _resolve_document(self, document_id: str) -> tuple[Document, DocumentCatalog]:
        canonical_id = self.catalog.resolve_document_id(document_id)
        if canonical_id is None:
            raise ReadingError(
                kind="not_found",
                message="document not found",
                details={"document_id": document_id},
            )
        document = self.repository.get_document(canonical_id)
        if document is None:
            raise ReadingError(
                kind="not_found",
                message="document not found",
                details={"document_id": document_id},
            )
        chunks_path = document.chunks_path
        if chunks_path is None or not chunks_path.is_file():
            raise ReadingError(
                kind="not_ready",
                message="document has no readable chunks artifact yet",
                details={"document_id": document.document_id, "status": document.status.value},
            )
        return document, self.catalog.load(canonical_id, chunks_path)

    def _cursor_payload(self, cursor: str, document: Document, fingerprint: str) -> dict[str, Any]:
        try:
            payload = decode_cursor(cursor)
        except (ValueError, KeyError, TypeError) as exc:
            raise ReadingError(kind="invalid", message="malformed cursor") from exc
        if payload.get("v") != _CURSOR_VERSION:
            raise ReadingError(kind="invalid", message="unsupported cursor version")
        if payload.get("document_id") != document.document_id:
            raise ReadingError(
                kind="invalid",
                message="cursor belongs to a different document",
                details={"cursor_document_id": payload.get("document_id")},
            )
        if payload.get("artifact_version") != fingerprint:
            raise ReadingError(
                kind="stale",
                message="document artifact changed since the cursor was issued",
                details={
                    "cursor_artifact_version": payload.get("artifact_version"),
                    "artifact_version": fingerprint,
                },
            )
        return payload

    @staticmethod
    def _cursor_int(payload: dict[str, Any], key: str) -> int:
        value = payload.get(key)
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            raise ReadingError(kind="invalid", message=f"cursor field {key} must be a position")
        return value

    @staticmethod
    def _block_kinds(element_types: list[str] | None) -> list[str] | None:
        if not element_types:
            return None
        unknown = [kind for kind in element_types if kind not in BLOCK_KINDS]
        if unknown:
            raise ReadingError(
                kind="invalid",
                message="unsupported element types",
                details={"unsupported": sorted(set(unknown)), "supported": list(BLOCK_KINDS)},
            )
        return list(dict.fromkeys(element_types))


def section_title_for(section: SectionRecord | None) -> str | None:
    """Display title for an evidence or block section."""
    if section is None:
        return None
    return " > ".join(section.heading_path) if section.heading_path else section.title
