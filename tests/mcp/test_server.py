from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastmcp import Client
from starlette.datastructures import Headers

from datasheet_agent.domain import Chunk, Document, DocumentStatus, ElementType
from datasheet_agent.ingestion import DocumentRepository
from datasheet_agent.mcp.contract import load_contract
from datasheet_agent.mcp.server import _auth, create_mcp_server
from datasheet_agent.reading import ChunkCatalog, ReadingService


def _state(tmp_path: Path, database) -> SimpleNamespace:
    repository = DocumentRepository(database)
    repository.initialize()
    return SimpleNamespace(
        settings=SimpleNamespace(),
        repository=repository,
        reading_service=None,
    )


async def test_search_section_and_bounded_table_evidence_share_real_row_ids(tmp_path, database):
    state = _state(tmp_path, database)
    chunks_path = tmp_path / "chunks.jsonl"
    rows = [
        Chunk(
            document_id="doc-pins",
            chunk_id=f"pin-{pin}",
            parent_id="page-local-parent",
            element_type=ElementType.TABLE_ROW,
            page=1,
            heading_path=["Pinout"],
            table_title="Pin assignment",
            column_headers=["Pin", "Name"],
            footnotes=["When OE is low"],
            row_text=f"{pin} | P{pin}",
            text=f"{pin} | P{pin}",
            retrieval_text=f"Pin {pin}",
        )
        for pin in range(7)
    ]
    chunks_path.write_text("\n".join(r.model_dump_json() for r in rows), encoding="utf-8")
    now = datetime.now(timezone.utc)
    state.repository.create_document(
        Document(
            document_id="doc-pins",
            sha256="b" * 64,
            source_name="pins.pdf",
            source_path=tmp_path / "pins.pdf",
            source_type="application/pdf",
            chunks_path=chunks_path,
            status=DocumentStatus.READY,
            created_at=now,
            updated_at=now,
        )
    )
    state.repository.create_alias("legacy:pins", "doc-pins")
    catalog = ChunkCatalog(database)
    catalog.initialize()
    state.reading_service = ReadingService(state.repository, catalog)
    hit = SimpleNamespace(
        node=SimpleNamespace(
            node_id="pin-3",
            metadata={"page": 1, "element_type": "table_row"},
            get_content=lambda: "Pin 3",
        )
    )
    search = AsyncMock(return_value=[[hit]])
    state.retrieval_service = SimpleNamespace(search_batch=search)
    async with Client(create_mcp_server(fixed_state=state)) as session:
        result = await session.call_tool_mcp(
            "search_evidence",
            {"document_id": "legacy:pins", "queries": [{"query_id": "pin", "query": "pin 3"}]},
        )
        assert not result.is_error
        result = result.structured_content
        assert result["document_id"] == search.await_args.args[0] == "doc-pins"
        section_id = result["results"][0]["evidence"][0]["section_id"]
        assert section_id and section_id != "page-local-parent"
        section = await session.call_tool_mcp(
            "read_document_sections",
            {"document_id": "doc-pins", "section_ids": [section_id]},
        )
        assert not section.is_error
        row = section.structured_content["blocks"][3]
        assert (row["chunk_id"], row["row_index"], row["row_count"]) == ("pin-3", 3, 7)
        assert row["column_headers"] == ["Pin", "Name"]
        assert row["footnotes"] == ["When OE is low"]
        args = {"chunk_id": "pin-3", "expected_document_id": "doc-pins"}
        detail = await session.call_tool_mcp("get_evidence", args)
        assert not detail.is_error
        assert detail.structured_content["artifact_version"] == result["artifact_version"]
        table = detail.structured_content["evidence"]["table"]
        assert (table["row_index"], table["row_count"], table["truncated"]) == (3, 7, True)
        assert [r["chunk_id"] for r in table["rows"]] == [f"pin-{pin}" for pin in range(1, 6)]
        neighbor = await session.call_tool_mcp(
            "get_evidence", {**args, "chunk_id": table["rows"][0]["chunk_id"], "max_table_rows": 0}
        )
        assert not neighbor.is_error
        content = neighbor.structured_content["evidence"]
        assert content["content"] == table["rows"][0]["row_text"]
        assert content.get("table") is None
        hit.node.node_id = "removed-row"
        stale = await session.call_tool_mcp(
            "search_evidence",
            {"document_id": "doc-pins", "queries": [{"query_id": "p", "query": "pin 3"}]},
        )
        assert stale.is_error and json.loads(stale.content[0].text)["code"] == "STALE_ARTIFACT"


@pytest.mark.asyncio
async def test_http_srm_identity_comes_from_request_headers(tmp_path: Path, database) -> None:
    auth = await _auth(
        _state(tmp_path, database),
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
async def test_tools_list_matches_yaml_contract(tmp_path: Path, database) -> None:
    contract = load_contract()
    server = create_mcp_server(fixed_state=_state(tmp_path, database))
    async with Client(server) as session:
        result = await session.list_tools_mcp()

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
async def test_unsupported_search_options_are_domain_error(tmp_path: Path, database) -> None:
    server = create_mcp_server(fixed_state=_state(tmp_path, database))
    async with Client(server) as session:
        result = await session.call_tool_mcp(
            "search_evidence",
            {
                "document_id": "doc-1",
                "queries": [{"query_id": "q1", "query": "voltage", "cursor": "opaque"}],
            },
        )

    assert result.is_error is True
    assert result.structured_content is None
    error = json.loads(result.content[0].text)  # type: ignore[union-attr]
    assert error["code"] == "INVALID_REQUEST"
    assert error["trace_id"]


@pytest.mark.asyncio
@pytest.mark.parametrize("artifact_type", ["pdf", "structured_content"])
async def test_artifact_resource_is_scoped_to_document(
    tmp_path: Path, artifact_type: str, database
) -> None:
    state = _state(tmp_path, database)
    source = tmp_path / "source.pdf"
    source.write_bytes(b"%PDF-test")
    structured = tmp_path / "structured_content.json"
    structured.write_text('{"pages": []}')
    now = datetime.now(timezone.utc)
    document = Document(
        document_id="doc-1",
        sha256="a" * 64,
        source_name="source.pdf",
        source_path=source,
        source_type="pdf",
        structured_content_path=structured,
        status=DocumentStatus.UPLOADED,
        created_at=now,
        updated_at=now,
    )
    state.repository.create_document(document)
    server = create_mcp_server(fixed_state=state)
    async with Client(server) as session:
        result = await session.call_tool_mcp(
            "get_document_artifact", {"document_id": "doc-1", "artifact_type": artifact_type}
        )
        uri = result.structured_content["resource"]["uri"]  # type: ignore[index]
        resource = await session.read_resource_mcp(uri)

    assert result.is_error is False
    assert uri == f"datasheet://artifact/doc-1/{artifact_type}"
    assert str(source) not in json.dumps(result.structured_content)
    assert resource.contents[0].blob  # type: ignore[union-attr]


@pytest.mark.parametrize(
    ("name", "arguments"),
    [
        ("unknown", {}),
        ("resolve_datasheet", {"component_code": 123456789012}),
        ("resolve_datasheet", {"component_code": "123"}),
        ("ingest_datasheet", {"component_code": "123456789012", "file_name": None}),
        ("get_ingestion_status", {"document_id": ""}),
        ("get_ingestion_status", {"document_id": "doc-1", "extra": True}),
        ("get_document_outline", {"document_id": "doc-1", "limit": "10"}),
        ("get_document_outline", {"document_id": "doc-1", "limit": True}),
        ("get_document_outline", {"document_id": "doc-1", "limit": 201}),
        ("get_document_outline", {"document_id": "doc-1", "cursor": None}),
        ("read_document_sections", {"document_id": "doc-1", "section_ids": []}),
        ("read_document_sections", {"document_id": "doc-1", "section_ids": ["s1", "s1"]}),
        ("search_evidence", {"document_id": "doc-1", "queries": []}),
        (
            "search_evidence",
            {"document_id": "doc-1", "queries": [{"query_id": "q1", "query": "v", "limit": "10"}]},
        ),
        (
            "search_evidence",
            {
                "document_id": "doc-1",
                "queries": [{"query_id": "q1", "query": "v", "filters": None}],
            },
        ),
        (
            "search_evidence",
            {"document_id": "doc-1", "queries": [{"query_id": "q1", "query": "v"}] * 2},
        ),
        ("get_document_artifact", {"document_id": "doc-1", "artifact_type": "exe"}),
    ],
)
async def test_invalid_inputs_remain_protocol_errors(tmp_path, name, arguments, database):
    from mcp.shared.exceptions import MCPError

    async with Client(create_mcp_server(fixed_state=_state(tmp_path, database))) as client:
        with pytest.raises(MCPError) as error:
            await client.call_tool_mcp(name, arguments)
    assert error.value.error.code == -32602


async def test_generated_contract_is_current_and_retains_metadata():
    import yaml

    from datasheet_agent.mcp.contract import contract_path, render_contract
    from datasheet_agent.mcp.metadata import CONTRACT_HEADER

    rendered = await render_contract()
    assert contract_path().read_text(encoding="utf-8") == rendered
    assert rendered.startswith(CONTRACT_HEADER)
    assert {
        key: value for key, value in load_contract().items() if key != "tools"
    } == yaml.safe_load(CONTRACT_HEADER)


async def test_stdio_transport_discovers_tools(tmp_path):
    import sys

    from fastmcp.client.transports import StdioTransport

    # An isolated process exercises the real stdio wire without external dependencies.
    script = tmp_path / "stdio_server.py"
    script.write_text(
        "from datasheet_agent.mcp.server import create_mcp_server\n"
        "create_mcp_server(fixed_state=object()).run(transport='stdio', show_banner=False)\n",
        encoding="utf-8",
    )
    async with Client(StdioTransport(sys.executable, [str(script)]), timeout=10) as client:
        tools = await client.list_tools()
    assert {tool.name for tool in tools} == {tool["name"] for tool in load_contract()["tools"]}


@pytest.mark.parametrize("environment", ["development", "test", "production"])
async def test_http_auth_fallback_is_development_only(tmp_path, monkeypatch, environment, database):
    from datasheet_agent.adapters.zte_sso import LocalSSOCredentials
    from datasheet_agent.errors import AppError

    monkeypatch.delenv("coclaw_empno", raising=False)
    monkeypatch.delenv("coclaw_token", raising=False)
    calls = []

    class LocalSSO:
        async def get_credentials(self):
            calls.append("local")
            return LocalSSOCredentials("local-user", "local-token", "local-app")

    state = _state(tmp_path, database)
    state.settings.environment = environment
    state.local_sso_client = LocalSSO()
    if environment == "development":
        auth = await _auth(state, Headers({}))
        assert (auth.employee_number, auth.token, auth.app_code) == (
            "local-user",
            "local-token",
            "local-app",
        )
        assert calls == ["local"]
    else:
        with pytest.raises(AppError) as error:
            await _auth(state, Headers({}))
        assert error.value.status_code == 401
        assert calls == []

    # Complete explicit identity wins; partial identity never triggers fallback.
    auth = await _auth(
        state, Headers({"coclaw-empno": "explicit-user", "coclaw-token": "explicit-token"})
    )
    assert auth.employee_number == "explicit-user"
    with pytest.raises(AppError) as error:
        await _auth(state, Headers({"coclaw-empno": "explicit-user"}))
    assert error.value.status_code == 401
    assert len(calls) == (1 if environment == "development" else 0)


async def test_http_development_auth_prefers_environment(tmp_path, monkeypatch, database):
    monkeypatch.setenv("coclaw_empno", "environment-user")
    monkeypatch.setenv("coclaw_token", "environment-token")
    state = _state(tmp_path, database)
    state.settings.environment = "development"
    state.local_sso_client = None
    auth = await _auth(state, Headers({}))
    assert (auth.employee_number, auth.token) == ("environment-user", "environment-token")


async def test_http_local_sso_failure_is_auth_error(tmp_path, monkeypatch, database):
    from datasheet_agent.adapters.zte_sso import LocalSSOError
    from datasheet_agent.errors import AppError

    monkeypatch.delenv("coclaw_empno", raising=False)
    monkeypatch.delenv("coclaw_token", raising=False)

    class LocalSSO:
        async def get_credentials(self):
            raise LocalSSOError("connection refused")

    state = _state(tmp_path, database)
    state.settings.environment = "development"
    state.local_sso_client = LocalSSO()
    with pytest.raises(AppError) as error:
        await _auth(state, Headers({}))
    assert error.value.status_code == 401
    assert "local SSO" in error.value.message
