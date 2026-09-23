"""Unit tests for the agent's typed MCP client.

A fake ``ClientSession`` exercises tool dispatch, DTO validation and domain
error handling; a monkeypatched ``streamable_http_client`` proves header and
timeout handling without network I/O.
"""

from __future__ import annotations

import json
from contextlib import asynccontextmanager
from typing import Any

import pytest
from mcp import types

from datasheet_agent.agent import mcp_client
from datasheet_agent.agent.mcp_client import (
    MCPAuthHeaders,
    MCPDomainError,
    MCPSchemaViolation,
    MCPToolError,
    StreamableHTTPKnowledgeBaseClient,
)
from datasheet_agent.agent.models import (
    DocumentOutlineResult,
    DomainErrorCode,
    EvidenceQuery,
    ResolveDatasheetResult,
    SearchMode,
)
from datasheet_agent.config import Settings

TOKEN = "tok-DO-NOT-LEAK-9f1e"

OUTLINE_PAYLOAD: dict[str, Any] = {
    "trace_id": "trace-1",
    "document_id": "doc-1",
    "revision": None,
    "artifact_version": "abc123",
    "sections": [
        {
            "section_id": "sec-1",
            "parent_section_id": None,
            "title": "Electrical Characteristics",
            "level": 2,
            "page_from": 12,
            "page_to": 14,
            "element_counts": {
                "text": 3,
                "table": 1,
                "image": 0,
                "code_block": 0,
                "equation": 0,
            },
        }
    ],
    "truncated": True,
    "next_cursor": "cursor-2",
}

SEARCH_PAYLOAD: dict[str, Any] = {
    "trace_id": "trace-2",
    "document_id": "doc-1",
    "revision": "Rev. A",
    "artifact_version": "abc123",
    "results": [
        {
            "query_id": "q1",
            "evidence": [
                {
                    "chunk_id": "chunk-1",
                    "excerpt": "VIH min 1.2 V",
                    "page": 12,
                    "section_id": "sec-1",
                    "section_title": "Electrical Characteristics",
                    "element_type": "table_row",
                    "rerank_score": 0.98,
                    "truncated": False,
                }
            ],
            "truncated": False,
        }
    ],
}


class FakeSession:
    """Minimal stand-in for ``ClientSession`` used by ``_call_tool``."""

    def __init__(
        self,
        result: types.CallToolResult | None = None,
        *,
        tools: list[types.Tool] | None = None,
        error: Exception | None = None,
    ) -> None:
        self.result = result
        self.tools = list(tools or [])
        self.error = error
        self.calls: list[dict[str, Any]] = []

    async def call_tool(self, name: str, arguments: Any = None, **_kwargs: Any) -> Any:
        self.calls.append({"name": name, "arguments": arguments})
        if self.error is not None:
            raise self.error
        return self.result

    async def initialize(self) -> None:
        pass

    async def list_tools(self, *_args: Any, **_kwargs: Any) -> types.ListToolsResult:
        return types.ListToolsResult(tools=self.tools)


def _ok(payload: dict[str, Any]) -> types.CallToolResult:
    return types.CallToolResult(structuredContent=payload, content=[])


def _domain_error_result(payload: dict[str, Any]) -> types.CallToolResult:
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=json.dumps(payload))],
        isError=True,
    )


def _patch_session(monkeypatch: pytest.MonkeyPatch, session: FakeSession) -> None:
    @asynccontextmanager
    async def _fake_session(
        self: StreamableHTTPKnowledgeBaseClient, *, auth: Any, request_id: str
    ) -> Any:
        yield session

    monkeypatch.setattr(StreamableHTTPKnowledgeBaseClient, "_session", _fake_session)


def _fake_tools(names: list[str]) -> list[types.Tool]:
    return [types.Tool(name=name, inputSchema={"type": "object"}) for name in names]


def _client() -> StreamableHTTPKnowledgeBaseClient:
    return StreamableHTTPKnowledgeBaseClient("http://127.0.0.1:9/mcp", timeout_seconds=5.0)


# --- 工具发现 -----------------------------------------------------------------


async def test_validate_tools_returns_discovered_names(monkeypatch: pytest.MonkeyPatch) -> None:
    names = sorted(mcp_client.ALLOWED_TOOLS)
    session = FakeSession(tools=_fake_tools(names))
    _patch_session(monkeypatch, session)

    discovered = await _client().validate_tools(request_id="r-1")

    assert discovered == names


async def test_validate_tools_fails_when_required_tool_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    names = [name for name in sorted(mcp_client.ALLOWED_TOOLS) if name != "search_evidence"]
    session = FakeSession(tools=_fake_tools(names))
    _patch_session(monkeypatch, session)

    with pytest.raises(MCPToolError, match="search_evidence"):
        await _client().validate_tools()


# --- 成功路径与 DTO 校验 -------------------------------------------------------


async def test_get_document_outline_success_validates_dto(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = FakeSession(result=_ok(OUTLINE_PAYLOAD))
    _patch_session(monkeypatch, session)

    result = await _client().get_document_outline("doc-1", cursor="c1", limit=50, request_id="r-1")

    assert isinstance(result, DocumentOutlineResult)
    assert result.sections[0].section_id == "sec-1"
    assert result.sections[0].element_counts.table == 1
    assert result.truncated is True
    assert result.next_cursor == "cursor-2"
    assert session.calls == [
        {
            "name": "get_document_outline",
            "arguments": {"document_id": "doc-1", "cursor": "c1", "limit": 50},
        }
    ]


async def test_search_evidence_builds_ordered_arguments(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = FakeSession(result=_ok(SEARCH_PAYLOAD))
    _patch_session(monkeypatch, session)

    result = await _client().search_evidence(
        "doc-1",
        [
            EvidenceQuery(query_id="q1", query="EN 高电平阈值"),
            {"query_id": "q2", "query": "thermal resistance", "limit": 5},
        ],
        mode=SearchMode.BM25,
        rerank=False,
    )

    assert result.results[0].query_id == "q1"
    assert result.results[0].evidence[0].rerank_score == pytest.approx(0.98)
    assert session.calls == [
        {
            "name": "search_evidence",
            "arguments": {
                "document_id": "doc-1",
                "queries": [
                    {"query_id": "q1", "query": "EN 高电平阈值", "limit": 10},
                    {"query_id": "q2", "query": "thermal resistance", "limit": 5},
                ],
                "mode": "bm25",
                "rerank": False,
            },
        }
    ]


# --- 领域错误 -----------------------------------------------------------------


def _patch_transport_with_taskgroup(
    monkeypatch: pytest.MonkeyPatch, session: FakeSession
) -> None:
    """Exercise the real ``_session`` exit path against a fake transport.

    ``fake_client_session`` mimics anyio's TaskGroup: an exception raised in
    the session body (the caller's tool call) leaves the context manager as a
    doubly nested ``ExceptionGroup`` instead of the original exception.
    """

    @asynccontextmanager
    async def fake_streamable_http_client(
        url: str, *, http_client: Any = None, terminate_on_close: bool = True
    ) -> Any:
        yield None, None, None

    @asynccontextmanager
    async def fake_client_session(*_args: Any, **_kwargs: Any) -> Any:
        try:
            yield session
        except BaseException as exc:
            raise mcp_client._BaseExceptionGroup(
                "unhandled errors in a TaskGroup",
                [mcp_client._BaseExceptionGroup("unhandled errors in a TaskGroup", [exc])],
            ) from exc

    monkeypatch.setattr(mcp_client, "streamable_http_client", fake_streamable_http_client)
    monkeypatch.setattr(mcp_client, "ClientSession", fake_client_session)


async def test_domain_error_wrapped_by_taskgroup_is_unwrapped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = FakeSession(
        result=_domain_error_result(
            {
                "code": "NOT_FOUND",
                "message": "document not found",
                "retryable": False,
                "trace_id": "trace-10",
            }
        )
    )
    _patch_transport_with_taskgroup(monkeypatch, session)

    with pytest.raises(MCPDomainError) as exc_info:
        await _client().get_ingestion_status("005100800007")

    error = exc_info.value
    assert error.code is DomainErrorCode.NOT_FOUND
    assert "cannot establish MCP session" not in str(error)


async def test_handshake_failure_wrapped_by_taskgroup_keeps_session_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class BrokenHandshakeSession(FakeSession):
        async def initialize(self) -> None:
            raise RuntimeError("handshake rejected")

    _patch_transport_with_taskgroup(monkeypatch, BrokenHandshakeSession())

    with pytest.raises(MCPToolError, match="cannot establish MCP session") as exc_info:
        await _client().get_ingestion_status("doc-1")

    assert not isinstance(exc_info.value, MCPDomainError)
    assert "handshake rejected" in str(exc_info.value)


def test_unwrap_tool_error_group_rules() -> None:
    group = mcp_client._BaseExceptionGroup
    tool_error = MCPToolError("plain tool failure")
    nested = group("tg", [group("tg", [tool_error])])

    assert mcp_client._unwrap_tool_error_group(nested) is tool_error
    assert mcp_client._unwrap_tool_error_group(tool_error) is None
    assert mcp_client._unwrap_tool_error_group(group("tg", [tool_error, ValueError("x")])) is None


async def test_domain_error_raises_typed_exception(monkeypatch: pytest.MonkeyPatch) -> None:
    session = FakeSession(
        result=_domain_error_result(
            {
                "code": "EVIDENCE_NOT_FOUND",
                "message": "chunk not found",
                "retryable": False,
                "details": {"chunk_id": "missing"},
                "trace_id": "trace-9",
            }
        )
    )
    _patch_session(monkeypatch, session)

    with pytest.raises(MCPDomainError) as exc_info:
        await _client().get_evidence("missing", expected_document_id="doc-1")

    error = exc_info.value
    assert isinstance(error, MCPToolError)
    assert error.code is DomainErrorCode.EVIDENCE_NOT_FOUND
    assert error.retryable is False
    assert error.details == {"chunk_id": "missing"}
    assert error.trace_id == "trace-9"
    assert error.tool == "get_evidence"
    assert session.calls[0]["arguments"] == {
        "chunk_id": "missing",
        "expected_document_id": "doc-1",
    }


async def test_domain_error_with_unknown_code_is_contract_violation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = FakeSession(
        result=_domain_error_result(
            {"code": "SOMETHING_ELSE", "message": "boom", "retryable": True, "trace_id": "t"}
        )
    )
    _patch_session(monkeypatch, session)

    with pytest.raises(MCPToolError) as exc_info:
        await _client().get_ingestion_status("doc-1")

    assert not isinstance(exc_info.value, MCPDomainError)


async def test_error_result_without_json_payload(monkeypatch: pytest.MonkeyPatch) -> None:
    session = FakeSession(
        result=types.CallToolResult(
            content=[types.TextContent(type="text", text="plain failure")], isError=True
        )
    )
    _patch_session(monkeypatch, session)

    with pytest.raises(MCPToolError, match="domain error payload"):
        await _client().get_ingestion_status("doc-1")


# --- structuredContent 与 Schema 校验 ------------------------------------------


async def test_success_without_structured_content_is_rejected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = FakeSession(
        result=types.CallToolResult(content=[types.TextContent(type="text", text="ok")])
    )
    _patch_session(monkeypatch, session)

    with pytest.raises(MCPToolError, match="structuredContent"):
        await _client().get_document_outline("doc-1")


async def test_structured_content_schema_violations_are_typed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for payload in (
        {**OUTLINE_PAYLOAD, "sections": "not-a-list"},
        {**OUTLINE_PAYLOAD, "unexpected_field": 1},
    ):
        session = FakeSession(result=_ok(payload))
        _patch_session(monkeypatch, session)

        with pytest.raises(MCPSchemaViolation) as exc_info:
            await _client().get_document_outline("doc-1")

        assert isinstance(exc_info.value, MCPToolError)


# --- 白名单与查询限制 -----------------------------------------------------------


async def test_whitelist_blocks_non_contract_tools() -> None:
    session = FakeSession()
    client = _client()

    with pytest.raises(MCPToolError, match="whitelist"):
        await client._call_tool(session, "ask_datasheet", {}, ResolveDatasheetResult)

    assert session.calls == []


async def test_search_evidence_enforces_query_count_and_uniqueness(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = FakeSession(result=_ok(SEARCH_PAYLOAD))
    _patch_session(monkeypatch, session)
    client = _client()

    with pytest.raises(ValueError, match="1..8"):
        await client.search_evidence("doc-1", [])
    with pytest.raises(ValueError, match="1..8"):
        await client.search_evidence(
            "doc-1", [{"query_id": f"q{i}", "query": "x"} for i in range(9)]
        )
    with pytest.raises(ValueError, match="unique"):
        await client.search_evidence(
            "doc-1", [{"query_id": "q", "query": "a"}, {"query_id": "q", "query": "b"}]
        )

    assert session.calls == []


async def test_component_code_is_validated_before_transport(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = FakeSession()
    _patch_session(monkeypatch, session)

    with pytest.raises(ValueError, match="12-digit"):
        await _client().resolve_datasheet("TPS5430")

    assert session.calls == []


async def test_section_ids_are_validated_before_transport(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = FakeSession()
    _patch_session(monkeypatch, session)
    client = _client()

    with pytest.raises(ValueError, match="section_ids"):
        await client.read_document_sections("doc-1", [])
    with pytest.raises(ValueError, match="unique"):
        await client.read_document_sections("doc-1", ["sec-1", "sec-1"])

    assert session.calls == []


# --- 请求头透传与超时 ------------------------------------------------------------


def _capture_transport(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    captured: dict[str, Any] = {}

    @asynccontextmanager
    async def fake_streamable_http_client(
        url: str, *, http_client: Any = None, terminate_on_close: bool = True
    ) -> Any:
        captured["url"] = url
        captured["headers"] = dict(http_client.headers)
        captured["timeout"] = http_client.timeout
        raise RuntimeError("abort after capture")
        yield  # unreachable; keeps this an async generator function

    monkeypatch.setattr(mcp_client, "streamable_http_client", fake_streamable_http_client)
    return captured


async def test_request_headers_and_timeout_reach_transport(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured = _capture_transport(monkeypatch)
    auth = MCPAuthHeaders(coclaw_empno="100001", coclaw_token=TOKEN, coclaw_appcode="agent-app")

    with pytest.raises(MCPToolError):
        await _client().get_ingestion_status("doc-1", auth=auth, request_id="req-42")

    assert captured["url"] == "http://127.0.0.1:9/mcp"
    headers = captured["headers"]
    assert headers["x-request-id"] == "req-42"
    assert headers["coclaw-empno"] == "100001"
    assert headers["coclaw-token"] == TOKEN
    assert headers["coclaw-appcode"] == "agent-app"
    assert captured["timeout"].read == 5.0


async def test_generated_request_id_without_auth(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = _capture_transport(monkeypatch)

    with pytest.raises(MCPToolError):
        await _client().get_ingestion_status("doc-1")

    assert captured["headers"]["x-request-id"]
    assert not [name for name in captured["headers"] if name.startswith("coclaw-")]


# --- token 脱敏 -----------------------------------------------------------------


def test_auth_headers_repr_masks_token() -> None:
    auth = MCPAuthHeaders(coclaw_empno="100001", coclaw_token=TOKEN, coclaw_appcode="app")

    assert TOKEN not in repr(auth)
    assert TOKEN not in str(auth)
    assert TOKEN not in repr(_client())


def test_redact_secrets_replaces_every_occurrence() -> None:
    assert mcp_client._redact_secrets(f"a {TOKEN} b {TOKEN}", [TOKEN]) == "a *** b ***"
    assert mcp_client._redact_secrets("clean text", []) == "clean text"


async def test_transport_exception_never_leaks_token(monkeypatch: pytest.MonkeyPatch) -> None:
    session = FakeSession(error=RuntimeError(f"post failed while sending {TOKEN}"))
    _patch_session(monkeypatch, session)
    auth = MCPAuthHeaders(coclaw_empno="100001", coclaw_token=TOKEN)

    with pytest.raises(MCPToolError) as exc_info:
        await _client().get_ingestion_status("doc-1", auth=auth)

    assert TOKEN not in str(exc_info.value)
    assert TOKEN not in repr(exc_info.value)


async def test_domain_error_message_is_redacted(monkeypatch: pytest.MonkeyPatch) -> None:
    session = FakeSession(
        result=_domain_error_result(
            {
                "code": "ACCESS_DENIED",
                "message": f"delegation rejected for {TOKEN}",
                "retryable": False,
                "trace_id": "t-1",
            }
        )
    )
    _patch_session(monkeypatch, session)
    auth = MCPAuthHeaders(coclaw_empno="100001", coclaw_token=TOKEN)

    with pytest.raises(MCPDomainError) as exc_info:
        await _client().resolve_datasheet("123456789012", auth=auth)

    assert TOKEN not in str(exc_info.value)
    assert TOKEN not in exc_info.value.message


# --- settings 装配 ---------------------------------------------------------------


def test_from_settings_reads_url_and_timeout() -> None:
    settings = Settings(
        _env_file=None,
        agent_mcp_url="http://127.0.0.1:8001/mcp",
        agent_mcp_timeout_seconds=12.5,
    )

    client = StreamableHTTPKnowledgeBaseClient.from_settings(settings)

    assert client._url == "http://127.0.0.1:8001/mcp"
    assert client._timeout_seconds == 12.5


def test_from_settings_requires_configured_url() -> None:
    with pytest.raises(ValueError, match="agent_mcp_url"):
        StreamableHTTPKnowledgeBaseClient.from_settings(Settings(_env_file=None))
