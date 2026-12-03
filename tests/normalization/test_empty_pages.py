import hashlib
import io
import json
from datetime import datetime, timezone
from zipfile import ZipFile

import pytest
from pypdf import PdfWriter
from pypdf.generic import ArrayObject, DecodedStreamObject, DictionaryObject, NameObject

from datasheet_agent.domain import Document
from datasheet_agent.ingestion.storage import DocumentStorage
from datasheet_agent.normalization import DatasheetNormalizer
from datasheet_agent.normalization.artifacts import validate_artifacts


def _source_pdf(page_kind="blank"):
    writer = PdfWriter()
    for kind in ("drawn", page_kind, "drawn"):
        page = writer.add_blank_page(width=300, height=300)
        if kind == "drawn":
            content = DecodedStreamObject()
            content.set_data(b"10 10 100 100 re f")
            page[NameObject("/Contents")] = writer._add_object(content)
        elif kind == "annotation":
            annotation = DictionaryObject({NameObject("/Subtype"): NameObject("/Text")})
            page[NameObject("/Annots")] = ArrayObject([writer._add_object(annotation)])
    data = io.BytesIO()
    writer.write(data)
    data.seek(0)
    return data


def _artifacts():
    middle = {
        "schema": "docvortex.middle",
        "schema_version": "2.0",
        "is_full_document": True,
        "pages": [{"page_idx": 0, "blocks": []}, {"page_idx": 1}, {"page_idx": 2, "blocks": []}],
    }
    structured = {
        "is_full_document": True,
        "pages": [
            {
                "page_idx": i,
                "blocks": [{"type": "paragraph", "content": f"text on {i + 1}"}] if i != 1 else [],
            }
            for i in range(3)
        ],
    }
    return middle, structured


def test_omitted_middle_blocks_blank_page_materializes_and_normalizes(tmp_path):
    storage = DocumentStorage(tmp_path, max_upload_bytes=1_000_000, max_pages=4)
    staged = storage.stage_pdf(_source_pdf())
    source = storage.commit_source(staged)
    middle, structured = _artifacts()
    archive = io.BytesIO()
    with ZipFile(archive, "w") as z:
        z.writestr("markdown.md", "text on 1\ntext on 3")
        z.writestr("middle_json.json", json.dumps(middle))
        z.writestr("structured_content.json", json.dumps(structured))
    artifacts = storage.materialize_result(staged.sha256, archive.getvalue(), "application/zip")
    now = datetime.now(timezone.utc)
    doc = Document(
        document_id="blank-middle",
        sha256=staged.sha256,
        source_name="test.pdf",
        source_path=source,
        source_type="application/pdf",
        page_count=3,
        created_at=now,
        updated_at=now,
        middle_json_path=artifacts.middle_json_path,
        structured_content_path=artifacts.structured_content_path,
    )
    chunks = DatasheetNormalizer().normalize(doc).chunks
    assert [(c.page, c.text) for c in chunks] == [(1, "text on 1"), (3, "text on 3")]
    assert json.loads(artifacts.middle_json_path.read_text()) == middle
    assert artifacts.artifact_path.read_bytes() == archive.getvalue()


@pytest.mark.parametrize(
    "kind",
    [
        "drawn",
        "annotation",
        "source_missing",
        "structured_nonempty",
        "page_gap",
        "middle_null",
        "structured_missing",
        "extra_field",
        "source_hash_mismatch",
    ],
)
def test_missing_middle_blocks_requires_independent_proof_of_blank_page(tmp_path, kind):
    p = tmp_path / "source.pdf"
    if kind != "source_missing":
        p.write_bytes(_source_pdf(kind).read())
    middle, structured = _artifacts()
    if kind == "structured_nonempty":
        structured["pages"][1]["blocks"] = [{"type": "paragraph", "content": "real content"}]
    elif kind == "page_gap":
        middle["pages"].pop()
        structured["pages"].pop()
    elif kind == "middle_null":
        middle["pages"][1]["blocks"] = None
    elif kind == "structured_missing":
        del structured["pages"][1]["blocks"]
    elif kind == "extra_field":
        middle["pages"][1]["other_content"] = "unrecognized native data"
    with pytest.raises(ValueError):
        validate_artifacts(
            middle, structured, source_pdf=p,
            expected_sha256=hashlib.sha256(p.read_bytes()).hexdigest()
            if p.exists() and kind != "source_hash_mismatch" else "0" * 64,
        )
    assert middle["pages"][1].get("blocks") is None
