from __future__ import annotations

import asyncio
import socket
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import uvicorn

from datasheet_agent.agent.mcp_client import StreamableHTTPKnowledgeBaseClient
from datasheet_agent.agent.models import DocumentLifecycleStatus
from datasheet_agent.domain import Document, DocumentStatus
from datasheet_agent.ingestion import DocumentRepository
from datasheet_agent.mcp.server import _http_app


def _fixed_state(tmp_path: Path) -> SimpleNamespace:
    database = tmp_path / "documents.sqlite3"
    repository = DocumentRepository(database)
    repository.initialize()
    now = datetime.now(timezone.utc)
    repository.create_document(
        Document(
            document_id="doc-http",
            sha256="a" * 64,
            source_name="manual.pdf",
            source_path=tmp_path / "manual.pdf",
            source_type="application/pdf",
            status=DocumentStatus.READY,
            created_at=now,
            updated_at=now,
        )
    )
    return SimpleNamespace(
        settings=SimpleNamespace(database_path=database),
        reading_service=None,
    )


async def test_agent_client_uses_real_streamable_http_transport(tmp_path: Path) -> None:
    listen_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listen_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listen_socket.bind(("127.0.0.1", 0))
    listen_socket.listen()
    host, port = listen_socket.getsockname()
    server = uvicorn.Server(
        uvicorn.Config(
            _http_app(fixed_state=_fixed_state(tmp_path)),
            log_level="error",
            lifespan="on",
        )
    )
    server_task = asyncio.create_task(server.serve(sockets=[listen_socket]))
    try:
        for _ in range(200):
            if server.started:
                break
            if server_task.done():
                await server_task
            await asyncio.sleep(0.01)
        assert server.started

        client = StreamableHTTPKnowledgeBaseClient(f"http://{host}:{port}/mcp", timeout_seconds=5)
        tools = await client.validate_tools(request_id="trace-tools-http")
        result = await client.get_ingestion_status("doc-http", request_id="trace-status-http")

        assert "search_evidence" in tools
        assert result.trace_id == "trace-status-http"
        assert result.document_id == "doc-http"
        assert result.status is DocumentLifecycleStatus.READY
    finally:
        server.should_exit = True
        await asyncio.wait_for(server_task, timeout=10)
        # sse-starlette's per-loop shutdown watcher polls every 500 ms.
        await asyncio.sleep(0.6)
        listen_socket.close()
