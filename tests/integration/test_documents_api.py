import io
from datetime import datetime, timezone

import httpx

from datasheet_agent.api.documents import get_ingestion_service
from datasheet_agent.config import Settings
from datasheet_agent.domain import Document
from datasheet_agent.main import create_app


class UploadService:
    async def ingest_document(self, source_name, _content_type, stream, *, force_reparse=False):
        content = stream.read()
        if not content.startswith(b"%PDF-"):
            from datasheet_agent.ingestion.storage import UploadValidationError

            raise UploadValidationError("file signature is not PDF")
        now = datetime.now(timezone.utc)
        return (
            Document(
                document_id="doc-test",
                sha256="a" * 64,
                source_name=source_name,
                source_path="source.pdf",
                source_type="application/pdf",
                page_count=1,
                created_at=now,
                updated_at=now,
            ),
            False,
        )

    async def get_job(self, _document_id):
        return None


async def test_upload_document_returns_accepted_metadata() -> None:
    settings = Settings(_env_file=None, environment="test", mineru_url=None)
    app = create_app(settings)
    app.dependency_overrides[get_ingestion_service] = lambda: UploadService()
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            "/v1/documents",
            files={"file": ("manual.pdf", io.BytesIO(b"%PDF-test"), "application/pdf")},
        )

    assert response.status_code == 202
    assert response.json()["document_id"] == "doc-test"
    assert response.json()["page_count"] == 1
    assert response.json()["component_code"] is None


async def test_upload_document_rejects_invalid_pdf() -> None:
    settings = Settings(_env_file=None, environment="test", mineru_url=None)
    app = create_app(settings)
    app.dependency_overrides[get_ingestion_service] = lambda: UploadService()
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            "/v1/documents",
            files={"file": ("manual.pdf", b"not-pdf", "application/pdf")},
        )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_request"
