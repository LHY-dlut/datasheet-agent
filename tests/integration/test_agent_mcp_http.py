from __future__ import annotations

import asyncio
import base64
import json
import socket
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
import uvicorn
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport
from mcp.shared.exceptions import MCPError

from datasheet_agent.agent.mcp_client import MCPDomainError, StreamableHTTPKnowledgeBaseClient
from datasheet_agent.agent.models import DocumentLifecycleStatus
from datasheet_agent.domain import Document, DocumentStatus
from datasheet_agent.ingestion import DocumentRepository
from datasheet_agent.mcp import server as mcp_server
from datasheet_agent.mcp.server import _http_app


def _fixed_state(tmp_path: Path) -> SimpleNamespace:
    database = tmp_path / "documents.sqlite3"
    repository = DocumentRepository(database)
    repository.initialize()
    (tmp_path / "manual.pdf").write_bytes(b"%PDF-http-test")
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
        settings=SimpleNamespace(database_path=database, environment="production"),
        reading_service=None,
        srm_client=object(),
    )


async def test_agent_client_uses_real_streamable_http_transport(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    state = _fixed_state(tmp_path)
    lifecycle = []
    identities = []

    @asynccontextmanager
    async def knowledge_lifespan(_app):
        lifecycle.append("start")
        yield
        lifecycle.append("stop")

    def create_app(**kwargs):
        assert kwargs == {"enable_agent": False}
        return SimpleNamespace(
            state=state, router=SimpleNamespace(lifespan_context=knowledge_lifespan)
        )

    async def resolve(component_code, *, client, auth):
        identities.append((auth.employee_number, auth.token))
        return []

    monkeypatch.setattr(mcp_server, "create_app", create_app)
    monkeypatch.setattr(mcp_server, "resolve_datasheet", resolve)
    # Production HTTP must not borrow environment credentials.
    monkeypatch.setenv("coclaw_empno", "environment-user")
    monkeypatch.setenv("coclaw_token", "environment-token")
    listen_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listen_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listen_socket.bind(("127.0.0.1", 0))
    listen_socket.listen()
    host, port = listen_socket.getsockname()
    server = uvicorn.Server(
        uvicorn.Config(
            _http_app(),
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
        with pytest.raises(MCPDomainError) as domain_error:
            await client.get_ingestion_status("missing", request_id="trace-error-http")
        assert domain_error.value.code.value == "NOT_FOUND"
        assert domain_error.value.trace_id == "trace-error-http"

        for mode, protocol in [("legacy", "2025-11-25"), ("modern", "2026-07-28")]:
            headers = {"x-request-id": f"trace-{mode}"}
            async with Client(
                StreamableHttpTransport(f"http://{host}:{port}/mcp", headers=headers),
                mode="auto" if mode == "modern" else mode,
            ) as peer:
                assert peer.protocol_version == protocol
                status = await peer.call_tool_mcp(
                    "get_ingestion_status", {"document_id": "doc-http"}
                )
                assert status.structured_content["trace_id"] == f"trace-{mode}"
                denied = await peer.call_tool_mcp(
                    "resolve_datasheet", {"component_code": "123456789012"}
                )
                assert denied.is_error
                assert denied.structured_content is None
                assert len(denied.content) == 1
                assert json.loads(denied.content[0].text)["code"] == "ACCESS_DENIED"
                with pytest.raises(MCPError) as invalid:
                    await peer.call_tool_mcp(
                        "get_document_outline", {"document_id": "doc-http", "limit": "10"}
                    )
                assert invalid.value.error.code == -32602
                artifact = await peer.call_tool_mcp(
                    "get_document_artifact", {"document_id": "doc-http", "artifact_type": "pdf"}
                )
                resource = await peer.read_resource_mcp(
                    artifact.structured_content["resource"]["uri"]
                )
                assert base64.b64decode(resource.contents[0].blob) == b"%PDF-http-test"
            headers.update({"coclaw-empno": f"user-{mode}", "coclaw-token": f"token-{mode}"})
            async with Client(
                StreamableHttpTransport(f"http://{host}:{port}/mcp", headers=headers),
                mode="auto" if mode == "modern" else mode,
            ) as peer:
                resolved = await peer.call_tool_mcp(
                    "resolve_datasheet", {"component_code": "123456789012"}
                )
                assert not resolved.is_error
                assert resolved.structured_content["trace_id"] == f"trace-{mode}"
        assert identities == [("user-legacy", "token-legacy"), ("user-modern", "token-modern")]
        from datasheet_agent.adapters.zte_sso import LocalSSOCredentials

        class LocalSSO:
            async def get_credentials(self):
                return LocalSSOCredentials("local-user", "local-token", "local-app")

        state.settings.environment = "development"
        state.local_sso_client = LocalSSO()
        monkeypatch.delenv("coclaw_empno")
        monkeypatch.delenv("coclaw_token")
        for mode in ["legacy", "auto"]:
            async with Client(
                StreamableHttpTransport(
                    f"http://{host}:{port}/mcp", headers={"x-request-id": f"trace-sso-{mode}"}
                ),
                mode=mode,
            ) as peer:
                resolved = await peer.call_tool_mcp(
                    "resolve_datasheet", {"component_code": "123456789012"}
                )
                assert not resolved.is_error
                assert resolved.structured_content["trace_id"] == f"trace-sso-{mode}"
        assert identities[-2:] == [("local-user", "local-token")] * 2
        assert lifecycle == ["start"]
    finally:
        server.should_exit = True
        await asyncio.wait_for(server_task, timeout=10)
        # sse-starlette's per-loop shutdown watcher polls every 500 ms.
        await asyncio.sleep(0.6)
        listen_socket.close()

    assert lifecycle == ["start", "stop"]
