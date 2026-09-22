"""Persistent reading catalog built from normalized chunks.

The catalog turns the authoritative ``chunks.jsonl`` artifacts into an
SQLite-addressable index of chunk byte offsets plus a stable section tree, so
evidence, outline, and section reads never rescan the whole corpus per request.
``artifact_version`` is the SHA-256 fingerprint of the chunks file itself and
is shared by every reading endpoint. Persisted rows additionally carry
``CATALOG_VERSION``: when the schema or the id-derivation algorithms change in
code, stored catalogs are rebuilt from the artifact instead of being served.
Per request the fingerprint (a full-file hash) is guarded by an in-memory
cache keyed on the artifact's file identity, so unchanged documents are served
without re-hashing, querying SQLite, or reading the artifact.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from datasheet_agent.domain import Chunk, DocumentStatus, ElementType

# Canonical block kinds shared by the outline statistics and section reads.
BLOCK_KIND_TEXT = "text"
BLOCK_KIND_TABLE = "table"
BLOCK_KIND_IMAGE = "image"
BLOCK_KIND_CODE = "code_block"
BLOCK_KIND_EQUATION = "equation"
BLOCK_KINDS = (
    BLOCK_KIND_TEXT,
    BLOCK_KIND_TABLE,
    BLOCK_KIND_IMAGE,
    BLOCK_KIND_CODE,
    BLOCK_KIND_EQUATION,
)

_ELEMENT_BLOCK_KIND: dict[ElementType, str] = {
    ElementType.HEADING: BLOCK_KIND_TEXT,
    ElementType.PARAGRAPH: BLOCK_KIND_TEXT,
    ElementType.LIST: BLOCK_KIND_TEXT,
    ElementType.CAPTION: BLOCK_KIND_TEXT,
    ElementType.FOOTNOTE: BLOCK_KIND_TEXT,
    ElementType.TABLE_ROW: BLOCK_KIND_TABLE,
    ElementType.FIGURE: BLOCK_KIND_IMAGE,
}

# Sections without any heading (foreword text before the first title, or fully
# unheaded documents) are grouped under this synthetic section.
PREAMBLE_TITLE = "(preamble)"

# Version of the persisted catalog schema and derivation algorithms (section
# ids). Rows written by a different version are treated as stale and rebuilt
# from the artifact on the next load, so a code upgrade can never serve ids
# derived by an older algorithm. 0 marks pre-versioning rows.
CATALOG_VERSION = 2

_READABLE_STATUSES = frozenset(
    {
        DocumentStatus.LEGACY,
        DocumentStatus.NORMALIZED,
        DocumentStatus.INDEXING,
        DocumentStatus.READY,
    }
)


def element_block_kind(element_type: ElementType) -> str:
    """Map a domain element type to the public block kind."""
    return _ELEMENT_BLOCK_KIND[element_type]


def countable_block_kind(element_type: ElementType) -> str | None:
    """Block kind counted by outline statistics, or ``None`` for headings.

    Heading chunks are carried by the section title itself; counting and
    returning them as blocks would duplicate the section metadata.
    """
    if element_type is ElementType.HEADING:
        return None
    return _ELEMENT_BLOCK_KIND[element_type]


def fingerprint_bytes(payload: bytes) -> str:
    """Artifact version: the SHA-256 fingerprint of the chunks artifact."""
    return hashlib.sha256(payload).hexdigest()[:16]


@dataclass(frozen=True)
class CatalogEntry:
    chunk_id: str
    seq: int
    byte_offset: int
    byte_length: int
    parent_id: str | None
    element_type: ElementType
    section_id: str
    page: int | None


@dataclass(frozen=True)
class SectionRecord:
    section_id: str
    ordinal: int
    parent_section_id: str | None
    title: str
    level: int
    heading_path: tuple[str, ...]
    chunk_seq_from: int
    chunk_seq_to: int
    page_from: int | None
    page_to: int | None
    element_counts: dict[str, int]


class DocumentCatalog:
    """In-memory view of one document's chunk index and section tree."""

    def __init__(
        self,
        *,
        document_id: str,
        fingerprint: str,
        chunks_path: Path,
        entries: list[CatalogEntry],
        sections: list[SectionRecord],
    ) -> None:
        self.document_id = document_id
        self.fingerprint = fingerprint
        self.chunks_path = chunks_path
        self.entries = entries
        self.sections = sections
        self.chunk_by_id: dict[str, CatalogEntry] = {entry.chunk_id: entry for entry in entries}
        self.section_by_id: dict[str, SectionRecord] = {
            section.section_id: section for section in sections
        }

    def read_chunk(self, entry: CatalogEntry) -> Chunk:
        """Read one chunk payload from its recorded byte range."""
        with self.chunks_path.open("rb") as stream:
            stream.seek(entry.byte_offset)
            raw = stream.read(entry.byte_length)
        payload: dict[str, Any] = json.loads(raw)
        chunk = Chunk.model_validate(payload)
        if chunk.chunk_id != entry.chunk_id:
            raise ValueError(
                f"chunk catalog drifted from artifact at seq {entry.seq}: "
                f"expected {entry.chunk_id}, found {chunk.chunk_id}"
            )
        return chunk


@dataclass(frozen=True)
class _ArtifactIdentity:
    """Cheap file identity of a chunks artifact, compared once per request.

    ``fingerprint_of`` reads the whole artifact, so it is only computed when
    this signature changes: the same resolved path, device, inode, size, and
    timestamps mean the previously built catalog still describes the file on
    disk and can be served as-is.
    """

    resolved_path: str
    device: int
    inode: int
    size: int
    mtime_ns: int
    ctime_ns: int


def _artifact_identity(chunks_path: Path) -> _ArtifactIdentity:
    stat = chunks_path.stat()
    return _ArtifactIdentity(
        resolved_path=str(chunks_path.resolve()),
        device=stat.st_dev,
        inode=stat.st_ino,
        size=stat.st_size,
        mtime_ns=stat.st_mtime_ns,
        ctime_ns=stat.st_ctime_ns,
    )


@dataclass
class _SectionBuilder:
    section_id: str
    ordinal: int
    parent_section_id: str | None
    title: str
    level: int
    heading_path: tuple[str, ...]
    seq_from: int
    seq_to: int
    pages: list[int] = field(default_factory=list)
    element_counts: dict[str, int] = field(
        default_factory=lambda: {kind: 0 for kind in BLOCK_KINDS}
    )

    def finish(self) -> SectionRecord:
        pages = sorted(set(self.pages))
        return SectionRecord(
            section_id=self.section_id,
            ordinal=self.ordinal,
            parent_section_id=self.parent_section_id,
            title=self.title,
            level=self.level,
            heading_path=self.heading_path,
            chunk_seq_from=self.seq_from,
            chunk_seq_to=self.seq_to,
            page_from=pages[0] if pages else None,
            page_to=pages[-1] if pages else None,
            element_counts=self.element_counts,
        )


def _section_id(document_id: str, heading_path: tuple[str, ...], occurrence: int) -> str:
    seed = "\x1f".join([document_id, "outline", *heading_path, str(occurrence)])
    return "sec-" + hashlib.sha256(seed.encode()).hexdigest()[:20]


def build_sections(document_id: str, chunks: list[Chunk]) -> tuple[list[SectionRecord], list[str]]:
    """Group ordered chunks into stable sections.

    A new section starts wherever the heading path changes, so the same section
    continued across pages merges into one record while two distinct sections
    that happen to share a title stay separate. Section ids hash the document,
    the heading path, and the occurrence number of that path: inserting a
    differently-titled section earlier leaves every existing id untouched
    (occurrence counts are per path), while repeated paths still get distinct
    ids. Returns the section records plus the owning section id per chunk,
    aligned with the input order.
    """
    sections: list[_SectionBuilder] = []
    chunk_section_ids: list[str] = []
    active_by_path: dict[tuple[str, ...], str] = {}
    path_occurrences: dict[tuple[str, ...], int] = {}
    current_path: tuple[str, ...] | None = None

    for seq, chunk in enumerate(chunks):
        path = tuple(chunk.heading_path)
        if path != current_path:
            title = path[-1] if path else PREAMBLE_TITLE
            ordinal = len(sections)
            occurrence = path_occurrences.get(path, 0)
            path_occurrences[path] = occurrence + 1
            section_id = _section_id(document_id, path, occurrence)
            # The parent is the most recent section opened for the shorter
            # path; top-level sections have no parent, and a preamble never
            # becomes one.
            parent = active_by_path.get(path[:-1]) if len(path) >= 2 else None
            sections.append(
                _SectionBuilder(
                    section_id=section_id,
                    ordinal=ordinal,
                    parent_section_id=parent,
                    title=title,
                    level=max(1, len(path)),
                    heading_path=path,
                    seq_from=seq,
                    seq_to=seq,
                )
            )
            current_path = path
            active_by_path[path] = section_id

        builder = sections[-1]
        builder.seq_to = seq
        if chunk.page is not None:
            builder.pages.append(chunk.page)
        kind = countable_block_kind(chunk.element_type)
        if kind is not None:
            builder.element_counts[kind] += 1
        chunk_section_ids.append(builder.section_id)

    return [builder.finish() for builder in sections], chunk_section_ids


class ChunkCatalog:
    """SQLite-backed index of chunk offsets and section trees per document."""

    def __init__(self, database_path: Path) -> None:
        self.database_path = database_path
        self._locks: dict[str, threading.Lock] = {}
        self._guard = threading.Lock()
        self._cache: dict[str, tuple[_ArtifactIdentity, DocumentCatalog]] = {}

    def initialize(self) -> None:
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS reading_documents (
                    document_id TEXT PRIMARY KEY,
                    fingerprint TEXT NOT NULL,
                    chunk_count INTEGER NOT NULL,
                    section_count INTEGER NOT NULL,
                    built_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS reading_chunks (
                    document_id TEXT NOT NULL,
                    chunk_id TEXT NOT NULL,
                    seq INTEGER NOT NULL,
                    byte_offset INTEGER NOT NULL,
                    byte_length INTEGER NOT NULL,
                    parent_id TEXT,
                    element_type TEXT NOT NULL,
                    section_id TEXT NOT NULL,
                    page INTEGER,
                    PRIMARY KEY (document_id, chunk_id)
                );
                CREATE TABLE IF NOT EXISTS reading_sections (
                    document_id TEXT NOT NULL,
                    section_id TEXT NOT NULL,
                    ordinal INTEGER NOT NULL,
                    parent_section_id TEXT,
                    title TEXT NOT NULL,
                    level INTEGER NOT NULL,
                    heading_path TEXT NOT NULL,
                    chunk_seq_from INTEGER NOT NULL,
                    chunk_seq_to INTEGER NOT NULL,
                    page_from INTEGER,
                    page_to INTEGER,
                    element_counts TEXT NOT NULL,
                    PRIMARY KEY (document_id, section_id)
                );
                CREATE INDEX IF NOT EXISTS idx_reading_chunks_chunk_id
                    ON reading_chunks(chunk_id);
                CREATE INDEX IF NOT EXISTS idx_reading_chunks_parent
                    ON reading_chunks(document_id, parent_id);
                """
            )
            # Minimal migration for databases written before catalog
            # versioning: add the column with 0 so every legacy row reads as
            # stale and is rebuilt from the artifact on its next load.
            columns = {
                str(row["name"])
                for row in connection.execute("PRAGMA table_info(reading_documents)")
            }
            if "catalog_version" not in columns:
                connection.execute(
                    "ALTER TABLE reading_documents "
                    "ADD COLUMN catalog_version INTEGER NOT NULL DEFAULT 0"
                )

    def resolve_document_id(self, requested: str) -> str | None:
        """Canonical document row id for a document id or legacy alias."""
        with self._connect() as connection:
            row = connection.execute(
                "SELECT document_id FROM documents WHERE document_id = ?", (requested,)
            ).fetchone()
            if row is not None:
                return str(row["document_id"])
            row = connection.execute(
                """
                SELECT documents.document_id AS document_id FROM documents
                JOIN document_aliases
                  ON document_aliases.document_id = documents.document_id
                WHERE document_aliases.alias_id = ?
                """,
                (requested,),
            ).fetchone()
        return str(row["document_id"]) if row is not None else None

    def find_chunk_document(self, chunk_id: str) -> str | None:
        """Document owning ``chunk_id`` across every cataloged document."""
        with self._connect() as connection:
            row = connection.execute(
                "SELECT document_id FROM reading_chunks WHERE chunk_id = ? LIMIT 1", (chunk_id,)
            ).fetchone()
        return str(row["document_id"]) if row is not None else None

    def catalogable_document_ids(self) -> list[str]:
        """Document ids that have a chunks artifact, oldest first."""
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT document_id FROM documents WHERE chunks_path IS NOT NULL "
                "ORDER BY created_at, document_id"
            ).fetchall()
        return [str(row["document_id"]) for row in rows]

    def load(self, document_id: str, chunks_path: Path) -> DocumentCatalog:
        """Load the catalog for one document, rebuilding it when stale.

        While the artifact's file identity is unchanged, the previous
        ``DocumentCatalog`` is served straight from the in-memory cache: no
        re-hashing, no SQLite round-trip, no artifact scan. Any change to the
        path, inode, size, or timestamps falls through to the fingerprint
        check and the usual rebuild, so ``artifact_version`` stays the true
        content hash and previously issued cursors still invalidate.
        """
        cached = self._cached(document_id, _artifact_identity(chunks_path))
        if cached is not None:
            return cached
        lock = self._lock_for(document_id)
        with lock:
            # Re-check under the lock: another request may have built it.
            identity = _artifact_identity(chunks_path)
            cached = self._cached(document_id, identity)
            if cached is not None:
                return cached
            catalog = self._select(document_id, chunks_path, fingerprint_of(chunks_path))
            if catalog is None:
                catalog = self._build(document_id, chunks_path)
            self._store(document_id, identity, catalog)
            return catalog

    def _cached(self, document_id: str, identity: _ArtifactIdentity) -> DocumentCatalog | None:
        with self._guard:
            cached = self._cache.get(document_id)
        if cached is None or cached[0] != identity:
            return None
        return cached[1]

    def _store(
        self, document_id: str, identity: _ArtifactIdentity, catalog: DocumentCatalog
    ) -> None:
        with self._guard:
            self._cache[document_id] = (identity, catalog)

    def _lock_for(self, document_id: str) -> threading.Lock:
        with self._guard:
            lock = self._locks.get(document_id)
            if lock is None:
                lock = threading.Lock()
                self._locks[document_id] = lock
            return lock

    def _select(
        self, document_id: str, chunks_path: Path, fingerprint: str
    ) -> DocumentCatalog | None:
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT fingerprint, chunk_count, section_count, catalog_version
                FROM reading_documents WHERE document_id = ?
                """,
                (document_id,),
            ).fetchone()
            if (
                row is None
                or str(row["fingerprint"]) != fingerprint
                or int(row["catalog_version"]) != CATALOG_VERSION
            ):
                return None
            chunk_rows = connection.execute(
                """
                SELECT chunk_id, seq, byte_offset, byte_length, parent_id,
                       element_type, section_id, page
                FROM reading_chunks WHERE document_id = ? ORDER BY seq
                """,
                (document_id,),
            ).fetchall()
            section_rows = connection.execute(
                """
                SELECT section_id, ordinal, parent_section_id, title, level, heading_path,
                       chunk_seq_from, chunk_seq_to, page_from, page_to, element_counts
                FROM reading_sections WHERE document_id = ? ORDER BY ordinal
                """,
                (document_id,),
            ).fetchall()
        if len(chunk_rows) != int(row["chunk_count"]) or len(section_rows) != int(
            row["section_count"]
        ):
            return None
        entries = [
            CatalogEntry(
                chunk_id=str(chunk_row["chunk_id"]),
                seq=int(chunk_row["seq"]),
                byte_offset=int(chunk_row["byte_offset"]),
                byte_length=int(chunk_row["byte_length"]),
                parent_id=chunk_row["parent_id"],
                element_type=ElementType(str(chunk_row["element_type"])),
                section_id=str(chunk_row["section_id"]),
                page=chunk_row["page"],
            )
            for chunk_row in chunk_rows
        ]
        sections = [_row_to_section(section_row) for section_row in section_rows]
        return DocumentCatalog(
            document_id=document_id,
            fingerprint=fingerprint,
            chunks_path=chunks_path,
            entries=entries,
            sections=sections,
        )

    def _build(self, document_id: str, chunks_path: Path) -> DocumentCatalog:
        raw = chunks_path.read_bytes()
        fingerprint = fingerprint_bytes(raw)
        chunks: list[Chunk] = []
        spans: list[tuple[int, int]] = []
        offset = 0
        for line in raw.splitlines(keepends=True):
            length = len(line)
            if line.strip():
                chunks.append(Chunk.model_validate(json.loads(line)))
                spans.append((offset, length))
            offset += length
        sections, section_ids = build_sections(document_id, chunks)
        entries = [
            CatalogEntry(
                chunk_id=chunk.chunk_id,
                seq=seq,
                byte_offset=span[0],
                byte_length=span[1],
                parent_id=chunk.parent_id,
                element_type=chunk.element_type,
                section_id=section_ids[seq],
                page=chunk.page,
            )
            for seq, (chunk, span) in enumerate(zip(chunks, spans, strict=True))
        ]
        catalog = DocumentCatalog(
            document_id=document_id,
            fingerprint=fingerprint,
            chunks_path=chunks_path,
            entries=entries,
            sections=sections,
        )
        self._persist(catalog)
        return catalog

    def _persist(self, catalog: DocumentCatalog) -> None:
        built_at = datetime.now(timezone.utc).isoformat()
        with self._connect() as connection:
            connection.execute("BEGIN")
            try:
                connection.execute(
                    "DELETE FROM reading_documents WHERE document_id = ?", (catalog.document_id,)
                )
                connection.execute(
                    "DELETE FROM reading_chunks WHERE document_id = ?", (catalog.document_id,)
                )
                connection.execute(
                    "DELETE FROM reading_sections WHERE document_id = ?", (catalog.document_id,)
                )
                connection.execute(
                    """
                    INSERT INTO reading_documents (
                        document_id, fingerprint, chunk_count, section_count,
                        catalog_version, built_at
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        catalog.document_id,
                        catalog.fingerprint,
                        len(catalog.entries),
                        len(catalog.sections),
                        CATALOG_VERSION,
                        built_at,
                    ),
                )
                connection.executemany(
                    """
                    INSERT INTO reading_chunks (
                        document_id, chunk_id, seq, byte_offset, byte_length,
                        parent_id, element_type, section_id, page
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        (
                            catalog.document_id,
                            entry.chunk_id,
                            entry.seq,
                            entry.byte_offset,
                            entry.byte_length,
                            entry.parent_id,
                            entry.element_type.value,
                            entry.section_id,
                            entry.page,
                        )
                        for entry in catalog.entries
                    ],
                )
                connection.executemany(
                    """
                    INSERT INTO reading_sections (
                        document_id, section_id, ordinal, parent_section_id, title, level,
                        heading_path, chunk_seq_from, chunk_seq_to, page_from, page_to,
                        element_counts
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        (
                            catalog.document_id,
                            section.section_id,
                            section.ordinal,
                            section.parent_section_id,
                            section.title,
                            section.level,
                            json.dumps(list(section.heading_path), ensure_ascii=False),
                            section.chunk_seq_from,
                            section.chunk_seq_to,
                            section.page_from,
                            section.page_to,
                            json.dumps(section.element_counts, ensure_ascii=False),
                        )
                        for section in catalog.sections
                    ],
                )
                connection.commit()
            except BaseException:
                connection.rollback()
                raise

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database_path, timeout=30)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA journal_mode = WAL")
        return connection


def _row_to_section(row: sqlite3.Row) -> SectionRecord:
    return SectionRecord(
        section_id=str(row["section_id"]),
        ordinal=int(row["ordinal"]),
        parent_section_id=row["parent_section_id"],
        title=str(row["title"]),
        level=int(row["level"]),
        heading_path=tuple(json.loads(str(row["heading_path"]))),
        chunk_seq_from=int(row["chunk_seq_from"]),
        chunk_seq_to=int(row["chunk_seq_to"]),
        page_from=row["page_from"],
        page_to=row["page_to"],
        element_counts=dict(json.loads(str(row["element_counts"]))),
    )


def fingerprint_of(chunks_path: Path) -> str:
    digest = hashlib.sha256()
    with chunks_path.open("rb") as stream:
        while block := stream.read(1024 * 1024):
            digest.update(block)
    return digest.hexdigest()[:16]
