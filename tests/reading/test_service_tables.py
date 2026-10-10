"""Table-ownership tests for evidence table context and section row numbers."""

import json
from datetime import datetime, timezone
from pathlib import Path

from datasheet_agent.domain import Chunk, Document, DocumentStatus, ElementType
from datasheet_agent.ingestion.repository import DocumentRepository
from datasheet_agent.reading.catalog import ChunkCatalog
from datasheet_agent.reading.service import ReadingService

DOCUMENT_ID = "doc-table-test"


def _table_row(
    chunk_id: str,
    *,
    page: int,
    parent_id: str,
    table_title: str | None,
    column_headers: list[str],
) -> Chunk:
    body = f"row content of {chunk_id}"
    return Chunk(
        chunk_id=chunk_id,
        document_id=DOCUMENT_ID,
        parent_id=parent_id,
        element_type=ElementType.TABLE_ROW,
        heading_path=["Electrical Characteristics"],
        table_title=table_title,
        column_headers=column_headers,
        row_text=body,
        page=page,
        text=body,
        retrieval_text=body,
    )


def _build_service(tmp_path: Path, rows: list[Chunk], database) -> ReadingService:
    repository = DocumentRepository(database)
    repository.initialize()
    catalog = ChunkCatalog(database)
    catalog.initialize()

    chunks_path = tmp_path / "parsed" / "chunks.jsonl"
    chunks_path.parent.mkdir(parents=True, exist_ok=True)
    with chunks_path.open("w", encoding="utf-8") as stream:
        for chunk in rows:
            stream.write(json.dumps(chunk.model_dump(mode="json"), ensure_ascii=False))
            stream.write("\n")

    now = datetime.now(timezone.utc)
    repository.create_document(
        Document(
            document_id=DOCUMENT_ID,
            sha256="a" * 64,
            source_name="tables.pdf",
            source_path=tmp_path / "tables.pdf",
            source_type="application/pdf",
            status=DocumentStatus.READY,
            created_at=now,
            updated_at=now,
        )
    )
    repository.update_document(DOCUMENT_ID, chunks_path=chunks_path, chunk_count=len(rows))
    return ReadingService(repository, catalog)


def test_adjacent_different_tables_stay_separate(tmp_path: Path, database) -> None:
    # Two tables back to back in the same section and page: they share the
    # section-scoped parent_id and even the column headers, so only the
    # differing titles keep them apart.
    rows = [
        _table_row(
            "a1",
            page=2,
            parent_id="section-elec-p2",
            table_title="DC Characteristics",
            column_headers=["Symbol", "Min", "Max", "Unit"],
        ),
        _table_row(
            "a2",
            page=2,
            parent_id="section-elec-p2",
            table_title="DC Characteristics",
            column_headers=["Symbol", "Min", "Max", "Unit"],
        ),
        _table_row(
            "b1",
            page=2,
            parent_id="section-elec-p2",
            table_title="AC Characteristics",
            column_headers=["Symbol", "Min", "Max", "Unit"],
        ),
        _table_row(
            "b2",
            page=2,
            parent_id="section-elec-p2",
            table_title="AC Characteristics",
            column_headers=["Symbol", "Min", "Max", "Unit"],
        ),
    ]
    service = _build_service(tmp_path, rows, database)

    table_a = service.get_evidence("a2", expected_document_id=DOCUMENT_ID).table
    assert table_a is not None
    assert table_a.table_title == "DC Characteristics"
    assert table_a.row_count == 2
    assert table_a.row_index == 1
    assert [row.chunk_id for row in table_a.rows] == ["a1", "a2"]

    table_b = service.get_evidence("b1", expected_document_id=DOCUMENT_ID).table
    assert table_b is not None
    assert table_b.table_title == "AC Characteristics"
    assert table_b.row_count == 2
    assert table_b.row_index == 0
    assert [row.chunk_id for row in table_b.rows] == ["b1", "b2"]

    # Section reads report row numbers per table, not per unbroken row run.
    section_id = service.get_outline(DOCUMENT_ID).sections[0].section_id
    page = service.read_sections(DOCUMENT_ID, section_ids=[section_id])
    assert [block.row_index for block in page.blocks] == [0, 1, 0, 1]
    assert [block.row_count for block in page.blocks] == [2, 2, 2, 2]


def test_same_table_continuing_across_pages_merges(tmp_path: Path, database) -> None:
    # One table split over two pages: the page-scoped parent_id differs, but
    # heading path, title, and column headers all match.
    rows = [
        _table_row(
            "c1",
            page=2,
            parent_id="section-elec-p2",
            table_title="Electrical Characteristics",
            column_headers=["Symbol", "Min", "Typ", "Max", "Unit"],
        ),
        _table_row(
            "c2",
            page=3,
            parent_id="section-elec-p3",
            table_title="Electrical Characteristics",
            column_headers=["Symbol", "Min", "Typ", "Max", "Unit"],
        ),
        _table_row(
            "c3",
            page=3,
            parent_id="section-elec-p3",
            table_title="Electrical Characteristics",
            column_headers=["Symbol", "Min", "Typ", "Max", "Unit"],
        ),
    ]
    service = _build_service(tmp_path, rows, database)

    for chunk_id, expected_index in (("c1", 0), ("c2", 1), ("c3", 2)):
        table = service.get_evidence(chunk_id, expected_document_id=DOCUMENT_ID).table
        assert table is not None
        assert table.row_count == 3
        assert table.row_index == expected_index
    merged = service.get_evidence("c1", expected_document_id=DOCUMENT_ID).table
    assert merged is not None
    assert [row.page for row in merged.rows] == [2, 3, 3]

    section_id = service.get_outline(DOCUMENT_ID).sections[0].section_id
    page = service.read_sections(DOCUMENT_ID, section_ids=[section_id])
    assert [block.row_index for block in page.blocks] == [0, 1, 2]
    assert [block.row_count for block in page.blocks] == [3, 3, 3]


def test_untitled_rows_never_merge_across_parents(tmp_path: Path, database) -> None:
    # Rows without any table signature carry no positive evidence of a shared
    # table, so a parent change (page turn) must not merge them.
    rows = [
        _table_row(
            "d1",
            page=2,
            parent_id="section-elec-p2",
            table_title=None,
            column_headers=[],
        ),
        _table_row(
            "d2",
            page=3,
            parent_id="section-elec-p3",
            table_title=None,
            column_headers=[],
        ),
    ]
    service = _build_service(tmp_path, rows, database)

    for chunk_id in ("d1", "d2"):
        table = service.get_evidence(chunk_id, expected_document_id=DOCUMENT_ID).table
        assert table is not None
        assert table.row_count == 1
        assert table.row_index == 0
