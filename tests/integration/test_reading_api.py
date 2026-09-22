"""Integration tests for the reading endpoints (evidence, outline, sections)."""

import hashlib
import json
from collections.abc import AsyncIterator
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest

from datasheet_agent.config import Settings
from datasheet_agent.domain import BoundingBox, Chunk, Document, DocumentStatus, ElementType
from datasheet_agent.ingestion.repository import DocumentRepository
from datasheet_agent.main import create_app
from datasheet_agent.reading import ChunkCatalog, ReadingService

DOCUMENT_ID = "doc-reading-test"


@pytest.fixture()
async def reading_env(tmp_path: Path) -> AsyncIterator[dict[str, object]]:
    """One ready document with a rich chunks artifact, served by a real app."""
    database_path = tmp_path / "metadata.sqlite3"
    repository = DocumentRepository(database_path)
    repository.initialize()
    catalog = ChunkCatalog(database_path)
    catalog.initialize()

    chunks_path = tmp_path / "parsed" / "chunks.jsonl"
    chunks_path.parent.mkdir(parents=True, exist_ok=True)
    chunks_path.write_text(_chunks_jsonl(), encoding="utf-8")

    now = datetime.now(timezone.utc)
    document = Document(
        document_id=DOCUMENT_ID,
        sha256="c" * 64,
        source_name="test-datasheet.pdf",
        source_path=tmp_path / "test-datasheet.pdf",
        source_type="application/pdf",
        page_count=4,
        status=DocumentStatus.READY,
        created_at=now,
        updated_at=now,
    )
    repository.create_document(document)
    repository.update_document(DOCUMENT_ID, chunks_path=chunks_path, chunk_count=12)

    app = create_app(
        Settings(_env_file=None, environment="test", mineru_url=None, database_path=database_path)
    )
    # httpx.ASGITransport does not run the FastAPI lifespan, so wire the same
    # service the lifespan would build.
    app.state.reading_service = ReadingService(repository, catalog)

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield {
            "client": client,
            "tmp_path": tmp_path,
            "chunks_path": chunks_path,
            "repository": repository,
        }


def _chunks_jsonl() -> str:
    bbox = BoundingBox(x0=72.0, y0=90.0, x1=300.0, y1=160.0, page_width=595, page_height=842)
    chunks = [
        Chunk(
            chunk_id="chunk-preamble",
            document_id=DOCUMENT_ID,
            element_type=ElementType.PARAGRAPH,
            heading_path=[],
            page=1,
            bbox=bbox,
            text="Revision B preliminary notes before any heading.",
            retrieval_text="Revision B preliminary notes before any heading.",
        ),
        Chunk(
            chunk_id="chunk-overview-h",
            document_id=DOCUMENT_ID,
            element_type=ElementType.HEADING,
            heading_path=["Overview"],
            page=1,
            text="Overview",
            retrieval_text="Overview",
        ),
        Chunk(
            chunk_id="chunk-overview-p",
            document_id=DOCUMENT_ID,
            element_type=ElementType.PARAGRAPH,
            heading_path=["Overview"],
            page=1,
            text="The device is a step-down converter.",
            retrieval_text="Overview\nThe device is a step-down converter.",
        ),
        Chunk(
            chunk_id="chunk-features-h",
            document_id=DOCUMENT_ID,
            element_type=ElementType.HEADING,
            heading_path=["Features"],
            page=1,
            text="Features",
            retrieval_text="Features",
        ),
        Chunk(
            chunk_id="chunk-features-p",
            document_id=DOCUMENT_ID,
            element_type=ElementType.PARAGRAPH,
            heading_path=["Features"],
            page=1,
            text="Wide input voltage range.",
            retrieval_text="Features\nWide input voltage range.",
        ),
        Chunk(
            chunk_id="chunk-desc-h",
            document_id=DOCUMENT_ID,
            element_type=ElementType.HEADING,
            heading_path=["Description"],
            page=2,
            text="Description",
            retrieval_text="Description",
        ),
        Chunk(
            chunk_id="chunk-desc-p",
            document_id=DOCUMENT_ID,
            element_type=ElementType.PARAGRAPH,
            heading_path=["Description"],
            page=2,
            text="Second occurrence section body.",
            retrieval_text="Description\nSecond occurrence section body.",
        ),
        Chunk(
            chunk_id="chunk-features2-h",
            document_id=DOCUMENT_ID,
            element_type=ElementType.HEADING,
            heading_path=["Features"],
            page=2,
            text="Features",
            retrieval_text="Features",
        ),
        Chunk(
            chunk_id="chunk-features2-p",
            document_id=DOCUMENT_ID,
            element_type=ElementType.PARAGRAPH,
            heading_path=["Features"],
            page=2,
            text="Repeated section with the same title.",
            retrieval_text="Features\nRepeated section with the same title.",
        ),
        Chunk(
            chunk_id="chunk-elec-h",
            document_id=DOCUMENT_ID,
            element_type=ElementType.HEADING,
            heading_path=["Electrical Characteristics"],
            page=2,
            text="Electrical Characteristics",
            retrieval_text="Electrical Characteristics",
        ),
        Chunk(
            chunk_id="chunk-elec-r1",
            document_id=DOCUMENT_ID,
            element_type=ElementType.TABLE_ROW,
            heading_path=["Electrical Characteristics"],
            parent_id="section-table-elec",
            table_title="Electrical Characteristics",
            column_headers=["Symbol", "Min", "Typ", "Max", "Unit"],
            row_text="Symbol: VIH | Min: 1.2 | Unit: V",
            footnotes=["Specified over the full temperature range"],
            conditions=["TA = -40C to 125C"],
            page=2,
            bbox=bbox,
            text="Symbol: VIH | Min: 1.2 | Unit: V",
            retrieval_text="Electrical Characteristics\nSymbol: VIH | Min: 1.2 | Unit: V",
        ),
        Chunk(
            chunk_id="chunk-elec-r2",
            document_id=DOCUMENT_ID,
            element_type=ElementType.TABLE_ROW,
            heading_path=["Electrical Characteristics"],
            parent_id="section-table-elec",
            table_title="Electrical Characteristics",
            column_headers=["Symbol", "Min", "Typ", "Max", "Unit"],
            row_text="Symbol: VIL | Max: 0.4 | Unit: V",
            footnotes=["Specified over the full temperature range"],
            page=3,
            text="Symbol: VIL | Max: 0.4 | Unit: V",
            retrieval_text="Electrical Characteristics\nSymbol: VIL | Max: 0.4 | Unit: V",
        ),
        Chunk(
            chunk_id="chunk-elec-p",
            document_id=DOCUMENT_ID,
            element_type=ElementType.PARAGRAPH,
            heading_path=["Electrical Characteristics"],
            page=3,
            text="Values apply to the fixed version.",
            retrieval_text="Electrical Characteristics\nValues apply to the fixed version.",
        ),
        Chunk(
            chunk_id="chunk-figure",
            document_id=DOCUMENT_ID,
            element_type=ElementType.FIGURE,
            heading_path=["Typical Application"],
            page=4,
            text="Figure 1. Typical application schematic",
            retrieval_text="Typical Application\nFigure 1. Typical application schematic",
        ),
    ]
    lines = [json.dumps(chunk.model_dump(mode="json"), ensure_ascii=False) for chunk in chunks]
    return "\n".join(lines) + "\n"


async def test_get_evidence_returns_full_detail(reading_env: dict[str, object]) -> None:
    client: httpx.AsyncClient = reading_env["client"]  # type: ignore[assignment]
    response = await client.get("/v1/evidence/chunk-elec-r1")

    assert response.status_code == 200
    body = response.json()
    assert body["document"]["document_id"] == DOCUMENT_ID
    assert body["document"]["revision"] is None
    assert body["document"]["status"] == "ready"
    evidence = body["evidence"]
    assert evidence["chunk_id"] == "chunk-elec-r1"
    assert evidence["element_type"] == "table_row"
    assert evidence["text"] == "Symbol: VIH | Min: 1.2 | Unit: V"
    assert evidence["conditions"] == ["TA = -40C to 125C"]
    assert evidence["footnotes"] == ["Specified over the full temperature range"]
    assert evidence["page"] == 2
    assert evidence["bbox"]["page_width"] == 595
    assert evidence["section_title"] == "Electrical Characteristics"
    assert evidence["section_id"].startswith("sec-")

    table = evidence["table"]
    assert table is not None
    assert table["table_title"] == "Electrical Characteristics"
    assert table["column_headers"] == ["Symbol", "Min", "Typ", "Max", "Unit"]
    assert table["row_count"] == 2  # cross-page continuation rows merged
    assert table["row_index"] == 0
    assert [row["row_text"] for row in table["rows"]][1].startswith("Symbol: VIL")


async def test_artifact_version_is_real_fingerprint(reading_env: dict[str, object]) -> None:
    client: httpx.AsyncClient = reading_env["client"]  # type: ignore[assignment]
    chunks_path: Path = reading_env["chunks_path"]  # type: ignore[assignment]
    expected = hashlib.sha256(chunks_path.read_bytes()).hexdigest()[:16]

    evidence = await client.get("/v1/evidence/chunk-overview-p")
    outline = await client.get(f"/v1/documents/{DOCUMENT_ID}/outline")

    assert evidence.status_code == 200
    assert evidence.json()["artifact_version"] == expected
    assert outline.status_code == 200
    assert outline.json()["artifact_version"] == expected


async def test_get_evidence_paragraph_has_no_table_context(reading_env: dict[str, object]) -> None:
    client: httpx.AsyncClient = reading_env["client"]  # type: ignore[assignment]
    response = await client.get("/v1/evidence/chunk-overview-p")

    assert response.status_code == 200
    assert response.json()["evidence"]["table"] is None
    assert response.json()["evidence"]["section_title"] == "Overview"


async def test_get_evidence_expected_document_id_mismatch_is_404(
    reading_env: dict[str, object],
) -> None:
    client: httpx.AsyncClient = reading_env["client"]  # type: ignore[assignment]
    response = await client.get(
        "/v1/evidence/chunk-overview-p", params={"expected_document_id": "doc-other"}
    )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


async def test_get_evidence_expected_document_id_match_is_200(
    reading_env: dict[str, object],
) -> None:
    client: httpx.AsyncClient = reading_env["client"]  # type: ignore[assignment]
    response = await client.get(
        "/v1/evidence/chunk-overview-p", params={"expected_document_id": DOCUMENT_ID}
    )

    assert response.status_code == 200


async def test_get_evidence_unknown_chunk_is_404(reading_env: dict[str, object]) -> None:
    client: httpx.AsyncClient = reading_env["client"]  # type: ignore[assignment]
    response = await client.get("/v1/evidence/chunk-missing")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


async def test_get_evidence_without_document_hint_locates_chunk(
    reading_env: dict[str, object],
) -> None:
    client: httpx.AsyncClient = reading_env["client"]  # type: ignore[assignment]
    response = await client.get("/v1/evidence/chunk-figure")

    assert response.status_code == 200
    assert response.json()["evidence"]["element_type"] == "figure"


async def test_get_evidence_unknown_document_is_404(reading_env: dict[str, object]) -> None:
    client: httpx.AsyncClient = reading_env["client"]  # type: ignore[assignment]
    response = await client.get(
        "/v1/evidence/chunk-overview-p", params={"expected_document_id": "doc-unknown"}
    )

    assert response.status_code == 404


async def test_get_evidence_not_ingested_document_is_409(reading_env: dict[str, object]) -> None:
    client: httpx.AsyncClient = reading_env["client"]  # type: ignore[assignment]
    repository: DocumentRepository = reading_env["repository"]  # type: ignore[assignment]
    now = datetime.now(timezone.utc)
    repository.create_document(
        Document(
            document_id="doc-parsing",
            sha256="d" * 64,
            source_name="parsing.pdf",
            source_path=Path("parsing.pdf"),
            source_type="application/pdf",
            status=DocumentStatus.PARSING,
            created_at=now,
            updated_at=now,
        )
    )

    response = await client.get(
        "/v1/evidence/chunk-overview-p", params={"expected_document_id": "doc-parsing"}
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "conflict"
    assert response.json()["error"]["details"]["status"] == "parsing"


async def test_get_evidence_rejects_invalid_table_row_limit(
    reading_env: dict[str, object],
) -> None:
    client: httpx.AsyncClient = reading_env["client"]  # type: ignore[assignment]
    response = await client.get("/v1/evidence/chunk-elec-r1", params={"max_table_rows": 0})

    assert response.status_code == 422


async def test_reading_responses_do_not_leak_server_paths(
    reading_env: dict[str, object],
) -> None:
    client: httpx.AsyncClient = reading_env["client"]  # type: ignore[assignment]
    tmp_path: Path = reading_env["tmp_path"]  # type: ignore[assignment]
    responses = [
        await client.get("/v1/evidence/chunk-elec-r1"),
        await client.get(f"/v1/documents/{DOCUMENT_ID}/outline"),
    ]

    for response in responses:
        assert str(tmp_path) not in response.text
        assert "/home/" not in response.text


def _titles(outline_body: dict) -> list[str]:
    return [section["title"] for section in outline_body["sections"]]


async def test_outline_lists_sections_with_stats(reading_env: dict[str, object]) -> None:
    client: httpx.AsyncClient = reading_env["client"]  # type: ignore[assignment]
    response = await client.get(f"/v1/documents/{DOCUMENT_ID}/outline")

    assert response.status_code == 200
    body = response.json()
    assert body["document_id"] == DOCUMENT_ID
    assert body["revision"] is None
    assert body["section_count"] == 7
    assert _titles(body) == [
        "(preamble)",
        "Overview",
        "Features",
        "Description",
        "Features",
        "Electrical Characteristics",
        "Typical Application",
    ]

    sections = body["sections"]
    # Two same-titled sections stay separate instances.
    assert sections[2]["section_id"] != sections[4]["section_id"]
    # The cross-page section spans pages 2..3.
    elec = sections[5]
    assert elec["page_from"] == 2
    assert elec["page_to"] == 3
    # Heading chunks are carried by the title; only body blocks are counted.
    assert elec["element_counts"] == {
        "text": 1,
        "table": 2,
        "image": 0,
        "code_block": 0,
        "equation": 0,
    }
    assert elec["chunk_count"] == 4
    assert body["truncated"] is False
    assert body["next_cursor"] is None


async def test_outline_paginates_with_cursor(reading_env: dict[str, object]) -> None:
    client: httpx.AsyncClient = reading_env["client"]  # type: ignore[assignment]
    first = await client.get(f"/v1/documents/{DOCUMENT_ID}/outline", params={"limit": 3})

    assert first.status_code == 200
    first_body = first.json()
    assert _titles(first_body) == ["(preamble)", "Overview", "Features"]
    assert first_body["truncated"] is True
    assert first_body["next_cursor"]

    second = await client.get(
        f"/v1/documents/{DOCUMENT_ID}/outline",
        params={"limit": 10, "cursor": first_body["next_cursor"]},
    )
    second_body = second.json()
    assert _titles(second_body) == [
        "Description",
        "Features",
        "Electrical Characteristics",
        "Typical Application",
    ]
    assert second_body["truncated"] is False


async def test_outline_unknown_document_is_404(reading_env: dict[str, object]) -> None:
    client: httpx.AsyncClient = reading_env["client"]  # type: ignore[assignment]
    response = await client.get("/v1/documents/doc-unknown/outline")

    assert response.status_code == 404


async def test_outline_not_ingested_document_is_409(reading_env: dict[str, object]) -> None:
    client: httpx.AsyncClient = reading_env["client"]  # type: ignore[assignment]
    repository: DocumentRepository = reading_env["repository"]  # type: ignore[assignment]
    now = datetime.now(timezone.utc)
    repository.create_document(
        Document(
            document_id="doc-uploaded",
            sha256="e" * 64,
            source_name="uploaded.pdf",
            source_path=Path("uploaded.pdf"),
            source_type="application/pdf",
            status=DocumentStatus.UPLOADED,
            created_at=now,
            updated_at=now,
        )
    )

    response = await client.get("/v1/documents/doc-uploaded/outline")

    assert response.status_code == 409


async def test_outline_rejects_malformed_cursor(reading_env: dict[str, object]) -> None:
    client: httpx.AsyncClient = reading_env["client"]  # type: ignore[assignment]
    response = await client.get(
        f"/v1/documents/{DOCUMENT_ID}/outline", params={"cursor": "not-a-cursor"}
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_request"


async def test_outline_cursor_from_other_document_is_422(reading_env: dict[str, object]) -> None:
    client: httpx.AsyncClient = reading_env["client"]  # type: ignore[assignment]
    repository: DocumentRepository = reading_env["repository"]  # type: ignore[assignment]
    chunks_path: Path = reading_env["chunks_path"]  # type: ignore[assignment]
    now = datetime.now(timezone.utc)
    repository.create_document(
        Document(
            document_id="doc-other",
            sha256="f" * 64,
            source_name="other.pdf",
            source_path=Path("other.pdf"),
            source_type="application/pdf",
            status=DocumentStatus.READY,
            created_at=now,
            updated_at=now,
        )
    )
    repository.update_document("doc-other", chunks_path=chunks_path, chunk_count=1)

    first = await client.get(f"/v1/documents/{DOCUMENT_ID}/outline", params={"limit": 1})
    cursor = first.json()["next_cursor"]

    response = await client.get("/v1/documents/doc-other/outline", params={"cursor": cursor})

    assert response.status_code == 422


async def test_outline_stale_cursor_is_409(reading_env: dict[str, object]) -> None:
    client: httpx.AsyncClient = reading_env["client"]  # type: ignore[assignment]
    chunks_path: Path = reading_env["chunks_path"]  # type: ignore[assignment]
    first = await client.get(f"/v1/documents/{DOCUMENT_ID}/outline", params={"limit": 1})
    cursor = first.json()["next_cursor"]

    # Regenerating the artifact changes its fingerprint and invalidates cursors.
    with chunks_path.open("a", encoding="utf-8") as stream:
        stream.write(
            json.dumps(
                Chunk(
                    chunk_id="chunk-appended",
                    document_id=DOCUMENT_ID,
                    element_type=ElementType.PARAGRAPH,
                    heading_path=["Appendix"],
                    page=5,
                    text="Appended after the cursor was issued.",
                    retrieval_text="Appendix\nAppended after the cursor was issued.",
                ).model_dump(mode="json"),
                ensure_ascii=False,
            )
            + "\n"
        )

    response = await client.get(f"/v1/documents/{DOCUMENT_ID}/outline", params={"cursor": cursor})

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "conflict"


async def _outline_sections(client: httpx.AsyncClient) -> dict[str, str]:
    body = (await client.get(f"/v1/documents/{DOCUMENT_ID}/outline")).json()
    return {section["title"]: section["section_id"] for section in body["sections"]}


async def test_read_sections_returns_ordered_blocks(reading_env: dict[str, object]) -> None:
    client: httpx.AsyncClient = reading_env["client"]  # type: ignore[assignment]
    section_ids = await _outline_sections(client)

    response = await client.post(
        f"/v1/documents/{DOCUMENT_ID}/sections:read",
        json={"section_ids": [section_ids["Overview"], section_ids["Electrical Characteristics"]]},
    )

    assert response.status_code == 200
    body = response.json()
    blocks = body["blocks"]
    # Heading chunks are not returned; the section title already carries them.
    assert [block["content"] for block in blocks] == [
        "The device is a step-down converter.",
        "Symbol: VIH | Min: 1.2 | Unit: V",
        "Symbol: VIL | Max: 0.4 | Unit: V",
        "Values apply to the fixed version.",
    ]
    assert [block["sequence"] for block in blocks] == sorted(block["sequence"] for block in blocks)
    assert [block["element_type"] for block in blocks] == ["text", "table", "table", "text"]
    assert blocks[1]["row_index"] == 0
    assert blocks[1]["row_count"] == 2
    assert blocks[1]["column_headers"] == ["Symbol", "Min", "Typ", "Max", "Unit"]
    assert blocks[1]["section_title"] == "Electrical Characteristics"
    assert body["truncated"] is False


async def test_read_sections_filters_element_types(reading_env: dict[str, object]) -> None:
    client: httpx.AsyncClient = reading_env["client"]  # type: ignore[assignment]
    section_ids = await _outline_sections(client)

    response = await client.post(
        f"/v1/documents/{DOCUMENT_ID}/sections:read",
        json={
            "section_ids": [section_ids["Electrical Characteristics"]],
            "element_types": ["table"],
        },
    )

    assert response.status_code == 200
    blocks = response.json()["blocks"]
    assert all(block["element_type"] == "table" for block in blocks)
    assert len(blocks) == 2


async def test_read_sections_rejects_unknown_element_type(
    reading_env: dict[str, object],
) -> None:
    client: httpx.AsyncClient = reading_env["client"]  # type: ignore[assignment]
    section_ids = await _outline_sections(client)

    response = await client.post(
        f"/v1/documents/{DOCUMENT_ID}/sections:read",
        json={
            "section_ids": [section_ids["Overview"]],
            "element_types": ["spreadsheet"],
        },
    )

    assert response.status_code == 422


async def test_read_sections_paginates_without_loss_or_duplicates(
    reading_env: dict[str, object],
) -> None:
    client: httpx.AsyncClient = reading_env["client"]  # type: ignore[assignment]
    section_ids = await _outline_sections(client)
    target = [section_ids["Overview"], section_ids["Electrical Characteristics"]]

    collected: list[str] = []
    cursor = None
    for _ in range(10):
        body: dict | None = None
        response = await client.post(
            f"/v1/documents/{DOCUMENT_ID}/sections:read",
            json={"section_ids": target, "limit": 2, "cursor": cursor},
        )
        assert response.status_code == 200
        body = response.json()
        collected.extend(block["chunk_id"] for block in body["blocks"])
        cursor = body["next_cursor"]
        if not body["truncated"]:
            break

    assert collected == [
        "chunk-overview-p",
        "chunk-elec-r1",
        "chunk-elec-r2",
        "chunk-elec-p",
    ]
    assert cursor is None


async def test_read_sections_cursor_rejects_changed_query(
    reading_env: dict[str, object],
) -> None:
    client: httpx.AsyncClient = reading_env["client"]  # type: ignore[assignment]
    section_ids = await _outline_sections(client)
    # Electrical Characteristics has four blocks, so a limit of one yields a
    # real pagination cursor.
    first = await client.post(
        f"/v1/documents/{DOCUMENT_ID}/sections:read",
        json={"section_ids": [section_ids["Electrical Characteristics"]], "limit": 1},
    )
    cursor = first.json()["next_cursor"]
    assert cursor

    changed = await client.post(
        f"/v1/documents/{DOCUMENT_ID}/sections:read",
        json={
            "section_ids": [
                section_ids["Electrical Characteristics"],
                section_ids["Description"],
            ],
            "limit": 1,
            "cursor": cursor,
        },
    )
    assert changed.status_code == 409

    filtered = await client.post(
        f"/v1/documents/{DOCUMENT_ID}/sections:read",
        json={
            "section_ids": [section_ids["Electrical Characteristics"]],
            "element_types": ["table"],
            "limit": 1,
            "cursor": cursor,
        },
    )
    assert filtered.status_code == 409


async def test_read_sections_unknown_section_is_404(reading_env: dict[str, object]) -> None:
    client: httpx.AsyncClient = reading_env["client"]  # type: ignore[assignment]

    response = await client.post(
        f"/v1/documents/{DOCUMENT_ID}/sections:read",
        json={"section_ids": ["sec-does-not-exist"]},
    )

    assert response.status_code == 404
    assert response.json()["error"]["details"]["unknown_section_ids"] == ["sec-does-not-exist"]


async def test_read_sections_rejects_invalid_requests(reading_env: dict[str, object]) -> None:
    client: httpx.AsyncClient = reading_env["client"]  # type: ignore[assignment]
    section_ids = await _outline_sections(client)

    empty = await client.post(f"/v1/documents/{DOCUMENT_ID}/sections:read", json={})
    assert empty.status_code == 422

    duplicated = await client.post(
        f"/v1/documents/{DOCUMENT_ID}/sections:read",
        json={"section_ids": [section_ids["Overview"], section_ids["Overview"]]},
    )
    assert duplicated.status_code == 422

    too_many = await client.post(
        f"/v1/documents/{DOCUMENT_ID}/sections:read",
        json={"section_ids": [f"sec-{index}" for index in range(21)]},
    )
    assert too_many.status_code == 422


async def test_read_sections_serves_preamble_section(reading_env: dict[str, object]) -> None:
    client: httpx.AsyncClient = reading_env["client"]  # type: ignore[assignment]
    section_ids = await _outline_sections(client)

    response = await client.post(
        f"/v1/documents/{DOCUMENT_ID}/sections:read",
        json={"section_ids": [section_ids["(preamble)"]]},
    )

    assert response.status_code == 200
    blocks = response.json()["blocks"]
    assert [block["content"] for block in blocks] == [
        "Revision B preliminary notes before any heading."
    ]
