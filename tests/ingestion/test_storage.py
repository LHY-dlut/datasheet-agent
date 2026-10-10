import io
import json
import zipfile

import pytest
from pypdf import PdfWriter

from datasheet_agent.ingestion.storage import (
    ArtifactValidationError,
    DocumentStorage,
    UploadValidationError,
)


def pdf_bytes(pages: int = 1) -> bytes:
    output = io.BytesIO()
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=100, height=100)
    writer.write(output)
    return output.getvalue()


def result_zip(*, unsafe: bool = False) -> bytes:
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        prefix = "../" if unsafe else "manual/"
        archive.writestr(prefix + "markdown.md", "# Manual\n\nContent")
        archive.writestr(
            prefix + "middle_json.json",
            json.dumps(
                {
                    "schema": "docvortex.middle",
                    "schema_version": "2.0",
                    "pages": [],
                    "is_full_document": True,
                }
            ),
        )
        archive.writestr(
            prefix + "structured_content.json", json.dumps({"pages": [], "is_full_document": True})
        )
        archive.writestr(prefix + "images/chart.png", b"PNG")
    return output.getvalue()


def test_stage_pdf_validates_and_commits_by_sha(tmp_path) -> None:
    storage = DocumentStorage(tmp_path, max_upload_bytes=1_000_000, max_pages=5)

    staged = storage.stage_pdf(io.BytesIO(pdf_bytes(2)))
    source_path = storage.commit_source(staged)

    assert staged.page_count == 2
    assert source_path == storage.document_dir(staged.sha256) / "source.pdf"
    assert source_path.exists()


def test_stage_pdf_rejects_non_pdf_and_page_limit(tmp_path) -> None:
    storage = DocumentStorage(tmp_path, max_upload_bytes=1_000_000, max_pages=1)

    with pytest.raises(UploadValidationError, match="signature"):
        storage.stage_pdf(io.BytesIO(b"not a PDF"))
    with pytest.raises(UploadValidationError, match="invalid PDF structure"):
        storage.stage_pdf(io.BytesIO(b"%PDF-corrupt"))
    with pytest.raises(UploadValidationError, match="limit is 1"):
        storage.stage_pdf(io.BytesIO(pdf_bytes(2)))


def test_materialize_zip_requires_safe_complete_artifacts(tmp_path) -> None:
    storage = DocumentStorage(tmp_path, max_upload_bytes=1_000_000, max_pages=5)
    sha256 = "a" * 64

    artifacts = storage.materialize_result(sha256, result_zip(), "application/zip")

    assert artifacts.markdown_path.read_text() == "# Manual\n\nContent"
    assert json.loads(artifacts.middle_json_path.read_text())["schema"] == "docvortex.middle"
    assert (artifacts.images_path / "chart.png").read_bytes() == b"PNG"

    with pytest.raises(ArtifactValidationError, match="unsafe path"):
        storage.materialize_result("b" * 64, result_zip(unsafe=True), "application/zip")


def test_rejects_missing_or_old_native_artifacts(tmp_path):
    storage = DocumentStorage(tmp_path, max_upload_bytes=1_000_000, max_pages=5)
    for middle in [None, {"pdf_info": []}]:
        output = io.BytesIO()
        with zipfile.ZipFile(output, "w") as archive:
            archive.writestr("markdown.md", "# Manual")
            archive.writestr("structured_content.json", json.dumps({"pages": []}))
            if middle is not None:
                archive.writestr("middle_json.json", json.dumps(middle))
        with pytest.raises(ArtifactValidationError):
            storage.materialize_result("b" * 64, output.getvalue(), "application/zip")
    with pytest.raises(ArtifactValidationError, match="ZIP"):
        storage.materialize_result("b" * 64, b'{"results": {}}', "application/json")
