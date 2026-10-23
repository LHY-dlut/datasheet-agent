import io
import json
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from pypdf import PdfWriter

from datasheet_agent.adapters.srm import SRMAttachment, SRMClient, SRMDownload
from datasheet_agent.adapters.zte_sso import LocalSSOCredentials
from datasheet_agent.api.documents import get_ingestion_service
from datasheet_agent.api.srm import get_local_sso_provider, get_srm_client
from datasheet_agent.config import Settings
from datasheet_agent.domain import Document
from datasheet_agent.ingestion.repository import DocumentRepository
from datasheet_agent.ingestion.service import IngestionService
from datasheet_agent.ingestion.storage import DocumentStorage
from datasheet_agent.main import create_app


class FakeSRM:
    def __init__(self, documents: list[SRMAttachment]) -> None:
        self.documents = documents

    async def query_documents(self, material_codes, auth):
        assert material_codes == ["002010300023"]
        assert auth.employee_number == "000001"
        assert auth.token == "secret"
        return self.documents

    async def download(self, attachment, auth, *, max_bytes):
        assert attachment.file_name == "manual.pdf"
        assert max_bytes > 0
        return SRMDownload("manual.pdf", "application/pdf", b"%PDF-test")


class FakeIngestion:
    async def ingest_pdf(
        self, source_name, content_type, stream, *, component_code=None, srm_sources=None
    ):
        assert component_code == "002010300023"
        assert source_name == "manual.pdf"
        assert content_type == "application/pdf"
        assert stream.read() == b"%PDF-test"
        now = datetime.now(timezone.utc)
        return (
            Document(
                document_id="doc-srm",
                component_code=component_code,
                sha256="b" * 64,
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


class FakeLocalSSO:
    async def get_credentials(self) -> LocalSSOCredentials:
        return LocalSSOCredentials(employee_number="000001", token="secret")


def attachment(file_name: str = "manual.pdf") -> SRMAttachment:
    return SRMAttachment(
        material_code="002010300023",
        item_uuid="uuid-1",
        brand_style="ABC",
        item_name="part",
        file_name=file_name,
        file_url=f"https://files.test/{file_name}",
        file_type="PDF",
    )


async def test_list_component_documents_does_not_expose_download_url() -> None:
    app = create_app(Settings(_env_file=None, environment="test", mineru_url=None))
    app.dependency_overrides[get_srm_client] = lambda: FakeSRM([attachment()])
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get(
            "/v1/components/002010300023/documents",
            headers={"coclaw-empno": "000001", "coclaw-token": "secret"},
        )

    assert response.status_code == 200
    assert response.json()["documents"][0]["file_name"] == "manual.pdf"
    assert "file_url" not in response.json()["documents"][0]


async def test_real_srm_client_preserves_models_with_shared_filename_prefix() -> None:
    # Reduced from the actual 12-record response: retain discovery fields only.
    payload = json.loads(
        (Path(__file__).parents[1] / "fixtures" / "srm_044050400033.json").read_text()
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/signature":
            return httpx.Response(200, json={"data": "signed-request-value"})
        assert request.url.path == "/query"
        assert json.loads(request.content)["itemNo"] == "044050400033"
        return httpx.Response(200, json=payload)

    srm = SRMClient(
        httpx.URL("https://srm.test/query"),
        httpx.URL("https://srm.test/signature"),
        tenant_id="tenant",
        timeout_seconds=1,
        transport=httpx.MockTransport(handler),
    )
    app = create_app(Settings(_env_file=None, environment="test", mineru_url=None))
    app.dependency_overrides[get_srm_client] = lambda: srm
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://test"
        ) as client:
            response = await client.get(
                "/v1/components/044050400033/documents",
                headers={"coclaw-empno": "000001", "coclaw-token": "secret"},
            )
    finally:
        await srm.close()

    assert response.status_code == 200
    result = response.json()
    assert result["total_count"] == 2
    assert [
        (item["item_uuid"], item["brand_style"], item["file_name"], item["ingestible"])
        for item in result["documents"]
    ] == [
        ("4380972", "1252100002ZT", "Spec2022051600143.pdf", True),
        ("4584125", "S1206-FA-10.0A", "Spec2023061100165.pdf", True),
    ]
    assert all("file_url" not in item for item in result["documents"])


@pytest.mark.parametrize("preuploaded", [False, True])
async def test_srm_response_metadata_reaches_document_jsonb(
    tmp_path, database, monkeypatch, preuploaded
) -> None:
    payload = json.loads(
        (Path(__file__).parents[1] / "fixtures" / "srm_044050400033.json").read_text()
    )
    output = io.BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    writer.write(output)
    body = output.getvalue()

    def handler(request):
        if request.url.path == "/signature":
            return httpx.Response(200, json={"data": "signature"})
        if request.url.path == "/query":
            return httpx.Response(200, json=payload)
        assert request.url == "https://files.test/Spec2022051600143.pdf"
        assert request.headers["X-Auth-Value"] == "secret"
        return httpx.Response(200, content=body, headers={"content-type": "application/pdf"})

    srm = SRMClient(
        httpx.URL("https://srm.test/query"),
        httpx.URL("https://srm.test/signature"),
        tenant_id="tenant",
        timeout_seconds=1,
        transport=httpx.MockTransport(handler),
    )
    settings = Settings(_env_file=None, environment="test", mineru_url=None, storage_root=tmp_path)
    repository = DocumentRepository(database)
    repository.initialize()
    ingestion = IngestionService(
        settings,
        repository,
        DocumentStorage(tmp_path, max_upload_bytes=1_000_000, max_pages=5),
        SimpleNamespace(),
    )
    monkeypatch.setattr(ingestion, "_schedule", lambda _: None)
    if preuploaded:
        uploaded, _ = await ingestion.ingest_pdf("upload.pdf", None, io.BytesIO(body))
        assert uploaded.srm_sources == []

    app = create_app(settings)
    app.dependency_overrides[get_srm_client] = lambda: srm
    app.dependency_overrides[get_ingestion_service] = lambda: ingestion
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://test"
        ) as client:
            for attempt in range(2):
                response = await client.post(
                    "/v1/srm/documents:ingest",
                    json={"component_code": "044050400033", "file_name": "Spec2022051600143.pdf"},
                    headers={"coclaw-empno": "000001", "coclaw-token": "secret"},
                )
                assert response.status_code == 202
                result = response.json()
                assert result["reused"] is (preuploaded or attempt > 0)
    finally:
        await srm.close()

    document = repository.get_document(result["document_id"])
    assert len(document.srm_sources) == 1
    source = document.srm_sources[0]
    assert source.item_no == document.component_code == "044050400033"
    assert source.original_file_name == "贝特-规格书-1252100002ZT.pdf"
    assert source.brand_name == "BETTER"
    assert source.brand_style == "1252100002ZT"
    assert source.srm_mpn == "M22052000017"
    assert source.supplier_record_id == "108147988"
    assert source.attachment_field == "specwordFile"
    assert source.file_url == "https://files.test/Spec2022051600143.pdf"
    assert source.param_raw == payload["bo"]["list"][8]["param"]
    assert document.manufacturer is None and document.mpn == [] and document.revision is None
    with database.connection() as connection:
        stored = connection.execute(
            "SELECT srm_sources FROM documents WHERE document_id = %s", (document.document_id,)
        ).fetchone()
    assert stored["srm_sources"] == [source.model_dump(mode="json")]
    assert "file_url" not in result and "srm_sources" not in result


async def test_ingest_srm_document_downloads_then_uses_existing_pipeline() -> None:
    app = create_app(Settings(_env_file=None, environment="test", mineru_url=None))
    app.dependency_overrides[get_srm_client] = lambda: FakeSRM([attachment()])
    app.dependency_overrides[get_ingestion_service] = lambda: FakeIngestion()
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            "/v1/srm/documents:ingest",
            json={"component_code": "002010300023"},
            headers={"coclaw-empno": "000001", "coclaw-token": "secret"},
        )

    assert response.status_code == 202
    assert response.json()["document_id"] == "doc-srm"


async def test_srm_endpoints_require_per_request_credentials() -> None:
    app = create_app(Settings(_env_file=None, environment="test", mineru_url=None))
    app.dependency_overrides[get_srm_client] = lambda: FakeSRM([attachment()])
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/v1/components/002010300023/documents")

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthorized"


async def test_development_uses_environment_credentials_when_headers_are_absent(
    monkeypatch,
) -> None:
    monkeypatch.setenv("coclaw_empno", "000001")
    monkeypatch.setenv("coclaw_token", "secret")
    app = create_app(Settings(_env_file=None, environment="development", mineru_url=None))
    app.dependency_overrides[get_srm_client] = lambda: FakeSRM([attachment()])
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/v1/components/002010300023/documents")

    assert response.status_code == 200


async def test_development_falls_back_to_local_uds_when_environment_is_absent(
    monkeypatch,
) -> None:
    monkeypatch.delenv("coclaw_empno", raising=False)
    monkeypatch.delenv("coclaw_token", raising=False)
    app = create_app(Settings(_env_file=None, environment="development", mineru_url=None))
    app.dependency_overrides[get_srm_client] = lambda: FakeSRM([attachment()])
    app.dependency_overrides[get_local_sso_provider] = lambda: FakeLocalSSO()
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/v1/components/002010300023/documents")

    assert response.status_code == 200
