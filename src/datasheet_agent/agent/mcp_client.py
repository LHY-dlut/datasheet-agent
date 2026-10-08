"""Typed MCP client port for the datasheet knowledge base.

The agent never talks to arbitrary tool names: every knowledge base capability
is exposed as one explicit async method that validates the MCP
``structuredContent`` against the DTOs in :mod:`datasheet_agent.agent.models`.
Each call opens a fresh Streamable HTTP session, initializes it, and carries
``x-request-id`` plus the optional delegated SRM (``coclaw-*``) headers.

Delegated tokens live only in memory for the duration of a call; they are
redacted from every exception message produced here and never logged.
"""

from __future__ import annotations

import json
import re
import sys
import uuid
from collections.abc import AsyncIterator, Mapping, Sequence
from contextlib import asynccontextmanager
from typing import Any, Protocol, TypeVar

import httpx2
from mcp import types
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.exceptions import MCPError
from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError

from datasheet_agent.config import Settings

from .models import (
    ArtifactType,
    DocumentArtifactResult,
    DocumentOutlineResult,
    DomainErrorCode,
    DomainErrorPayload,
    DTOModel,
    EvidenceDetailResult,
    EvidenceQuery,
    IngestDatasheetResult,
    IngestionStatusResult,
    ResolveDatasheetResult,
    SearchEvidenceResult,
    SearchMode,
    SectionElementType,
    SectionReadResult,
)

T = TypeVar("T", bound=DTOModel)

REQUIRED_TOOLS: frozenset[str] = frozenset(
    {
        "resolve_datasheet",
        "ingest_datasheet",
        "get_ingestion_status",
        "search_evidence",
        "get_evidence",
        "get_document_outline",
        "read_document_sections",
    }
)
"""Tools the phase-1 agent depends on; ``validate_tools`` fails without them."""

ALLOWED_TOOLS: frozenset[str] = REQUIRED_TOOLS | {"get_document_artifact"}
"""Hard whitelist: the client refuses to call anything else."""

_COMPONENT_CODE_PATTERN = re.compile(r"^[0-9]{12}$")
_MAX_SEARCH_QUERIES = 8
_MAX_SECTION_IDS = 20


def _redact_secrets(text: str, secrets: Sequence[str]) -> str:
    """Replace every occurrence of each secret with a masked marker."""
    redacted = text
    for secret in secrets:
        if secret:
            redacted = redacted.replace(secret, "***")
    return redacted


if sys.version_info >= (3, 11):
    _BaseExceptionGroup = BaseExceptionGroup  # noqa: F821 - builtin since 3.11
else:  # pragma: no cover - anyio installs the backport on Python 3.10
    from exceptiongroup import BaseExceptionGroup as _BaseExceptionGroup


def _unwrap_tool_error_group(exc: BaseException) -> MCPToolError | None:
    """Return the original error when ``exc`` wraps only MCP tool errors.

    ``streamable_http_client`` drives its transports inside anyio task groups,
    so an error raised by a tool call within the session context surfaces as
    nested ``ExceptionGroup`` layers instead of the original exception. Plain
    ``except`` clauses never match a group, which misclassified typed domain
    errors (for example NOT_FOUND) as session-establishment failures.
    """
    if not isinstance(exc, _BaseExceptionGroup):
        return None
    leaves: list[BaseException] = []
    pending: list[BaseException] = [exc]
    while pending:
        current = pending.pop()
        if isinstance(current, _BaseExceptionGroup):
            pending.extend(current.exceptions)
        else:
            leaves.append(current)
    if not leaves or not all(isinstance(leaf, MCPToolError) for leaf in leaves):
        return None
    first = leaves[0]
    assert isinstance(first, MCPToolError)
    return first


class MCPToolError(Exception):
    """A knowledge base MCP call failed at transport, protocol or schema level.

    The message never contains delegated tokens.
    """


class MCPSchemaViolation(MCPToolError):
    """The server returned success content that fails the contract DTO."""


class MCPDomainError(MCPToolError):
    """The server reported a typed domain error (``isError`` + JSON payload)."""

    def __init__(
        self,
        *,
        tool: str,
        code: DomainErrorCode,
        message: str,
        retryable: bool,
        details: Mapping[str, Any],
        trace_id: str,
    ) -> None:
        self.tool = tool
        self.code = code
        self.message = message
        self.retryable = retryable
        self.details = dict(details)
        self.trace_id = trace_id
        super().__init__(f"{tool} failed with {code.value}: {message} (trace_id={trace_id})")


class MCPAuthHeaders(BaseModel):
    """Delegated SRM identity for one call chain.

    Kept in memory only; ``SecretStr`` keeps the token out of repr output.
    ``http_headers()`` is the single place the token materializes, so its
    result must be handed to the transport and never logged or persisted.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    coclaw_empno: str = Field(min_length=1)
    coclaw_token: SecretStr = Field(min_length=1)
    coclaw_appcode: str = ""

    def http_headers(self) -> dict[str, str]:
        return {
            "coclaw-empno": self.coclaw_empno,
            "coclaw-token": self.coclaw_token.get_secret_value(),
            "coclaw-appcode": self.coclaw_appcode,
        }


class KnowledgeBasePort(Protocol):
    """Capabilities the agent graph needs from the knowledge base service."""

    async def resolve_datasheet(
        self,
        component_code: str,
        *,
        auth: MCPAuthHeaders | None = None,
        request_id: str | None = None,
    ) -> ResolveDatasheetResult: ...

    async def ingest_datasheet(
        self,
        component_code: str,
        *,
        file_name: str | None = None,
        auth: MCPAuthHeaders | None = None,
        request_id: str | None = None,
    ) -> IngestDatasheetResult: ...

    async def get_ingestion_status(
        self,
        document_id: str,
        *,
        auth: MCPAuthHeaders | None = None,
        request_id: str | None = None,
    ) -> IngestionStatusResult: ...

    async def search_evidence(
        self,
        document_id: str,
        queries: Sequence[EvidenceQuery | Mapping[str, Any]],
        *,
        mode: SearchMode = SearchMode.HYBRID,
        rerank: bool = True,
        auth: MCPAuthHeaders | None = None,
        request_id: str | None = None,
    ) -> SearchEvidenceResult: ...

    async def get_evidence(
        self,
        chunk_id: str,
        *,
        expected_document_id: str | None = None,
        auth: MCPAuthHeaders | None = None,
        request_id: str | None = None,
    ) -> EvidenceDetailResult: ...

    async def get_document_outline(
        self,
        document_id: str,
        *,
        cursor: str | None = None,
        limit: int | None = None,
        auth: MCPAuthHeaders | None = None,
        request_id: str | None = None,
    ) -> DocumentOutlineResult: ...

    async def read_document_sections(
        self,
        document_id: str,
        section_ids: Sequence[str],
        *,
        element_types: Sequence[SectionElementType | str] | None = None,
        cursor: str | None = None,
        limit: int | None = None,
        auth: MCPAuthHeaders | None = None,
        request_id: str | None = None,
    ) -> SectionReadResult: ...

    async def get_document_artifact(
        self,
        document_id: str,
        artifact_type: ArtifactType | str,
        *,
        auth: MCPAuthHeaders | None = None,
        request_id: str | None = None,
    ) -> DocumentArtifactResult: ...

    async def validate_tools(
        self,
        *,
        auth: MCPAuthHeaders | None = None,
        request_id: str | None = None,
    ) -> list[str]: ...


class StreamableHTTPKnowledgeBaseClient:
    """Knowledge base port over a Streamable HTTP MCP endpoint.

    One MCP session (initialize included) is created per call so that request
    headers such as ``x-request-id`` and the delegated ``coclaw-*`` identity
    apply to exactly one logical call. Tool names are constrained to
    ``ALLOWED_TOOLS`` and every success result must be a dict-valued
    ``structuredContent`` that validates as the tool's DTO.
    """

    def __init__(self, url: str, *, timeout_seconds: float = 60.0) -> None:
        self._url = url
        self._timeout_seconds = timeout_seconds

    @classmethod
    def from_settings(cls, settings: Settings) -> StreamableHTTPKnowledgeBaseClient:
        if settings.agent_mcp_url is None:
            raise ValueError("settings.agent_mcp_url is not configured")
        return cls(str(settings.agent_mcp_url), timeout_seconds=settings.agent_mcp_timeout_seconds)

    def __repr__(self) -> str:
        return (
            f"{type(self).__name__}(url={self._url!r}, timeout_seconds={self._timeout_seconds!r})"
        )

    @asynccontextmanager
    async def _session(
        self, *, auth: MCPAuthHeaders | None, request_id: str
    ) -> AsyncIterator[ClientSession]:
        headers = {"x-request-id": request_id}
        if auth is not None:
            headers.update(auth.http_headers())
        secrets = _secrets(auth)
        timeout = httpx2.Timeout(self._timeout_seconds)
        try:
            async with (
                httpx2.AsyncClient(headers=headers, timeout=timeout) as http,
                streamable_http_client(self._url, http_client=http) as (
                    read_stream,
                    write_stream,
                ),
                ClientSession(
                    read_stream,
                    write_stream,
                    read_timeout_seconds=self._timeout_seconds,
                ) as session,
            ):
                await session.initialize()
                yield session
        except MCPToolError:
            raise
        except Exception as exc:
            tool_error = _unwrap_tool_error_group(exc)
            if tool_error is not None:
                raise tool_error from None
            raise MCPToolError(
                _redact_secrets(
                    f"cannot establish MCP session with knowledge base: {exc!r}", secrets
                )
            ) from exc

    async def _call_tool(
        self,
        session: ClientSession,
        tool: str,
        arguments: Mapping[str, Any],
        output_model: type[T],
        *,
        secrets: Sequence[str] = (),
    ) -> T:
        if tool not in ALLOWED_TOOLS:
            raise MCPToolError(f"tool {tool!r} is not in the agent MCP whitelist")
        try:
            result = await session.call_tool(tool, dict(arguments))
        except MCPError as exc:
            raise MCPToolError(
                _redact_secrets(f"knowledge base rejected {tool} call: {exc}", secrets)
            ) from exc
        except Exception as exc:
            raise MCPToolError(
                _redact_secrets(f"MCP call to {tool} failed: {exc!r}", secrets)
            ) from exc
        if not isinstance(result, types.CallToolResult):
            raise MCPToolError(f"{tool} returned an unsupported result type")
        if result.is_error:
            raise _domain_error(tool, result, secrets)
        structured = result.structured_content
        if not isinstance(structured, dict):
            raise MCPToolError(f"{tool} returned success without structuredContent")
        try:
            return output_model.model_validate(structured)
        except ValidationError as exc:
            raise MCPSchemaViolation(
                _redact_secrets(
                    f"{tool} structuredContent failed schema validation: {exc}", secrets
                )
            ) from exc

    async def _invoke(
        self,
        tool: str,
        arguments: Mapping[str, Any],
        output_model: type[T],
        *,
        auth: MCPAuthHeaders | None,
        request_id: str | None,
    ) -> T:
        async with self._session(
            auth=auth, request_id=request_id if request_id else uuid.uuid4().hex
        ) as session:
            return await self._call_tool(
                session, tool, arguments, output_model, secrets=_secrets(auth)
            )

    async def resolve_datasheet(
        self,
        component_code: str,
        *,
        auth: MCPAuthHeaders | None = None,
        request_id: str | None = None,
    ) -> ResolveDatasheetResult:
        _check_component_code(component_code)
        return await self._invoke(
            "resolve_datasheet",
            {"component_code": component_code},
            ResolveDatasheetResult,
            auth=auth,
            request_id=request_id,
        )

    async def ingest_datasheet(
        self,
        component_code: str,
        *,
        file_name: str | None = None,
        auth: MCPAuthHeaders | None = None,
        request_id: str | None = None,
    ) -> IngestDatasheetResult:
        _check_component_code(component_code)
        arguments: dict[str, Any] = {"component_code": component_code}
        if file_name is not None:
            arguments["file_name"] = file_name
        return await self._invoke(
            "ingest_datasheet", arguments, IngestDatasheetResult, auth=auth, request_id=request_id
        )

    async def get_ingestion_status(
        self,
        document_id: str,
        *,
        auth: MCPAuthHeaders | None = None,
        request_id: str | None = None,
    ) -> IngestionStatusResult:
        return await self._invoke(
            "get_ingestion_status",
            {"document_id": document_id},
            IngestionStatusResult,
            auth=auth,
            request_id=request_id,
        )

    async def search_evidence(
        self,
        document_id: str,
        queries: Sequence[EvidenceQuery | Mapping[str, Any]],
        *,
        mode: SearchMode = SearchMode.HYBRID,
        rerank: bool = True,
        auth: MCPAuthHeaders | None = None,
        request_id: str | None = None,
    ) -> SearchEvidenceResult:
        if not 1 <= len(queries) <= _MAX_SEARCH_QUERIES:
            raise ValueError(
                f"search_evidence requires 1..{_MAX_SEARCH_QUERIES} queries, got {len(queries)}"
            )
        payloads = [_validated_query_payload(item) for item in queries]
        query_ids = [payload["query_id"] for payload in payloads]
        duplicates = sorted({q for q in query_ids if query_ids.count(q) > 1})
        if duplicates:
            raise ValueError(f"search_evidence query_id values must be unique: {duplicates}")
        resolved_mode = mode if isinstance(mode, SearchMode) else SearchMode(mode)
        return await self._invoke(
            "search_evidence",
            {
                "document_id": document_id,
                "queries": payloads,
                "mode": resolved_mode.value,
                "rerank": rerank,
            },
            SearchEvidenceResult,
            auth=auth,
            request_id=request_id,
        )

    async def get_evidence(
        self,
        chunk_id: str,
        *,
        expected_document_id: str | None = None,
        auth: MCPAuthHeaders | None = None,
        request_id: str | None = None,
    ) -> EvidenceDetailResult:
        arguments: dict[str, Any] = {"chunk_id": chunk_id}
        if expected_document_id is not None:
            arguments["expected_document_id"] = expected_document_id
        return await self._invoke(
            "get_evidence", arguments, EvidenceDetailResult, auth=auth, request_id=request_id
        )

    async def get_document_outline(
        self,
        document_id: str,
        *,
        cursor: str | None = None,
        limit: int | None = None,
        auth: MCPAuthHeaders | None = None,
        request_id: str | None = None,
    ) -> DocumentOutlineResult:
        arguments = _paginated_arguments(document_id, cursor=cursor, limit=limit)
        return await self._invoke(
            "get_document_outline",
            arguments,
            DocumentOutlineResult,
            auth=auth,
            request_id=request_id,
        )

    async def read_document_sections(
        self,
        document_id: str,
        section_ids: Sequence[str],
        *,
        element_types: Sequence[SectionElementType | str] | None = None,
        cursor: str | None = None,
        limit: int | None = None,
        auth: MCPAuthHeaders | None = None,
        request_id: str | None = None,
    ) -> SectionReadResult:
        ids = list(section_ids)
        if not 1 <= len(ids) <= _MAX_SECTION_IDS:
            raise ValueError(
                f"read_document_sections requires 1..{_MAX_SECTION_IDS} section_ids, got {len(ids)}"
            )
        if len(set(ids)) != len(ids):
            raise ValueError("read_document_sections section_ids must be unique")
        arguments: dict[str, Any] = {"document_id": document_id, "section_ids": ids}
        if element_types is not None:
            arguments["element_types"] = [_element_type_value(item) for item in element_types]
        if cursor is not None:
            arguments["cursor"] = cursor
        if limit is not None:
            arguments["limit"] = limit
        return await self._invoke(
            "read_document_sections", arguments, SectionReadResult, auth=auth, request_id=request_id
        )

    async def get_document_artifact(
        self,
        document_id: str,
        artifact_type: ArtifactType | str,
        *,
        auth: MCPAuthHeaders | None = None,
        request_id: str | None = None,
    ) -> DocumentArtifactResult:
        return await self._invoke(
            "get_document_artifact",
            {
                "document_id": document_id,
                "artifact_type": _artifact_type_value(artifact_type),
            },
            DocumentArtifactResult,
            auth=auth,
            request_id=request_id,
        )

    async def validate_tools(
        self,
        *,
        auth: MCPAuthHeaders | None = None,
        request_id: str | None = None,
    ) -> list[str]:
        """Run ``tools/list`` and verify all :data:`REQUIRED_TOOLS` are offered.

        Returns the discovered tool names; raises :class:`MCPToolError` when a
        required tool is missing so the agent can refuse to start.
        """
        secrets = _secrets(auth)
        async with self._session(
            auth=auth, request_id=request_id if request_id else uuid.uuid4().hex
        ) as session:
            try:
                result = await session.list_tools()
            except MCPError as exc:
                raise MCPToolError(_redact_secrets(f"tools/list failed: {exc}", secrets)) from exc
        names = [tool.name for tool in result.tools]
        missing = sorted(REQUIRED_TOOLS - set(names))
        if missing:
            raise MCPToolError(
                f"knowledge base MCP endpoint is missing required tools: {', '.join(missing)}"
            )
        return names


def _secrets(auth: MCPAuthHeaders | None) -> list[str]:
    if auth is None:
        return []
    return [auth.coclaw_token.get_secret_value()]


def _element_type_value(item: SectionElementType | str) -> str:
    resolved = item if isinstance(item, SectionElementType) else SectionElementType(item)
    return resolved.value


def _artifact_type_value(item: ArtifactType | str) -> str:
    resolved = item if isinstance(item, ArtifactType) else ArtifactType(item)
    return resolved.value


def _check_component_code(component_code: str) -> None:
    if not _COMPONENT_CODE_PATTERN.match(component_code):
        raise ValueError(f"component_code must be a 12-digit company code, got {component_code!r}")


def _validated_query_payload(item: EvidenceQuery | Mapping[str, Any]) -> dict[str, Any]:
    query = item if isinstance(item, EvidenceQuery) else EvidenceQuery.model_validate(item)
    return query.model_dump(mode="json", exclude_none=True)


def _paginated_arguments(
    document_id: str, *, cursor: str | None, limit: int | None
) -> dict[str, Any]:
    arguments: dict[str, Any] = {"document_id": document_id}
    if cursor is not None:
        arguments["cursor"] = cursor
    if limit is not None:
        arguments["limit"] = limit
    return arguments


def _domain_error(
    tool: str, result: types.CallToolResult, secrets: Sequence[str]
) -> MCPDomainError:
    text = ""
    if len(result.content) == 1 and isinstance(result.content[0], types.TextContent):
        text = result.content[0].text
    try:
        payload = DomainErrorPayload.model_validate(json.loads(text))
    except (json.JSONDecodeError, ValidationError) as exc:
        raise MCPToolError(
            _redact_secrets(
                f"{tool} returned an error result without a valid domain error payload: "
                f"{text[:200]}",
                secrets,
            )
        ) from exc
    return MCPDomainError(
        tool=tool,
        code=payload.code,
        message=_redact_secrets(payload.message, secrets),
        retryable=payload.retryable,
        details=payload.details,
        trace_id=payload.trace_id,
    )


# Static protocol conformance check: fails mypy if the client drifts from the
# port the agent graph depends on.
_port_check: type[KnowledgeBasePort] = StreamableHTTPKnowledgeBaseClient
