"""HTTP MCP and REST share one application state and one worker lifecycle."""

from datetime import datetime, timezone

import httpx
import pytest

from datasheet_agent.config import Settings
from datasheet_agent.database import Database
from datasheet_agent.domain import Document
from datasheet_agent.ingestion import IngestionService
from datasheet_agent.main import create_app


async def test_rest_and_http_mcp_share_repository_and_worker(tmp_path, database, monkeypatch):
    starts = []
    original_start = IngestionService.start

    async def start(service):
        starts.append(service)
        await original_start(service)

    monkeypatch.setattr(IngestionService, "start", start)
    app = create_app(
        Settings(
            _env_file=None,
            environment="test",
            storage_root=tmp_path,
            mineru_url="http://mineru.test",
            srm_material_split_url=None,
        )
    )
    source = tmp_path / "source.pdf"
    source.write_bytes(b"%PDF-test")
    now = datetime.now(timezone.utc)
    async with app.router.lifespan_context(app):
        app.state.repository.create_document(
            Document(
                document_id="doc-shared",
                sha256="a" * 64,
                source_name="source.pdf",
                source_path=source,
                source_type="application/pdf",
                created_at=now,
                updated_at=now,
            )
        )
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://localhost:8001"
        ) as client:
            rest = await client.get("/v1/documents/doc-shared")
            assert rest.status_code == 200
            headers = {"Accept": "application/json, text/event-stream"}
            init = await client.post(
                "/mcp",
                headers=headers,
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2025-11-25",
                        "capabilities": {},
                        "clientInfo": {"name": "test", "version": "1"},
                    },
                },
            )
            assert init.status_code == 200
            headers["Mcp-Session-Id"] = init.headers["mcp-session-id"]
            headers["Mcp-Protocol-Version"] = "2025-11-25"
            notified = await client.post(
                "/mcp",
                headers=headers,
                json={"jsonrpc": "2.0", "method": "notifications/initialized"},
            )
            assert notified.status_code == 202
            result = await client.post(
                "/mcp",
                headers=headers,
                json={
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/call",
                    "params": {
                        "name": "get_document_artifact",
                        "arguments": {"document_id": "doc-shared", "artifact_type": "pdf"},
                    },
                },
            )
            assert result.status_code == 200
            assert "doc-shared" in result.text
            assert 'isError":false' in result.text
            assert (await client.get("/health/live")).status_code == 200
        assert len(starts) == 1
        pool = app.state.database.pool
        assert not pool.closed
    assert pool.closed


async def test_missing_database_configuration_fails_before_worker_start(monkeypatch):
    def unexpected_start(_service):
        pytest.fail("ingestion must not start without the database")

    monkeypatch.setattr(IngestionService, "start", unexpected_start)
    app = create_app(Settings(_env_file=None, database_url=None))
    with pytest.raises(ValueError, match="DATASHEET_DATABASE_URL"):
        async with app.router.lifespan_context(app):
            pytest.fail("startup must fail")


async def test_startup_failure_closes_database_pool(database, monkeypatch):
    from datasheet_agent.ingestion import DocumentRepository

    monkeypatch.setattr(Database, "from_settings", lambda _settings: database)

    def fail(_repository):
        raise RuntimeError("schema initialization failed")

    monkeypatch.setattr(DocumentRepository, "initialize", fail)
    app = create_app(Settings(_env_file=None))
    with pytest.raises(RuntimeError, match="schema initialization"):
        async with app.router.lifespan_context(app):
            pytest.fail("startup must fail")
    assert database.pool.closed
