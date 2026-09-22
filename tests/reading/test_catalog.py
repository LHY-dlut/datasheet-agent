"""Section-tree and catalog persistence tests for the reading services."""

import json
import sqlite3
import threading
from pathlib import Path

import pytest

from datasheet_agent.domain import Chunk, DocumentStatus, ElementType
from datasheet_agent.ingestion.repository import DocumentRepository
from datasheet_agent.reading import catalog as reading_catalog_module
from datasheet_agent.reading.catalog import (
    CATALOG_VERSION,
    PREAMBLE_TITLE,
    ChunkCatalog,
    build_sections,
    countable_block_kind,
    fingerprint_of,
)


def _chunk(
    chunk_id: str,
    element_type: ElementType,
    heading_path: list[str],
    *,
    page: int | None = None,
    text: str | None = None,
) -> Chunk:
    body = text or f"content of {chunk_id}"
    return Chunk(
        chunk_id=chunk_id,
        document_id="doc-1",
        element_type=element_type,
        heading_path=heading_path,
        page=page,
        text=body,
        retrieval_text=body,
    )


def test_same_titled_sections_stay_separate() -> None:
    chunks = [
        _chunk("h1", ElementType.HEADING, ["Features"]),
        _chunk("p1", ElementType.PARAGRAPH, ["Features"]),
        _chunk("h2", ElementType.HEADING, ["Description"]),
        _chunk("p2", ElementType.PARAGRAPH, ["Description"]),
        _chunk("h3", ElementType.HEADING, ["Features"]),
        _chunk("p3", ElementType.PARAGRAPH, ["Features"]),
    ]

    sections, section_ids = build_sections("doc-1", chunks)

    assert [section.title for section in sections] == [
        "Features",
        "Description",
        "Features",
    ]
    assert len(set(section_ids)) == 3
    assert sections[0].section_id != sections[2].section_id
    assert sections[0].chunk_seq_to == 1
    assert sections[1].chunk_seq_from == 2


def test_cross_page_section_merges_into_one_record() -> None:
    chunks = [
        _chunk("h1", ElementType.HEADING, ["Electrical Characteristics"], page=2),
        _chunk("p1", ElementType.PARAGRAPH, ["Electrical Characteristics"], page=2),
        _chunk("p2", ElementType.PARAGRAPH, ["Electrical Characteristics"], page=3),
        _chunk("r1", ElementType.TABLE_ROW, ["Electrical Characteristics"], page=3),
    ]

    sections, _ = build_sections("doc-1", chunks)

    assert len(sections) == 1
    assert sections[0].page_from == 2
    assert sections[0].page_to == 3


def test_preamble_groups_leading_unheaded_content() -> None:
    chunks = [
        _chunk("p0", ElementType.PARAGRAPH, []),
        _chunk("h1", ElementType.HEADING, ["Overview"]),
        _chunk("p1", ElementType.PARAGRAPH, ["Overview"]),
    ]

    sections, _ = build_sections("doc-1", chunks)

    assert sections[0].title == PREAMBLE_TITLE
    assert sections[0].level == 1
    assert sections[0].parent_section_id is None
    assert sections[1].parent_section_id is None


def test_parent_link_follows_heading_path() -> None:
    chunks = [
        _chunk("h1", ElementType.HEADING, ["Absolute Maximum"]),
        _chunk("h2", ElementType.HEADING, ["Absolute Maximum", "Supply"]),
        _chunk("p1", ElementType.PARAGRAPH, ["Absolute Maximum", "Supply"]),
        _chunk("h3", ElementType.HEADING, ["Thermal"]),
        _chunk("p2", ElementType.PARAGRAPH, ["Thermal"]),
    ]

    sections, _ = build_sections("doc-1", chunks)

    top = sections[0]
    nested = sections[1]
    sibling = sections[2]
    assert nested.parent_section_id == top.section_id
    assert nested.level == 2
    assert sibling.parent_section_id is None


def test_heading_chunks_are_not_counted_as_blocks() -> None:
    chunks = [
        _chunk("h1", ElementType.HEADING, ["Pin Functions"]),
        _chunk("p1", ElementType.PARAGRAPH, ["Pin Functions"]),
        _chunk("l1", ElementType.LIST, ["Pin Functions"]),
        _chunk("r1", ElementType.TABLE_ROW, ["Pin Functions"]),
        _chunk("f1", ElementType.FIGURE, ["Pin Functions"]),
    ]

    sections, _ = build_sections("doc-1", chunks)

    assert sections[0].element_counts["text"] == 2
    assert sections[0].element_counts["table"] == 1
    assert sections[0].element_counts["image"] == 1
    assert countable_block_kind(ElementType.HEADING) is None


def test_section_ids_stay_stable_when_a_different_section_is_inserted() -> None:
    original = [
        _chunk("h1", ElementType.HEADING, ["Features"]),
        _chunk("p1", ElementType.PARAGRAPH, ["Features"]),
        _chunk("h2", ElementType.HEADING, ["Description"]),
        _chunk("p2", ElementType.PARAGRAPH, ["Description"]),
    ]
    extended = [
        _chunk("h0", ElementType.HEADING, ["Introduction"]),
        _chunk("p0", ElementType.PARAGRAPH, ["Introduction"]),
        *original,
    ]

    original_ids = {
        section.heading_path: section.section_id for section in build_sections("doc-1", original)[0]
    }
    extended_ids = {
        section.heading_path: section.section_id for section in build_sections("doc-1", extended)[0]
    }

    # Inserting a differently-titled section shifts ordinals but must not
    # change the ids of the sections that already existed.
    assert extended_ids[("Features",)] == original_ids[("Features",)]
    assert extended_ids[("Description",)] == original_ids[("Description",)]


def test_repeated_heading_paths_keep_distinct_stable_ids() -> None:
    original = [
        _chunk("h1", ElementType.HEADING, ["Features"]),
        _chunk("p1", ElementType.PARAGRAPH, ["Features"]),
        _chunk("h2", ElementType.HEADING, ["Description"]),
        _chunk("p2", ElementType.PARAGRAPH, ["Description"]),
        _chunk("h3", ElementType.HEADING, ["Features"]),
        _chunk("p3", ElementType.PARAGRAPH, ["Features"]),
    ]
    extended = [
        _chunk("h0", ElementType.HEADING, ["Overview"]),
        _chunk("p0", ElementType.PARAGRAPH, ["Overview"]),
        *original,
    ]

    original_sections = build_sections("doc-1", original)[0]
    extended_sections = build_sections("doc-1", extended)[0]
    original_features = [
        section.section_id for section in original_sections if section.heading_path == ("Features",)
    ]
    extended_features = [
        section.section_id for section in extended_sections if section.heading_path == ("Features",)
    ]

    # Repeated paths stay distinguishable, each occurrence keeps its own id,
    # and the insertion of a different path does not renumber them.
    assert len(set(original_features)) == 2
    assert extended_features == original_features
    assert original_sections[0].ordinal == 0
    assert extended_sections[1].ordinal == 1
    assert extended_sections[1].section_id == original_sections[0].section_id


def test_catalog_rebuilds_when_artifact_changes(tmp_path: Path) -> None:
    database_path = tmp_path / "metadata.sqlite3"
    chunks_path = tmp_path / "chunks.jsonl"
    DocumentRepository(database_path).initialize()
    catalog_repo = ChunkCatalog(database_path)
    catalog_repo.initialize()

    first = [
        _chunk("p1", ElementType.PARAGRAPH, ["Overview"], page=1),
        _chunk("h1", ElementType.HEADING, ["Features"], page=1),
        _chunk("p2", ElementType.PARAGRAPH, ["Features"], page=1),
    ]
    _write_chunks(chunks_path, first)
    catalog = catalog_repo.load("doc-1", chunks_path)

    assert catalog.fingerprint == fingerprint_of(chunks_path)
    assert [section.title for section in catalog.sections] == ["Overview", "Features"]
    assert catalog.read_chunk(catalog.chunk_by_id["p2"]).text == "content of p2"

    # Same artifact: served again from the in-memory cache with identical results.
    reloaded = catalog_repo.load("doc-1", chunks_path)
    assert reloaded is catalog
    assert [section.section_id for section in reloaded.sections] == [
        section.section_id for section in catalog.sections
    ]

    _write_chunks(chunks_path, first[:1])
    rebuilt = catalog_repo.load("doc-1", chunks_path)
    assert rebuilt.fingerprint != catalog.fingerprint
    assert len(rebuilt.sections) == 1
    assert "p2" not in rebuilt.chunk_by_id


def _write_chunks(path: Path, chunks: list[Chunk]) -> None:
    with path.open("w", encoding="utf-8") as stream:
        for chunk in chunks:
            stream.write(json.dumps(chunk.model_dump(mode="json"), ensure_ascii=False))
            stream.write("\n")


def test_load_serves_cache_without_rescanning_unchanged_artifact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database_path = tmp_path / "metadata.sqlite3"
    chunks_path = tmp_path / "chunks.jsonl"
    DocumentRepository(database_path).initialize()
    catalog_repo = ChunkCatalog(database_path)
    catalog_repo.initialize()
    _write_chunks(
        chunks_path,
        [
            _chunk("h1", ElementType.HEADING, ["Overview"], page=1),
            _chunk("p1", ElementType.PARAGRAPH, ["Overview"], page=1),
        ],
    )
    first = catalog_repo.load("doc-1", chunks_path)

    # With the artifact untouched, repeat loads must not hash the file
    # (fingerprint_of), query SQLite (_select), or scan the artifact (_build).
    calls = {"fingerprint_of": 0, "select": 0, "build": 0}
    real_fingerprint_of = reading_catalog_module.fingerprint_of

    def counting_fingerprint_of(path: Path) -> str:
        calls["fingerprint_of"] += 1
        return real_fingerprint_of(path)

    def counting_select(document_id: str, path: Path, fingerprint: str) -> object:
        calls["select"] += 1
        return ChunkCatalog._select(catalog_repo, document_id, path, fingerprint)

    def counting_build(document_id: str, path: Path) -> object:
        calls["build"] += 1
        return ChunkCatalog._build(catalog_repo, document_id, path)

    monkeypatch.setattr(reading_catalog_module, "fingerprint_of", counting_fingerprint_of)
    monkeypatch.setattr(catalog_repo, "_select", counting_select)
    monkeypatch.setattr(catalog_repo, "_build", counting_build)

    second = catalog_repo.load("doc-1", chunks_path)
    third = catalog_repo.load("doc-1", chunks_path)

    assert second is first
    assert third is first
    assert calls == {"fingerprint_of": 0, "select": 0, "build": 0}


def test_load_rebuilds_and_updates_fingerprint_when_artifact_changes(
    tmp_path: Path,
) -> None:
    database_path = tmp_path / "metadata.sqlite3"
    chunks_path = tmp_path / "chunks.jsonl"
    DocumentRepository(database_path).initialize()
    catalog_repo = ChunkCatalog(database_path)
    catalog_repo.initialize()
    _write_chunks(
        chunks_path,
        [
            _chunk("h1", ElementType.HEADING, ["Overview"], page=1),
            _chunk("p1", ElementType.PARAGRAPH, ["Overview"], page=1),
        ],
    )
    first = catalog_repo.load("doc-1", chunks_path)
    first_fingerprint = first.fingerprint

    _write_chunks(
        chunks_path,
        [
            _chunk("h9", ElementType.HEADING, ["Pin Functions"], page=2),
            _chunk("p9", ElementType.PARAGRAPH, ["Pin Functions"], page=2),
            _chunk("r9", ElementType.TABLE_ROW, ["Pin Functions"], page=2),
        ],
    )
    rebuilt = catalog_repo.load("doc-1", chunks_path)

    assert rebuilt is not first
    assert rebuilt.fingerprint != first_fingerprint
    assert rebuilt.fingerprint == fingerprint_of(chunks_path)
    assert "p9" in rebuilt.chunk_by_id
    assert "p1" not in rebuilt.chunk_by_id
    # The rebuilt catalog itself is cached for subsequent unchanged loads.
    assert catalog_repo.load("doc-1", chunks_path) is rebuilt


def test_concurrent_first_load_builds_catalog_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database_path = tmp_path / "metadata.sqlite3"
    chunks_path = tmp_path / "chunks.jsonl"
    DocumentRepository(database_path).initialize()
    catalog_repo = ChunkCatalog(database_path)
    catalog_repo.initialize()
    _write_chunks(
        chunks_path,
        [
            _chunk("h1", ElementType.HEADING, ["Overview"], page=1),
            _chunk("p1", ElementType.PARAGRAPH, ["Overview"], page=1),
        ],
    )

    build_count = 0
    real_build = ChunkCatalog._build
    lock = threading.Lock()

    def counting_build(self: ChunkCatalog, document_id: str, path: Path) -> object:
        nonlocal build_count
        with lock:
            build_count += 1
        return real_build(self, document_id, path)

    monkeypatch.setattr(ChunkCatalog, "_build", counting_build)

    workers = 8
    barrier = threading.Barrier(workers)
    results: list[object] = []
    results_lock = threading.Lock()

    def worker() -> None:
        barrier.wait()
        catalog = catalog_repo.load("doc-1", chunks_path)
        with results_lock:
            results.append(catalog)

    threads = [threading.Thread(target=worker) for _ in range(workers)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    # The double-check under the per-document lock keeps concurrent first
    # loads down to a single build, and every worker sees the same catalog.
    assert build_count == 1
    assert all(result is results[0] for result in results)
    assert results[0] is not None


def test_resolve_document_id_supports_aliases(tmp_path: Path) -> None:
    from datetime import datetime, timezone

    from datasheet_agent.domain import Document

    database_path = tmp_path / "metadata.sqlite3"
    repository = DocumentRepository(database_path)
    repository.initialize()
    catalog_repo = ChunkCatalog(database_path)
    catalog_repo.initialize()

    now = datetime.now(timezone.utc)
    document = Document(
        document_id="doc-real",
        sha256="b" * 64,
        source_name="real.pdf",
        source_path=tmp_path / "real.pdf",
        source_type="application/pdf",
        status=DocumentStatus.READY,
        created_at=now,
        updated_at=now,
    )
    repository.create_document(document)
    repository.create_alias("legacy:same-file", "doc-real")

    assert catalog_repo.resolve_document_id("doc-real") == "doc-real"
    assert catalog_repo.resolve_document_id("legacy:same-file") == "doc-real"
    assert catalog_repo.resolve_document_id("doc-missing") is None


def test_stale_catalog_version_rows_are_rebuilt(tmp_path: Path) -> None:
    database_path = tmp_path / "metadata.sqlite3"
    chunks_path = tmp_path / "chunks.jsonl"
    DocumentRepository(database_path).initialize()
    catalog_repo = ChunkCatalog(database_path)
    catalog_repo.initialize()

    _write_chunks(
        chunks_path,
        [
            _chunk("h1", ElementType.HEADING, ["Overview"], page=1),
            _chunk("p1", ElementType.PARAGRAPH, ["Overview"], page=1),
        ],
    )
    catalog = catalog_repo.load("doc-1", chunks_path)
    expected_ids = [section.section_id for section in catalog.sections]

    # Rows persisted by an older catalog version: version reset and the
    # stored section ids corrupted; neither may be served as-is. A fresh
    # instance simulates a process restart: its in-memory cache is empty, so
    # the persisted rows are re-validated against the artifact.
    with sqlite3.connect(database_path) as connection:
        connection.execute("UPDATE reading_documents SET catalog_version = 0")
        connection.execute("UPDATE reading_sections SET section_id = 'sec-stale'")

    restarted = ChunkCatalog(database_path)
    reloaded = restarted.load("doc-1", chunks_path)

    assert [section.section_id for section in reloaded.sections] == expected_ids
    with sqlite3.connect(database_path) as connection:
        version = connection.execute(
            "SELECT catalog_version FROM reading_documents WHERE document_id = 'doc-1'"
        ).fetchone()[0]
    assert version == CATALOG_VERSION


def test_initialize_adds_version_column_to_legacy_database(tmp_path: Path) -> None:
    database_path = tmp_path / "metadata.sqlite3"
    chunks_path = tmp_path / "chunks.jsonl"
    DocumentRepository(database_path).initialize()
    _write_chunks(
        chunks_path,
        [
            _chunk("h1", ElementType.HEADING, ["Overview"], page=1),
            _chunk("p1", ElementType.PARAGRAPH, ["Overview"], page=1),
        ],
    )

    # A database written before catalog versioning: the column does not exist
    # and a row claims the current artifact fingerprint.
    with sqlite3.connect(database_path) as connection:
        connection.execute(
            """
            CREATE TABLE reading_documents (
                document_id TEXT PRIMARY KEY,
                fingerprint TEXT NOT NULL,
                chunk_count INTEGER NOT NULL,
                section_count INTEGER NOT NULL,
                built_at TEXT NOT NULL
            )
            """
        )
        connection.execute(
            "INSERT INTO reading_documents VALUES ('doc-1', ?, 99, 99, '2026-01-01')",
            (fingerprint_of(chunks_path),),
        )

    catalog_repo = ChunkCatalog(database_path)
    catalog_repo.initialize()

    # The migration backfills 0, marking the legacy row as stale.
    with sqlite3.connect(database_path) as connection:
        columns = {
            str(row[1]) for row in connection.execute("PRAGMA table_info(reading_documents)")
        }
        version = connection.execute(
            "SELECT catalog_version FROM reading_documents WHERE document_id = 'doc-1'"
        ).fetchone()[0]
    assert "catalog_version" in columns
    assert version == 0

    catalog = catalog_repo.load("doc-1", chunks_path)

    assert [section.title for section in catalog.sections] == ["Overview"]
    assert "p1" in catalog.chunk_by_id
    with sqlite3.connect(database_path) as connection:
        version = connection.execute(
            "SELECT catalog_version FROM reading_documents WHERE document_id = 'doc-1'"
        ).fetchone()[0]
    assert version == CATALOG_VERSION
