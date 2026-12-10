from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from functools import wraps
from pathlib import Path
from typing import Annotated, Any, Literal, cast
from urllib.parse import quote

import uvicorn
from fastmcp import Context, FastMCP
from fastmcp.server.dependencies import get_http_request
from fastmcp.tools import Tool, ToolResult
from mcp import types
from pydantic import BaseModel, Field
from starlette.applications import Starlette

from datasheet_agent.adapters.srm import SRMAuth
from datasheet_agent.adapters.zte_sso import LocalSSOError, credentials_from_environment
from datasheet_agent.api.documents import response_for
from datasheet_agent.datasheets import ingest_datasheet, resolve_datasheet
from datasheet_agent.domain import ElementType
from datasheet_agent.errors import AppError, ErrorCode
from datasheet_agent.extraction.models import (
    ParameterDimension,
    ParameterSpec,
    SectionDomain,
)
from datasheet_agent.extraction.service import ExtractionService
from datasheet_agent.ingestion.repository import DocumentRepository
from datasheet_agent.mcp.models import (
    DocumentArtifactResult,
    DocumentOutlineResult,
    EvidenceDetailResult,
    ExtractDatasheetParametersResult,
    IngestDatasheetResult,
    IngestionStatusResult,
    ResolveDatasheetResult,
    SearchEvidenceResult,
    SectionReadResult,
)
from datasheet_agent.reading import ReadingError
from datasheet_agent.reading.catalog import element_block_kind
from datasheet_agent.reading.service import section_title_for
from datasheet_agent.retrieval import RetrievalMode
from datasheet_agent.retrieval.service import SearchBatchQuery

from .inputs import CustomParameterInput, EvidenceQueryInput
from .metadata import TOOL_METADATA
from .validation import ContractValidation

_MIME_TYPES = {
    "pdf": "application/pdf",
    "markdown": "text/markdown",
    "result_package": "application/zip",
    "middle_json": "application/json",
    "structured_content": "application/json",
}
_PATH_FIELDS = {
    "pdf": "source_path",
    "markdown": "markdown_path",
    "result_package": "artifact_path",
    "middle_json": "middle_json_path",
    "structured_content": "structured_content_path",
}


def _error(
    code: str, message: str, trace_id: str, details: dict[str, Any] | None = None
) -> ToolResult:
    payload = {
        "code": code,
        "message": message,
        "retryable": code in {"DEPENDENCY_UNAVAILABLE", "RATE_LIMITED", "INTERNAL_ERROR"},
        "details": details or {},
        "trace_id": trace_id,
    }
    return ToolResult(
        content=[types.TextContent(type="text", text=json.dumps(payload, ensure_ascii=False))],
        is_error=True,
    )


def _bbox(value: Any) -> list[float] | None:
    return None if value is None else [value.x0, value.y0, value.x1, value.y1]


def _repository(state: Any) -> DocumentRepository:
    return cast(DocumentRepository, state.repository)


def _extraction_service(state: Any) -> ExtractionService:
    service = getattr(state, "extraction_service", None)
    if service is None:
        raise AppError(
            code=ErrorCode.DEPENDENCY_UNAVAILABLE,
            message="parameter extraction service is not configured",
            status_code=503,
        )
    return cast(ExtractionService, service)


def _to_parameter_specs(
    custom_parameters: list[CustomParameterInput] | None,
) -> list[ParameterSpec] | None:
    if not custom_parameters:
        return None
    return [
        ParameterSpec(
            key=item.key,
            display_name=item.display_name,
            symbols=list(item.symbols or []),
            aliases=list(item.aliases or []),
            allowed_domains=[SectionDomain(d) for d in (item.allowed_domains or [])],
            excluded_domains=[SectionDomain(d) for d in (item.excluded_domains or [])],
            dimension=ParameterDimension(item.dimension),
            canonical_unit=item.canonical_unit,
            key_conditions=list(item.key_conditions or []),
            description=item.description,
        )
        for item in custom_parameters
    ]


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
        if state.settings.environment != "development":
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
        try:
            credentials = await state.local_sso_client.get_credentials()
        except LocalSSOError as exc:
            raise AppError(
                code=ErrorCode.UNAUTHORIZED,
                message="SRM credentials are unavailable from headers, environment, or local SSO",
                status_code=401,
            ) from exc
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


def _headers() -> Any | None:
    try:
        return get_http_request().headers
    except RuntimeError:
        return None


def _trace_id(headers: Any | None) -> str:
    return (headers.get("x-request-id") if headers is not None else None) or uuid.uuid4().hex


# Registration happens per server; these functions define the Python interface.
_TOOLS: list[tuple[str, type[BaseModel], Callable[..., Awaitable[Any]]]] = []


def _tool(name: str, output: type[BaseModel]) -> Callable[..., Any]:
    def decorate(fn: Callable[..., Awaitable[dict[str, Any]]]) -> Callable[..., Awaitable[Any]]:
        @wraps(fn)
        async def invoke(*args: Any, **kwargs: Any) -> Any:
            trace_id = _trace_id(_headers())
            try:
                result = await fn(*args, **kwargs)
                output.model_validate(result)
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
                if exc.code is ErrorCode.DOCUMENT_COMPONENT_CONFLICT:
                    code = "DOCUMENT_COMPONENT_CONFLICT"
                return _error(code, exc.message, trace_id, exc.details)
            except Exception:
                return _error("INTERNAL_ERROR", "internal MCP adapter error", trace_id)

        _TOOLS.append((name, output, invoke))
        return invoke

    return decorate


@_tool("resolve_datasheet", ResolveDatasheetResult)
async def resolve_datasheet_tool(
    *,
    component_code: Annotated[
        str, Field(pattern="^[0-9]{12}$", description="公司 12 位器件代码。")
    ],
    ctx: Context,
) -> dict[str, Any]:
    """根据公司 12 位器件代码查找当前用户可访问的 SRM 手册候选。 当前不支持按 MPN、Revision 或文档类型查询。"""  # noqa: E501
    state = ctx.lifespan_context["state"]
    headers = _headers()
    trace_id = _trace_id(headers)
    candidates = await resolve_datasheet(
        component_code, client=state.srm_client, auth=await _auth(state, headers)
    )
    return {
        "trace_id": trace_id,
        "component_code": component_code,
        "total_count": len(candidates),
        "candidates": [item.model_dump(mode="json") for item in candidates],
    }


@_tool("ingest_datasheet", IngestDatasheetResult)
async def ingest_datasheet_tool(
    *,
    component_code: Annotated[str, Field(pattern="^[0-9]{12}$")],
    file_name: Annotated[str, Field(min_length=1, max_length=500)] = None,  # type: ignore[assignment]
    ctx: Context,
) -> dict[str, Any]:
    """根据公司 12 位器件代码从 SRM 下载 PDF 并发起入库。候选多于一个时必须传入 resolve_datasheet 返回的 file_name。根据文件 SHA-256 复用已有文档：处理中或成功时返回当前状态，失败时自动启动重试并保留 document_id；reused 表示复用文档记录。 用户上传文件目前仍通过 REST POST /v1/documents 处理。"""  # noqa: E501
    state = ctx.lifespan_context["state"]
    headers = _headers()
    trace_id = _trace_id(headers)
    result = await ingest_datasheet(
        component_code,
        file_name=file_name,
        client=state.srm_client,
        ingestion=state.ingestion_service,
        auth=await _auth(state, headers),
        max_bytes=state.settings.upload_max_bytes,
    )
    return {
        "trace_id": trace_id,
        "document_id": result.document.document_id,
        "component_code": result.document.component_code,
        "mineru_task_id": result.job.task_id if result.job else None,
        "status": result.document.status.value,
        "reused": result.reused,
    }


@_tool("get_ingestion_status", IngestionStatusResult)
async def get_ingestion_status_tool(
    *,
    document_id: Annotated[str, Field(min_length=1)],
    ctx: Context,
) -> dict[str, Any]:
    """按 document_id 查询文档的解析、规范化和索引状态及错误信息。"""
    state = ctx.lifespan_context["state"]
    headers = _headers()
    trace_id = _trace_id(headers)
    repository = _repository(state)
    document = await asyncio.to_thread(repository.get_document, document_id)
    if document is None:
        raise ReadingError(kind="not_found", message="document not found")
    job = await asyncio.to_thread(repository.get_job, document.document_id)
    response = response_for(document, job=job)
    return {
        "trace_id": trace_id,
        "document_id": document.document_id,
        "component_code": document.component_code,
        "status": document.status.value,
        "mineru_task_id": response.mineru_task_id,
        "remote_status": response.remote_status,
        "attempts": response.attempts,
        "chunk_count": document.chunk_count,
        "error": response.error,
        "artifacts": response.artifacts.model_dump(),
        "updated_at": document.updated_at.isoformat(),
    }


@_tool("search_evidence", SearchEvidenceResult)
async def search_evidence_tool(
    *,
    document_id: Annotated[str, Field(min_length=1)],
    queries: Annotated[
        list[EvidenceQueryInput],
        Field(
            min_length=1,
            max_length=8,
            description="query_id 在同一请求内必须唯一，结果顺序与此数组一致。",
        ),
    ],
    mode: Literal["hybrid", "bm25", "vector"] = "hybrid",
    rerank: bool = True,
    ctx: Context,
) -> dict[str, Any]:
    """在指定文档内并发执行 1 至 8 个由 Agent 提供的原子查询。每个查询独立执行 BM25、向量或混合召回及可选 Rerank，结果按 query_id 分组且保持输入顺序； 工具不分解问题、不跨查询融合排名。如需完整原文、表格或定位，再调用 get_evidence。"""  # noqa: E501
    state = ctx.lifespan_context["state"]
    headers = _headers()
    trace_id = _trace_id(headers)
    reading = state.reading_service
    page = await asyncio.to_thread(reading.get_outline, document_id, limit=1)
    batch_queries = [SearchBatchQuery(q.query_id, q.query, q.limit) for q in queries]
    if state.retrieval_service is None:
        raise AppError(
            code=ErrorCode.DEPENDENCY_UNAVAILABLE,
            message="retrieval is not configured",
            status_code=503,
        )
    ranked = await state.retrieval_service.search_batch(
        document_id,
        batch_queries,
        mode=RetrievalMode(mode),
        rerank=rerank,
    )
    sections = await asyncio.to_thread(
        reading.locate_sections,
        document_id,
        [node.node.node_id for nodes in ranked for node in nodes],
        artifact_version=page.artifact_version,
    )
    results = []
    for query, nodes in zip(batch_queries, ranked, strict=True):
        evidence = []
        for node in nodes:
            metadata = node.node.metadata
            section = sections.get(node.node.node_id)
            text = node.node.get_content()
            excerpt = text[:1200]
            evidence.append(
                {
                    "chunk_id": node.node.node_id,
                    "excerpt": excerpt,
                    "page": metadata.get("page"),
                    "section_id": section.section_id if section else None,
                    "section_title": section.title
                    if section
                    else (metadata.get("heading_path") or [None])[-1],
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


@_tool("get_evidence", EvidenceDetailResult)
async def get_evidence_tool(
    *,
    chunk_id: Annotated[str, Field(min_length=1)],
    expected_document_id: Annotated[str, Field(min_length=1)] = None,  # type: ignore[assignment]
    ctx: Context,
) -> dict[str, Any]:
    """按 chunk_id 展开完整原文、条件、表格上下文、页码和 bbox，用于核对检索摘要和引用定位。"""
    state = ctx.lifespan_context["state"]
    headers = _headers()
    trace_id = _trace_id(headers)
    reading = state.reading_service
    detail = await asyncio.to_thread(
        reading.get_evidence,
        chunk_id,
        expected_document_id=expected_document_id,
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
            "footnotes": chunk.footnotes,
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


@_tool("get_document_outline", DocumentOutlineResult)
async def get_document_outline_tool(
    *,
    document_id: Annotated[str, Field(min_length=1)],
    cursor: str = None,  # type: ignore[assignment]
    limit: Annotated[int, Field(ge=1, le=200)] = 100,
    ctx: Context,
) -> dict[str, Any]:
    """分页返回文档的稳定章节 ID、层级、页码范围和元素数量，供全文任务建立完整的章节队列。"""
    state = ctx.lifespan_context["state"]
    headers = _headers()
    trace_id = _trace_id(headers)
    reading = state.reading_service
    page = await asyncio.to_thread(
        reading.get_outline,
        document_id,
        cursor=cursor or None,
        limit=limit,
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


@_tool("read_document_sections", SectionReadResult)
async def read_document_sections_tool(
    *,
    document_id: Annotated[str, Field(min_length=1)],
    section_ids: Annotated[
        list[Annotated[str, Field(min_length=1)]],
        Field(min_length=1, max_length=20, json_schema_extra={"uniqueItems": True}),
    ],
    element_types: Annotated[
        list[Literal["text", "table", "image", "code_block", "equation"]],
        Field(json_schema_extra={"uniqueItems": True}),
    ] = None,  # type: ignore[assignment]
    cursor: str = None,  # type: ignore[assignment]
    limit: Annotated[int, Field(ge=1, le=200)] = 50,
    ctx: Context,
) -> dict[str, Any]:
    """按章节 ID 和游标分页返回有序内容块。内容块携带元素 ID、类型、页码和引用信息， 可直接用于全文提取和覆盖检查。"""  # noqa: E501
    state = ctx.lifespan_context["state"]
    headers = _headers()
    trace_id = _trace_id(headers)
    reading = state.reading_service
    page = await asyncio.to_thread(
        reading.read_sections,
        document_id,
        section_ids=section_ids,
        element_types=element_types,
        cursor=cursor or None,
        limit=limit,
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
                "footnotes": b.chunk.footnotes,
                "page": b.chunk.page,
                "bbox": _bbox(b.chunk.bbox),
            }
            for b in page.blocks
        ],
        "truncated": page.truncated,
        "next_cursor": page.next_cursor,
    }


@_tool("get_document_artifact", DocumentArtifactResult)
async def get_document_artifact_tool(
    *,
    document_id: Annotated[str, Field(min_length=1)],
    artifact_type: Literal[
        "pdf", "markdown", "result_package", "middle_json", "structured_content"
    ],
    ctx: Context,
) -> dict[str, Any]:
    """获取原始 PDF、Markdown 或解析产物的短期受控 MCP 资源引用。该工具不直接返回大文件内容。"""
    state = ctx.lifespan_context["state"]
    headers = _headers()
    trace_id = _trace_id(headers)
    repository = _repository(state)
    document = await asyncio.to_thread(repository.get_document, document_id)
    if document is None:
        raise ReadingError(kind="not_found", message="document not found")
    path = _artifact_path(document, artifact_type)
    digest = await asyncio.to_thread(lambda: hashlib.sha256(path.read_bytes()).hexdigest())
    uri = f"datasheet://artifact/{quote(document.document_id, safe='')}/{artifact_type}"
    return {
        "trace_id": trace_id,
        "document_id": document.document_id,
        "revision": document.revision,
        "artifact_version": digest[:16],
        "artifact_type": artifact_type,
        "resource": {
            "uri": uri,
            "name": path.name,
            "mime_type": _MIME_TYPES[artifact_type],
            "size_bytes": path.stat().st_size,
            "sha256": digest,
            "expires_at": None,
        },
    }


@_tool("extract_datasheet_parameters", ExtractDatasheetParametersResult)
async def extract_datasheet_parameters_tool(
    *,
    job_id: Annotated[str, Field(min_length=1, max_length=64)] = None,  # type: ignore[assignment]
    document_ids: Annotated[
        list[Annotated[str, Field(min_length=1)]],
        Field(min_length=1, max_length=20, json_schema_extra={"uniqueItems": True}),
    ] = None,  # type: ignore[assignment]
    component_code: Annotated[str, Field(pattern="^[0-9]{12}$")] = None,  # type: ignore[assignment]
    profile_id: Annotated[str, Field(min_length=1, max_length=64)] = None,  # type: ignore[assignment]
    parameter_keys: Annotated[
        list[Annotated[str, Field(min_length=1, max_length=128)]],
        Field(min_length=1, max_length=50, json_schema_extra={"uniqueItems": True}),
    ] = None,  # type: ignore[assignment]
    parameter_names: Annotated[
        list[Annotated[str, Field(min_length=1, max_length=128)]],
        Field(min_length=1, max_length=50, json_schema_extra={"uniqueItems": True}),
    ] = None,  # type: ignore[assignment]
    custom_parameters: Annotated[
        list[CustomParameterInput],
        Field(min_length=1, max_length=30),
    ] = None,  # type: ignore[assignment]
    target_mpn: Annotated[str, Field(min_length=1, max_length=128)] = None,  # type: ignore[assignment]
    force_refresh: bool = False,
    wait_timeout_seconds: Annotated[float, Field(gt=0, le=300)] = 60.0,
    ctx: Context,
) -> dict[str, Any]:
    """对指定一份或多份已就绪手册抽取结构化参数，支持按模板、标准参数 key、自由参数名或自定义参数定义抽取，优先复用同版本缓存。传入 job_id 时改为查询已有任务状态与结果。"""  # noqa: E501
    state = ctx.lifespan_context["state"]
    trace_id = _trace_id(_headers())
    service = _extraction_service(state)
    if job_id is not None:
        job = await service.get_job(job_id)
        if job is None:
            raise AppError(
                code=ErrorCode.NOT_FOUND,
                message="parameter extraction job not found",
                status_code=404,
                details={"job_id": job_id},
            )
    else:
        job = await service.start_extraction(
            document_ids=document_ids,
            component_code=component_code,
            profile_id=profile_id,
            parameter_keys=parameter_keys,
            parameter_names=parameter_names,
            custom_parameters=_to_parameter_specs(custom_parameters),
            target_mpn=target_mpn,
            force_refresh=force_refresh,
            wait=True,
            wait_timeout_seconds=wait_timeout_seconds,
        )
    return {
        "trace_id": trace_id,
        "job_id": job.job_id,
        "status": job.status.value,
        "document_ids": job.document_ids,
        "profile_id": job.profile_id,
        "parameter_keys": job.parameter_keys,
        "results": [item.model_dump(mode="json") for item in job.results],
        "warnings": job.warnings,
        "error": job.error,
    }


def create_mcp_server(*, fixed_state: Any | None = None) -> FastMCP:
    @asynccontextmanager
    async def lifespan(_server: FastMCP) -> AsyncIterator[dict[str, Any]]:
        if fixed_state is not None:
            yield {"state": fixed_state}
            return
        from datasheet_agent.main import create_app

        app = create_app(mount_mcp=False)
        async with app.router.lifespan_context(app):
            yield {"state": app.state}

    server = FastMCP(
        "datasheet-knowledge-base",
        version="1.0.0-draft",
        lifespan=lifespan,
        strict_input_validation=True,
        middleware=[ContractValidation()],
    )
    for name, output, fn in _TOOLS:
        metadata = TOOL_METADATA[name]
        tool = Tool.from_function(
            fn,
            name=name,
            title=metadata["title"],
            annotations=metadata["annotations"],
            meta=metadata.get("_meta"),
            output_schema=output.model_json_schema(),
        )
        tool.parameters["additionalProperties"] = False
        server.add_tool(tool)

    @server.resource("datasheet://artifact/{document_id}/{artifact_type}")
    async def read_artifact(document_id: str, artifact_type: str, ctx: Context) -> bytes:
        if artifact_type not in _PATH_FIELDS:
            raise ValueError("invalid artifact resource URI")
        state = ctx.lifespan_context["state"]
        document = await asyncio.to_thread(_repository(state).get_document, document_id)
        if document is None:
            raise ValueError("document not found")
        return await asyncio.to_thread(_artifact_path(document, artifact_type).read_bytes)

    return server


def _http_app(*, fixed_state: Any | None = None) -> Starlette:
    return create_mcp_server(fixed_state=fixed_state).http_app(path="/mcp")


def run() -> None:
    parser = argparse.ArgumentParser(description="Datasheet MCP server")
    parser.add_argument("--transport", choices=("stdio", "streamable-http"), default="stdio")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8001)
    args = parser.parse_args()
    server = create_mcp_server()
    if args.transport == "stdio":
        server.run(transport="stdio", show_banner=False)
    else:
        uvicorn.run(server.http_app(path="/mcp"), host=args.host, port=args.port)
