import json
from datetime import datetime, timezone
from pathlib import Path

from datasheet_agent.domain import Document, DocumentStatus, ElementType
from datasheet_agent.normalization import DatasheetNormalizer


def _document(tmp_path: Path, **paths: Path | None) -> Document:
    return Document(
        document_id="doc-test",
        sha256="a" * 64,
        source_name="manual.pdf",
        source_path=tmp_path / "manual.pdf",
        source_type="pdf",
        status=DocumentStatus.PARSED,
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
        **paths,
    )


def test_normalizes_mineru_table_with_evidence_context_and_stable_ids(tmp_path: Path) -> None:
    content_path = tmp_path / "content_list.json"
    middle_path = tmp_path / "middle.json"
    content_path.write_text(
        json.dumps(
            [
                {
                    "type": "text",
                    "text": "Datasheet footer",
                    "bbox": [10, 950, 250, 970],
                    "page_idx": 0,
                },
                {
                    "type": "text",
                    "text": "Electrical characteristics",
                    "text_level": 2,
                    "bbox": [100, 100, 600, 130],
                    "page_idx": 0,
                },
                {
                    "type": "table",
                    "table_caption": ["Timing limits"],
                    "table_footnote": ["Applies at 25 C"],
                    "table_body": (
                        "<table><tr><td>Mode</td><td>Time</td></tr>"
                        "<tr><td>Continuous</td><td>1085 us</td></tr></table>"
                    ),
                    "bbox": [100, 200, 900, 400],
                    "page_idx": 0,
                },
                {
                    "type": "text",
                    "text": "Datasheet footer",
                    "bbox": [10, 950, 250, 970],
                    "page_idx": 1,
                },
            ]
        ),
        encoding="utf-8",
    )
    middle_path.write_text(
        json.dumps(
            {
                "pdf_info": [
                    {"page_idx": 0, "page_size": [612, 792]},
                    {"page_idx": 1, "page_size": [612, 792]},
                ]
            }
        ),
        encoding="utf-8",
    )
    document = _document(tmp_path, content_list_path=content_path, middle_json_path=middle_path)
    normalizer = DatasheetNormalizer()

    first = normalizer.normalize(document)
    second = normalizer.normalize(document)

    assert [chunk.chunk_id for chunk in first.chunks] == [chunk.chunk_id for chunk in second.chunks]
    assert len(first.chunks) == 2
    assert first.chunks[0].element_type is ElementType.HEADING
    chunk = first.chunks[1]
    assert chunk.element_type is ElementType.TABLE_ROW
    assert chunk.heading_path == ["Electrical characteristics"]
    assert chunk.table_title == "Timing limits"
    assert chunk.column_headers == ["Mode", "Time"]
    assert chunk.row_text == "Mode: Continuous | Time: 1085 us"
    assert chunk.footnotes == ["Applies at 25 C"]
    assert "Columns: Mode | Time" in chunk.retrieval_text
    assert chunk.bbox is not None
    assert chunk.bbox.x0 == 61.2
    assert chunk.bbox.y1 == 316.8
    assert first.nodes[1].node_id == chunk.chunk_id
    assert first.nodes[1].metadata["document_id"] == "doc-test"


def test_markdown_fallback_and_jsonl_artifact(tmp_path: Path) -> None:
    markdown_path = tmp_path / "document.md"
    markdown_path.write_text(
        (
            "# Device\n\n## Electrical\n\nThe bus conversion time is 1085 us.\n\n"
            "The shunt conversion time is 1085 us.\n"
        ),
        encoding="utf-8",
    )
    result = DatasheetNormalizer(max_text_length=48).normalize(
        _document(tmp_path, markdown_path=markdown_path)
    )
    output_path = DatasheetNormalizer().write_jsonl(result, tmp_path / "chunks.jsonl")

    assert len(result.chunks) == 4
    assert result.chunks[-1].heading_path == ["Device", "Electrical"]
    assert result.chunks[0].element_type is ElementType.HEADING
    assert result.chunks[1].element_type is ElementType.HEADING
    stored = [json.loads(line) for line in output_path.read_text(encoding="utf-8").splitlines()]
    assert [item["chunk_id"] for item in stored] == [chunk.chunk_id for chunk in result.chunks]


def test_markdown_html_table_expands_rowspan(tmp_path: Path) -> None:
    markdown_path = tmp_path / "document.md"
    markdown_path.write_text(
        "# Electrical\n<table><tr><th>Mode</th><th>Time</th></tr>"
        '<tr><td rowspan="2">Continuous</td><td>1085 us</td></tr>'
        "<tr><td>540 us</td></tr></table>\n",
        encoding="utf-8",
    )

    result = DatasheetNormalizer().normalize(_document(tmp_path, markdown_path=markdown_path))

    assert len(result.chunks) == 3
    assert result.chunks[2].row_text == "Mode: Continuous | Time: 540 us"
    assert all(chunk.page is None and chunk.bbox is None for chunk in result.chunks)
