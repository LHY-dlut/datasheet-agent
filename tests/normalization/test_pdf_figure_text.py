import json
from datetime import datetime, timezone

import pytest
from pypdf import PageObject, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from datasheet_agent.domain import Document
from datasheet_agent.normalization import DatasheetNormalizer


def _normalize(tmp_path, *, content=b"", rotation=0):
    source = tmp_path / "manual.pdf"
    writer = PdfWriter()
    page = writer.add_blank_page(width=300, height=300)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)}),
        }
    )
    stream = DecodedStreamObject()
    stream.set_data(content)
    page[NameObject("/Contents")] = writer._add_object(stream)
    if rotation:
        page.rotate(rotation)
    writer.write(source)
    middle = tmp_path / "middle.json"
    middle.write_text(
        json.dumps(
            {
                "schema": "docvortex.middle",
                "schema_version": "2.0",
                "is_full_document": True,
                "pages": [{"page_idx": 0, "blocks": []}],
            }
        )
    )
    structured = tmp_path / "structured.json"
    blocks = [
        {"type": "figure", "content": "", "image_source": f"images/{i}.png", "bbox": bbox}
        for i, bbox in enumerate(([0.1, 0.1, 0.9, 0.45], [0.1, 0.55, 0.9, 0.9]))
    ]
    structured.write_text(
        json.dumps(
            {
                "is_full_document": True,
                "pages": [{"page_idx": 0, "blocks": blocks}],
                "extensions": {
                    "docvortex_layout": {
                        "pages": [
                            {"page_idx": 0, "width_pt": 300, "height_pt": 300},
                        ]
                    }
                },
            }
        )
    )
    now = datetime.now(timezone.utc)
    doc = Document(
        document_id="doc-test",
        sha256="a" * 64,
        source_name=source.name,
        source_path=source,
        source_type="application/pdf",
        page_count=1,
        middle_json_path=middle,
        structured_content_path=structured,
        created_at=now,
        updated_at=now,
    )
    return DatasheetNormalizer().normalize(doc).chunks


def test_native_labels_are_scoped_to_each_figure_and_page_text_is_read_once(tmp_path, monkeypatch):
    calls = []
    extract = PageObject.extract_text

    def counted(page, *args, **kwargs):
        calls.append(page)
        return extract(page, *args, **kwargs)

    monkeypatch.setattr(PageObject, "extract_text", counted)
    stream = b"\n".join(
        f"BT /F1 8 Tf 1 0 0 1 {x} {y} Tm ({s}) Tj ET".encode()
        for x, y, s in [
            (40, 230, "G = SO with RESET#"),
            (40, 90, "M = SO16"),
            (40, 150, "between"),
            (265, 220, "outside figure"),
            (5, 218, "page margin"),
        ]
    )
    chunks = _normalize(tmp_path, content=stream)
    assert len(calls) == 1
    assert [c.text for c in chunks] == [
        "![image](images/0.png)",
        "PDF 图内文字层：G = SO with RESET#",
        "![image](images/1.png)",
        "PDF 图内文字层：M = SO16",
    ]
    assert chunks[0].bbox == chunks[1].bbox and chunks[1].page == 1
    assert chunks[1].text in chunks[1].retrieval_text


@pytest.mark.parametrize(
    ("content", "rotation"),
    [
        (b"q 1 0 0 rg 40 200 20 20 re f Q", 0),
        (b"BT /F1 8 Tf 1 0 0 1 40 230 Tm (wrong orientation) Tj ET", 90),
    ],
)
def test_nontext_or_unsupported_orientation_preserves_original_images(tmp_path, content, rotation):
    chunks = _normalize(tmp_path, content=content, rotation=rotation)
    assert [c.text for c in chunks] == ["![image](images/0.png)", "![image](images/1.png)"]


def test_unreadable_optional_text_layer_keeps_mineru_evidence(tmp_path, monkeypatch, caplog):
    def fail(*args, **kwargs):
        raise ValueError("private upstream text")

    monkeypatch.setattr(PageObject, "extract_text", fail)
    chunks = _normalize(tmp_path)
    assert [c.text for c in chunks] == ["![image](images/0.png)", "![image](images/1.png)"]
    assert "ValueError" in caplog.text and "private upstream text" not in caplog.text


def test_large_figure_supplement_is_bounded_marked_and_has_distinct_ids(tmp_path):
    content = b"\n".join(
        f"BT /F1 2 Tf 1 0 0 1 40 {230 - i * 0.1:.1f} Tm (Entry {i}: native label) Tj ET".encode()
        for i in range(200)
    )
    chunks = _normalize(tmp_path, content=content)
    parts = [c for c in chunks if c.text.startswith("PDF 图内文字层：")]
    assert len(parts) > 1 and max(len(c.text) for c in parts) <= 1200
    assert parts[-1].text.endswith("[图内文字已截断]")
    assert len({c.chunk_id for c in chunks}) == len(chunks)


def test_clipped_and_displaced_text_are_excluded_but_restored_state_can_be_read(tmp_path):
    content = (
        b"BT /F1 10 Tf 1 0 0 1 34 230 Tm [3000 (OUTSIDE)] TJ ET\n"
        b"q 0 0 10 10 re W n BT /F1 8 Tf 1 0 0 1 34 230 Tm (HIDDEN) Tj ET Q\n"
        b"BT /F1 8 Tf 1 0 0 1 40 90 Tm (VISIBLE) Tj ET"
    )
    chunks = _normalize(tmp_path, content=content)
    assert [c.text for c in chunks] == [
        "![image](images/0.png)",
        "![image](images/1.png)",
        "PDF 图内文字层：VISIBLE",
    ]


def test_large_content_stream_bypasses_extraction(tmp_path, monkeypatch):
    from datasheet_agent.normalization import pdf_figure_text

    monkeypatch.setattr(pdf_figure_text, "_MAX_PAGE_CONTENT_BYTES", 20)
    monkeypatch.setattr(PageObject, "extract_text", lambda *_a, **_kw: pytest.fail("oversize"))
    chunks = _normalize(tmp_path, content=b"BT /F1 8 Tf 1 0 0 1 40 230 Tm (label) Tj ET")
    assert len(chunks) == 2 and all(c.text.startswith("![image]") for c in chunks)


def test_unknown_glyph_width_preserves_image_without_guessing_text_bounds(tmp_path, monkeypatch):
    from datasheet_agent.normalization import pdf_figure_text

    monkeypatch.setattr(pdf_figure_text, "_glyph_widths", lambda _font: {})
    chunks = _normalize(tmp_path, content=b"BT /F1 8 Tf 1 0 0 1 40 230 Tm (label) Tj ET")
    assert len(chunks) == 2 and all(c.text.startswith("![image]") for c in chunks)
