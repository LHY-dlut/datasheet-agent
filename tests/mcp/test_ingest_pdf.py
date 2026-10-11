import base64
import io
import json
from types import SimpleNamespace

import httpx
import pytest
from fastmcp import Client
from pypdf import PdfWriter

from datasheet_agent.config import Settings
from datasheet_agent.domain import DocumentStatus
from datasheet_agent.ingestion import DocumentRepository, IngestionService
from datasheet_agent.ingestion.storage import DocumentStorage
from datasheet_agent.mcp.server import create_mcp_server


def pdf_bytes(pages=1):
    output = io.BytesIO()
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=100, height=100)
    writer.write(output)
    return output.getvalue()


@pytest.fixture
def state(tmp_path, database, monkeypatch):
    settings = Settings(_env_file=None, upload_max_bytes=10_000)
    repository = DocumentRepository(database)
    repository.initialize()
    service = IngestionService(
        settings,
        repository,
        DocumentStorage(tmp_path, max_upload_bytes=settings.upload_max_bytes, max_pages=1),
        SimpleNamespace(),
    )
    scheduled = []
    monkeypatch.setattr(service, "_schedule", scheduled.append)
    # No SRM client or credentials: independent uploads must not require them.
    return SimpleNamespace(
        settings=settings, repository=repository, ingestion_service=service, scheduled=scheduled
    )


async def test_pdf_upload_persists_bytes_deduplicates_and_retries(state):
    content = pdf_bytes()
    arguments = {"file_name": "manual.pdf", "pdf_base64": base64.b64encode(content).decode()}
    async with Client(create_mcp_server(fixed_state=state)) as client:
        first = await client.call_tool_mcp("ingest_pdf", arguments)
        document_id = first.structured_content["document_id"]
        duplicate = await client.call_tool_mcp("ingest_pdf", arguments)
        state.repository.update_document(document_id, status=DocumentStatus.FAILED, error="failed")
        retried = await client.call_tool_mcp("ingest_pdf", arguments)

    assert first.is_error is False
    assert first.structured_content["reused"] is False
    assert first.structured_content["status"] == "uploaded"
    assert first.structured_content["trace_id"]
    assert duplicate.structured_content["reused"] is True
    assert duplicate.structured_content["document_id"] == document_id
    assert retried.structured_content["reused"] is True
    assert retried.structured_content["document_id"] == document_id
    assert retried.structured_content["status"] == "uploaded"
    assert state.scheduled == [document_id, document_id]
    document = state.repository.get_document(document_id)
    assert document.source_path.read_bytes() == content
    assert document.source_name == "manual.pdf"


@pytest.mark.parametrize(
    ("file_name", "content", "error_code"),
    [
        ("manual.pdf", "not base64!", "INVALID_REQUEST"),
        ("manual.pdf", "中文", "INVALID_REQUEST"),
        ("manual.pdf", "data:application/pdf;base64,AAAA", "INVALID_REQUEST"),
        ("manual.pdf", base64.b64encode(b"not-pdf").decode(), "INVALID_REQUEST"),
        ("manual.txt", base64.b64encode(pdf_bytes()).decode(), "INVALID_REQUEST"),
        ("manual.pdf", base64.b64encode(pdf_bytes(2)).decode(), "PAYLOAD_TOO_LARGE"),
        ("manual.pdf", base64.b64encode(b"x" * 10_001).decode(), "PAYLOAD_TOO_LARGE"),
        ("manual.pdf", base64.b64encode(b"x" * 10_003).decode(), "PAYLOAD_TOO_LARGE"),
    ],
)
async def test_pdf_upload_validation_returns_domain_error(state, file_name, content, error_code):
    async with Client(create_mcp_server(fixed_state=state)) as client:
        result = await client.call_tool_mcp(
            "ingest_pdf", {"file_name": file_name, "pdf_base64": content}
        )
    assert result.is_error is True
    assert result.structured_content is None
    error = json.loads(result.content[0].text)
    assert error["code"] == error_code
    assert error["trace_id"]
    assert not state.scheduled


async def test_pdf_upload_over_streamable_http_without_server_file_path(state):
    app = create_mcp_server(fixed_state=state).http_app(path="/mcp")
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://mcp.test") as client,
    ):
        headers = {"Accept": "application/json, text/event-stream"}
        initialized = await client.post(
            "/mcp",
            headers=headers,
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-11-25",
                    "capabilities": {},
                    "clientInfo": {"name": "pdf-upload-test", "version": "1"},
                },
            },
        )
        assert initialized.status_code == 200
        headers["Mcp-Session-Id"] = initialized.headers["mcp-session-id"]
        headers["Mcp-Protocol-Version"] = "2025-11-25"
        await client.post(
            "/mcp",
            headers=headers,
            json={"jsonrpc": "2.0", "method": "notifications/initialized"},
        )
        content = pdf_bytes()
        response = await client.post(
            "/mcp",
            headers=headers,
            json={
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {
                    "name": "ingest_pdf",
                    "arguments": {
                        "file_name": "client-only.pdf",
                        "pdf_base64": base64.b64encode(content).decode(),
                    },
                },
            },
        )
    assert response.status_code == 200
    event = next(line[6:] for line in response.text.splitlines() if line.startswith("data: "))
    result = json.loads(event)["result"]
    assert result["isError"] is False
    document = state.repository.get_document(result["structuredContent"]["document_id"])
    assert document.source_path.read_bytes() == content
    assert state.scheduled == [document.document_id]
