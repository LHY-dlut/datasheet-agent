from __future__ import annotations

import argparse
import asyncio
import hashlib
import io
import json
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import quote, unquote, urlparse

import uvicorn
from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from starlette.applications import Starlette
from starlette.routing import Route

from datasheet_agent.adapters.srm import SRMAuth, SRMError
from datasheet_agent.adapters.zte_sso import credentials_from_environment
from datasheet_agent.api.documents import response_for
from datasheet_agent.api.srm import _candidate, _query
from datasheet_agent.domain import ElementType
from datasheet_agent.errors import AppError, ErrorCode
from datasheet_agent.ingestion.repository import DocumentRepository
from datasheet_agent.ingestion.storage import UploadValidationError
from datasheet_agent.main import create_app
from datasheet_agent.qa import SearchBatchQuery
from datasheet_agent.reading import ReadingError
from datasheet_agent.reading.catalog import element_block_kind
from datasheet_agent.reading.service import section_title_for
from datasheet_agent.retrieval import RetrievalMode

from .contract import contract_tools, load_contract

_MIME_TYPES = {
    "pdf": "application/pdf",
    "markdown": "text/markdown",
    "result_package": "application/zip",
    "middle_json": "application/json",
    "content_list": "application/json",
}
_PATH_FIELDS = {
    "pdf": "source_path",
    "markdown": "markdown_path",
    "result_package": "artifact_path",
    "middle_json": "middle_json_path",
    "content_list": "content_list_path",
}


def _error(
    code: str, message: str, trace_id: str, details: dict[str, Any] | None = None
) -> types.CallToolResult:
    payload = {
        "code": code,
        "message": message,
        "retryable": code in {"DEPENDENCY_UNAVAILABLE", "RATE_LIMITED", "INTERNAL_ERROR"},
        "details": details or {},
        "trace_id": trace_id,
    }
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=json.dumps(payload, ensure_ascii=False))],
        isError=True,
    )


def _bbox(value: Any) -> list[float] | None:
    return None if value is None else [value.x0, value.y0, value.x1, value.y1]


def _state(server: Server[Any, Any], fixed_state: Any | None) -> Any:
    return fixed_state if fixed_state is not None else server.request_context.lifespan_context


def _repository(state: Any) -> DocumentRepository:
    return DocumentRepository(state.settings.database_path)


async def _auth(state: Any, headers: Any | None = None) -> SRMAuth:
    if headers is not None:
        employee_number = headers.get("coclaw-empno")
        token = headers.get("coclaw-token")
        if employee_number and token:
            return SRMAuth(employee_number, token, headers.get("coclaw-appcode", ""))
        if employee_number or token:
            raise AppError(
                code=ErrorCode.UNAUTHORIZED,
                message="coclaw-empno and coclaw-token headers must be provided together",
                status_code=401,
            )
        raise AppError(
            code=ErrorCode.UNAUTHORIZED,
            message="coclaw-empno and coclaw-token headers are required",
            status_code=401,
        )
    credentials = credentials_from_environment()
    if (
        credentials is None
        and state.settings.environment == "development"
        and state.local_sso_client
    ):
        credentials = await state.local_sso_client.get_credentials()
    if credentials is None:
        raise AppError(
            code=ErrorCode.UNAUTHORIZED, message="SRM credentials are required", status_code=401
        )
    return SRMAuth(credentials.employee_number, credentials.token, credentials.app_code)


def _artifact_path(document: Any, artifact_type: str) -> Path:
    path = getattr(document, _PATH_FIELDS[artifact_type])
    if path is None or not Path(path).is_file():
        raise ReadingError(kind="not_found", message="requested artifact is not available")
    resolved = Path(path).resolve()
    if artifact_type != "pdf" and document.chunks_path is not None:
        root = Path(document.chunks_path).resolve().parent
        if not resolved.is_relative_to(root):
            raise ReadingError(kind="invalid", message="artifact path escapes document storage")
    return resolved


def create_mcp_server(*, fixed_state: Any | None = None) -> Server[Any, Any]:
    contract = load_contract()

    @asynccontextmanager
    async def lifespan(_server: Server[Any, Any]) -> AsyncIterator[Any]:
        if fixed_state is not None:
            yield fixed_state
            return
        app = create_app(enable_agent=False)
        async with app.router.lifespan_context(app):
            yield app.state

    server: Server[Any, Any] = Server(
        "datasheet-knowledge-base", version=contract["contractVersion"], lifespan=lifespan
    )

    @server.list_tools()  # type: ignore[no-untyped-call, untyped-decorator]
    async def list_tools() -> list[types.Tool]:
        return contract_tools(contract)

    @server.call_tool()  # type: ignore[untyped-decorator]
    async def call_tool(
        name: str, arguments: dict[str, Any]
    ) -> types.CallToolResult | dict[str, Any]:
        request = server.request_context.request
        headers = getattr(request, "headers", None)
        trace_id = headers.get("x-request-id") if headers is not None else None
        trace_id = trace_id or uuid.uuid4().hex
        state = _state(server, fixed_state)
        try:
            result = await _dispatch(name, arguments, state, trace_id, headers=headers)
            return result
        except ReadingError as exc:
            code = {
                "not_found": "NOT_FOUND",
                "not_ready": "DOCUMENT_NOT_READY",
                "stale": "STALE_ARTIFACT",
                "invalid": "INVALID_REQUEST",
            }.get(exc.kind, "INTERNAL_ERROR")
            return _error(code, exc.message, trace_id, exc.details)
        except AppError as exc:
            code = {
                401: "ACCESS_DENIED",
                403: "ACCESS_DENIED",
                404: "NOT_FOUND",
                409: "AMBIGUOUS_DOCUMENT",
                413: "PAYLOAD_TOO_LARGE",
                422: "INVALID_REQUEST",
                429: "RATE_LIMITED",
                502: "DEPENDENCY_UNAVAILABLE",
                503: "DEPENDENCY_UNAVAILABLE",
            }.get(exc.status_code, "INTERNAL_ERROR")
            return _error(code, exc.message, trace_id, exc.details)
        except (SRMError, UploadValidationError) as exc:
            return _error("DEPENDENCY_UNAVAILABLE", str(exc), trace_id)
        except Exception:
            return _error("INTERNAL_ERROR", "internal MCP adapter error", trace_id)

    @server.read_resource()  # type: ignore[no-untyped-call, untyped-decorator]
    async def read_resource(uri: Any) -> bytes:
        parsed = urlparse(str(uri))
        if parsed.scheme != "datasheet" or parsed.netloc != "artifact":
            raise ValueError("unsupported resource URI")
        parts = [unquote(item) for item in parsed.path.strip("/").split("/")]
        if len(parts) != 2 or parts[1] not in _PATH_FIELDS:
            raise ValueError("invalid artifact resource URI")
        state = _state(server, fixed_state)
        document = await asyncio.to_thread(_repository(state).get_document, parts[0])
        if document is None:
            raise ValueError("document not found")
        return await asyncio.to_thread(_artifact_path(document, parts[1]).read_bytes)

    return server


async def _dispatch(
    name: str,
    args: dict[str, Any],
    state: Any,
    trace_id: str,
    *,
    headers: Any | None = None,
) -> dict[str, Any]:
    repository = _repository(state)
    reading = state.reading_service
    if name == "resolve_datasheet":
        attachments = await _query(
            args["component_code"], state.srm_client, await _auth(state, headers)
        )
        candidate_payloads = [_candidate(item).model_dump(mode="json") for item in attachments]
        return {
            "trace_id": trace_id,
            "component_code": args["component_code"],
            "total_count": len(candidate_payloads),
            "candidates": candidate_payloads,
        }
    if name == "ingest_datasheet":
        auth = await _auth(state, headers)
        attachments = await _query(args["component_code"], state.srm_client, auth)
        pdf_candidates = [
            item
            for item in attachments
            if item.file_type == "PDF"
            and (not args.get("file_name") or item.file_name == args["file_name"])
        ]
        if not pdf_candidates:
            raise ReadingError(
                kind="not_found", message="no matching PDF datasheet was found in SRM"
            )
        if len(pdf_candidates) > 1:
            raise AppError(
                code=ErrorCode.CONFLICT,
                message="multiple PDF datasheets matched; file_name is required",
                status_code=409,
                details={"file_names": [item.file_name for item in pdf_candidates]},
            )
        downloaded = await state.srm_client.download(
            pdf_candidates[0], auth, max_bytes=state.settings.upload_max_bytes
        )
        document, reused = await state.ingestion_service.ingest_pdf(
            downloaded.file_name, "application/pdf", io.BytesIO(downloaded.body)
        )
        job = await state.ingestion_service.get_job(document.document_id)
        response = response_for(document, reused=reused, job=job)
        return {
            "trace_id": trace_id,
            "document_id": response.document_id,
            "mineru_task_id": response.mineru_task_id,
            "status": response.status.value,
            "reused": reused,
        }
    if name == "get_ingestion_status":
        document = await asyncio.to_thread(repository.get_document, args["document_id"])
        if document is None:
            raise ReadingError(kind="not_found", message="document not found")
        job = await asyncio.to_thread(repository.get_job, document.document_id)
        response = response_for(document, job=job)
        return {
            "trace_id": trace_id,
            "document_id": document.document_id,
            "status": document.status.value,
            "mineru_task_id": response.mineru_task_id,
            "remote_status": response.remote_status,
            "attempts": response.attempts,
            "chunk_count": document.chunk_count,
            "error": response.error,
            "artifacts": response.artifacts.model_dump(),
            "updated_at": document.updated_at.isoformat(),
        }
    if name == "get_document_outline":
        page = await asyncio.to_thread(
            reading.get_outline,
            args["document_id"],
            cursor=args.get("cursor"),
            limit=args.get("limit", 100),
        )
        return {
            "trace_id": trace_id,
            "document_id": page.document.document_id,
            "revision": page.document.revision,
            "artifact_version": page.artifact_version,
            "sections": [
                {
                    "section_id": s.section_id,
                    "parent_section_id": s.parent_section_id,
                    "title": s.title,
                    "level": s.level,
                    "page_from": s.page_from,
                    "page_to": s.page_to,
                    "element_counts": {
                        **{k: 0 for k in ("text", "table", "image", "code_block", "equation")},
                        **s.element_counts,
                    },
                }
                for s in page.sections
            ],
            "truncated": page.truncated,
            "next_cursor": page.next_cursor,
        }
    if name == "read_document_sections":
        page = await asyncio.to_thread(
            reading.read_sections,
            args["document_id"],
            section_ids=args["section_ids"],
            element_types=args.get("element_types"),
            cursor=args.get("cursor"),
            limit=args.get("limit", 50),
        )
        return {
            "trace_id": trace_id,
            "document_id": page.document.document_id,
            "revision": page.document.revision,
            "artifact_version": page.artifact_version,
            "blocks": [
                {
                    "block_id": b.chunk.chunk_id,
                    "chunk_id": b.chunk.chunk_id,
                    "element_id": None,
                    "section_id": b.section.section_id,
                    "sequence": b.entry.seq,
                    "element_type": element_block_kind(b.chunk.element_type),
                    "content": b.chunk.text,
                    "page": b.chunk.page,
                    "bbox": _bbox(b.chunk.bbox),
                }
                for b in page.blocks
            ],
            "truncated": page.truncated,
            "next_cursor": page.next_cursor,
        }
    if name == "get_evidence":
        detail = await asyncio.to_thread(
            reading.get_evidence,
            args["chunk_id"],
            expected_document_id=args.get("expected_document_id"),
        )
        chunk = detail.chunk
        return {
            "trace_id": trace_id,
            "document_id": detail.document.document_id,
            "revision": detail.document.revision,
            "artifact_version": detail.artifact_version,
            "evidence": {
                "chunk_id": chunk.chunk_id,
                "content": chunk.text,
                "conditions": {str(i): value for i, value in enumerate(chunk.conditions)},
                "page": chunk.page,
                "bbox": _bbox(chunk.bbox),
                "section_id": detail.section.section_id if detail.section else None,
                "section_title": section_title_for(detail.section),
                "element_type": element_block_kind(chunk.element_type),
                "applicable_mpn": chunk.applicable_mpn,
                "source_uri": None,
            },
        }
    if name == "search_evidence":
        if any(query.get("filters") or query.get("cursor") for query in args["queries"]):
            raise ReadingError(
                kind="invalid", message="search filters and cursors are not implemented"
            )
        page = await asyncio.to_thread(reading.get_outline, args["document_id"], limit=1)
        queries = [
            SearchBatchQuery(q["query_id"], q["query"], q.get("limit", 10)) for q in args["queries"]
        ]
        ranked = await state.qa_service.search_batch(
            args["document_id"],
            queries,
            mode=RetrievalMode(args.get("mode", "hybrid")),
            rerank=args.get("rerank", True),
        )
        results = []
        for query, nodes in zip(queries, ranked, strict=True):
            evidence = []
            for node in nodes:
                metadata = node.node.metadata
                text = node.node.get_content()
                excerpt = text[:1200]
                evidence.append(
                    {
                        "chunk_id": node.node.node_id,
                        "excerpt": excerpt,
                        "page": metadata.get("page"),
                        "section_id": metadata.get("section_id"),
                        "section_title": (metadata.get("heading_path") or [None])[-1],
                        "element_type": element_block_kind(
                            ElementType(metadata.get("element_type", "paragraph"))
                        ),
                        "bm25_score": metadata.get("bm25_score"),
                        "vector_score": metadata.get("vector_score"),
                        "fusion_score": metadata.get("rrf_score"),
                        "rerank_score": metadata.get("rerank_score"),
                        "truncated": len(excerpt) < len(text),
                    }
                )
            results.append(
                {
                    "query_id": query.query_id,
                    "evidence": evidence,
                    "truncated": False,
                    "next_cursor": None,
                }
            )
        return {
            "trace_id": trace_id,
            "document_id": page.document.document_id,
            "revision": page.document.revision,
            "artifact_version": page.artifact_version,
            "results": results,
        }
    if name == "get_document_artifact":
        document = await asyncio.to_thread(repository.get_document, args["document_id"])
        if document is None:
            raise ReadingError(kind="not_found", message="document not found")
        path = _artifact_path(document, args["artifact_type"])
        digest = await asyncio.to_thread(lambda: hashlib.sha256(path.read_bytes()).hexdigest())
        uri = f"datasheet://artifact/{quote(document.document_id, safe='')}/{args['artifact_type']}"
        return {
            "trace_id": trace_id,
            "document_id": document.document_id,
            "revision": document.revision,
            "artifact_version": digest[:16],
            "artifact_type": args["artifact_type"],
            "resource": {
                "uri": uri,
                "name": path.name,
                "mime_type": _MIME_TYPES[args["artifact_type"]],
                "size_bytes": path.stat().st_size,
                "sha256": digest,
                "expires_at": None,
            },
        }
    raise ReadingError(kind="invalid", message=f"unknown tool: {name}")


async def _run_stdio() -> None:
    server = create_mcp_server()
    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, server.create_initialization_options())


class _StreamableHTTPHandler:
    """Expose the SDK's ASGI callable through an exact Starlette route."""

    def __init__(self, manager: StreamableHTTPSessionManager) -> None:
        self._manager = manager

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        await self._manager.handle_request(scope, receive, send)


def _http_app(*, fixed_state: Any | None = None) -> Starlette:
    knowledge_app = create_app(enable_agent=False) if fixed_state is None else None
    shared_state = knowledge_app.state if knowledge_app is not None else fixed_state
    manager = StreamableHTTPSessionManager(create_mcp_server(fixed_state=shared_state))

    @asynccontextmanager
    async def lifespan(_app: Starlette) -> AsyncIterator[None]:
        if knowledge_app is None:
            async with manager.run():
                yield
            return
        # Streamable HTTP creates one MCP session per client connection. Keep
        # the expensive knowledge-base application alive at the HTTP server
        # level instead of rebuilding it for every session/tool call.
        async with knowledge_app.router.lifespan_context(knowledge_app), manager.run():
            yield

    return Starlette(
        routes=[
            Route(
                "/mcp",
                endpoint=_StreamableHTTPHandler(manager),
                methods=["GET", "POST", "DELETE"],
            )
        ],
        lifespan=lifespan,
    )


def run() -> None:
    parser = argparse.ArgumentParser(description="Datasheet MCP server")
    parser.add_argument("--transport", choices=("stdio", "streamable-http"), default="stdio")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8001)
    args = parser.parse_args()
    if args.transport == "stdio":
        asyncio.run(_run_stdio())
    else:
        uvicorn.run(_http_app(), host=args.host, port=args.port)
