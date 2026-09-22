from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from mcp.shared.memory import create_connected_server_and_client_session
from starlette.datastructures import Headers

from datasheet_agent.domain import Document, DocumentStatus
from datasheet_agent.ingestion import DocumentRepository
from datasheet_agent.mcp.contract import load_contract
from datasheet_agent.mcp.server import _auth, create_mcp_server


def _state(tmp_path: Path) -> SimpleNamespace:
    database = tmp_path / "documents.db"
    repository = DocumentRepository(database)
    repository.initialize()
    return SimpleNamespace(
        settings=SimpleNamespace(database_path=database),
        reading_service=None,
    )


@pytest.mark.asyncio
async def test_http_srm_identity_comes_from_request_headers(tmp_path: Path) -> None:
    auth = await _auth(
        _state(tmp_path),
        Headers(
            {
                "coclaw-empno": "100001",
                "coclaw-token": "delegated-token",
                "coclaw-appcode": "agent",
            }
        ),
    )

    assert auth.employee_number == "100001"
    assert auth.token == "delegated-token"
    assert auth.app_code == "agent"


@pytest.mark.asyncio
async def test_tools_list_matches_yaml_contract(tmp_path: Path) -> None:
    contract = load_contract()
    server = create_mcp_server(fixed_state=_state(tmp_path))
    async with create_connected_server_and_client_session(server) as session:
        result = await session.list_tools()

    actual = {tool.name: tool.model_dump(by_alias=True, exclude_none=True) for tool in result.tools}
    expected = {item["name"]: item for item in contract["tools"]}
    assert set(actual) == set(expected)
    for name, item in expected.items():
        assert actual[name]["title"] == item["title"]
        assert actual[name]["description"] == item["description"]
        assert actual[name]["inputSchema"] == item["inputSchema"]
        assert actual[name]["outputSchema"] == item["outputSchema"]
        assert actual[name]["annotations"] == item["annotations"]


@pytest.mark.asyncio
async def test_unsupported_search_options_are_domain_error(tmp_path: Path) -> None:
    server = create_mcp_server(fixed_state=_state(tmp_path))
    async with create_connected_server_and_client_session(server) as session:
        result = await session.call_tool(
            "search_evidence",
            {
                "document_id": "doc-1",
                "queries": [{"query_id": "q1", "query": "voltage", "cursor": "opaque"}],
            },
        )

    assert result.isError is True
    assert result.structuredContent is None
    error = json.loads(result.content[0].text)  # type: ignore[union-attr]
    assert error["code"] == "INVALID_REQUEST"
    assert error["trace_id"]


@pytest.mark.asyncio
async def test_artifact_resource_is_scoped_to_document(tmp_path: Path) -> None:
    state = _state(tmp_path)
    source = tmp_path / "source.pdf"
    source.write_bytes(b"%PDF-test")
    now = datetime.now(timezone.utc)
    document = Document(
        document_id="doc-1",
        sha256="a" * 64,
        source_name="source.pdf",
        source_path=source,
        source_type="pdf",
        status=DocumentStatus.UPLOADED,
        created_at=now,
        updated_at=now,
    )
    DocumentRepository(state.settings.database_path).create_document(document)
    server = create_mcp_server(fixed_state=state)
    async with create_connected_server_and_client_session(server) as session:
        result = await session.call_tool(
            "get_document_artifact", {"document_id": "doc-1", "artifact_type": "pdf"}
        )
        uri = result.structuredContent["resource"]["uri"]  # type: ignore[index]
        resource = await session.read_resource(uri)

    assert result.isError is False
    assert uri == "datasheet://artifact/doc-1/pdf"
    assert str(source) not in json.dumps(result.structuredContent)
    assert resource.contents[0].blob  # type: ignore[union-attr]
