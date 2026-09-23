"""Strongly typed DTOs shared by the agent and its knowledge base MCP client.

The models mirror the published MCP contract in ``doc/mcp-tools.yaml`` and are
deliberately independent from the knowledge service internals: nothing in this
module may import from ``qa``, ``reading`` or ``ingestion.repository``, so the
agent package only couples to the contract, never to the implementation.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field

# Contract identifiers --------------------------------------------------------

_COMPONENT_CODE_PATTERN = r"^[0-9]{12}$"
_SHA256_PATTERN = r"^[0-9a-f]{64}$"


class DTOModel(BaseModel):
    """Base model for MCP wire data: unknown fields are always rejected."""

    model_config = ConfigDict(extra="forbid")


ComponentCode = Annotated[str, Field(pattern=_COMPONENT_CODE_PATTERN)]
"""Company 12-digit component code used to resolve SRM datasheets."""

BBox = Annotated[list[float], Field(min_length=4, max_length=4)]
"""PDF bounding box as ``[x0, y0, x1, y1]`` in page coordinates."""


class DomainErrorCode(str, Enum):
    """Stable domain error codes from the MCP error contract."""

    INVALID_REQUEST = "INVALID_REQUEST"
    NOT_FOUND = "NOT_FOUND"
    DOCUMENT_NOT_READY = "DOCUMENT_NOT_READY"
    AMBIGUOUS_DOCUMENT = "AMBIGUOUS_DOCUMENT"
    EVIDENCE_NOT_FOUND = "EVIDENCE_NOT_FOUND"
    ACCESS_DENIED = "ACCESS_DENIED"
    STALE_ARTIFACT = "STALE_ARTIFACT"
    PAYLOAD_TOO_LARGE = "PAYLOAD_TOO_LARGE"
    RATE_LIMITED = "RATE_LIMITED"
    DEPENDENCY_UNAVAILABLE = "DEPENDENCY_UNAVAILABLE"
    INTERNAL_ERROR = "INTERNAL_ERROR"


class DomainErrorPayload(DTOModel):
    """JSON payload carried by ``CallToolResult.isError`` text content."""

    code: DomainErrorCode
    message: str
    retryable: bool
    details: dict[str, Any] = Field(default_factory=dict)
    trace_id: str


# Shared response fields ------------------------------------------------------


class DocumentScopedResult(DTOModel):
    """Fields shared by every tool result scoped to one document version."""

    trace_id: str
    document_id: str
    revision: str | None
    artifact_version: str


# resolve_datasheet -----------------------------------------------------------


class DatasheetFileType(str, Enum):
    PDF = "PDF"
    DOCX = "DOCX"
    DOC = "DOC"


class DatasheetCandidate(DTOModel):
    """One SRM datasheet candidate for a component code."""

    material_code: str
    item_uuid: str
    brand_style: str
    item_name: str
    file_name: str
    file_type: DatasheetFileType
    file_size: int = Field(ge=0)
    ingestible: bool


class ResolveDatasheetResult(DTOModel):
    """Output of ``resolve_datasheet``."""

    trace_id: str
    component_code: ComponentCode
    total_count: int = Field(ge=0)
    candidates: list[DatasheetCandidate]


# ingest_datasheet / get_ingestion_status --------------------------------------


class DocumentLifecycleStatus(str, Enum):
    """Ingestion lifecycle states shared by ingest and status tools."""

    LEGACY = "legacy"
    UPLOADED = "uploaded"
    PARSING = "parsing"
    PARSED = "parsed"
    NORMALIZING = "normalizing"
    NORMALIZED = "normalized"
    INDEXING = "indexing"
    READY = "ready"
    FAILED = "failed"


class IngestDatasheetResult(DTOModel):
    """Output of ``ingest_datasheet``."""

    trace_id: str
    document_id: str
    mineru_task_id: str | None
    status: DocumentLifecycleStatus
    reused: bool


class IngestionArtifacts(DTOModel):
    """Which parsed artifacts currently exist for a document."""

    markdown: bool
    result_package: bool
    middle_json: bool
    content_list: bool
    images: bool
    chunks: bool


class IngestionStatusResult(DTOModel):
    """Output of ``get_ingestion_status``."""

    trace_id: str
    document_id: str
    status: DocumentLifecycleStatus
    mineru_task_id: str | None
    remote_status: str | None
    attempts: int = Field(ge=0)
    chunk_count: int | None = Field(default=None, ge=0)
    error: str | None
    artifacts: IngestionArtifacts
    updated_at: datetime


# search_evidence --------------------------------------------------------------


class SearchMode(str, Enum):
    HYBRID = "hybrid"
    BM25 = "bm25"
    VECTOR = "vector"


class SectionElementType(str, Enum):
    """Element types used by outline counts, section filters and blocks."""

    TEXT = "text"
    TABLE = "table"
    IMAGE = "image"
    CODE_BLOCK = "code_block"
    EQUATION = "equation"


class SearchQueryFilters(DTOModel):
    """Optional per-query narrowing filters (contract phase 1)."""

    section_ids: list[str] = Field(default_factory=list, max_length=50)
    element_types: list[SectionElementType] = Field(default_factory=list)
    page_from: int | None = Field(default=None, ge=1)
    page_to: int | None = Field(default=None, ge=1)
    applicable_mpn: str | None = None


class EvidenceQuery(DTOModel):
    """One atomic query inside a ``search_evidence`` request.

    ``query_id`` must be unique within a request; results keep input order.
    """

    query_id: str = Field(min_length=1, max_length=128)
    query: str = Field(min_length=1, max_length=4000)
    filters: SearchQueryFilters | None = None
    cursor: str | None = None
    limit: int = Field(default=10, ge=1, le=50)


class EvidenceHit(DTOModel):
    """One ranked evidence excerpt returned by ``search_evidence``."""

    chunk_id: str
    excerpt: str
    page: int | None = Field(ge=1)
    section_id: str | None
    section_title: str | None = None
    element_type: str
    bm25_score: float | None = None
    vector_score: float | None = None
    fusion_score: float | None = None
    rerank_score: float | None = None
    truncated: bool = False


class QueryEvidenceResult(DTOModel):
    """Evidence list for one ``query_id`` of a ``search_evidence`` request."""

    query_id: str
    evidence: list[EvidenceHit]
    truncated: bool
    next_cursor: str | None = None


class SearchEvidenceResult(DocumentScopedResult):
    """Output of ``search_evidence``; results follow the input query order."""

    results: list[QueryEvidenceResult] = Field(min_length=1)


# get_evidence -----------------------------------------------------------------


class EvidenceDetail(DTOModel):
    """Fully expanded evidence content for one chunk."""

    chunk_id: str
    content: str
    conditions: dict[str, Any] = Field(default_factory=dict)
    page: int | None = Field(default=None, ge=1)
    bbox: BBox | None = None
    section_id: str | None = None
    section_title: str | None = None
    element_type: str
    applicable_mpn: list[str] = Field(default_factory=list)
    source_uri: str | None = None


class EvidenceDetailResult(DocumentScopedResult):
    """Output of ``get_evidence``."""

    evidence: EvidenceDetail


# get_document_outline ----------------------------------------------------------


class ElementCounts(DTOModel):
    """Element totals of one outline section."""

    text: int = Field(ge=0)
    table: int = Field(ge=0)
    image: int = Field(ge=0)
    code_block: int = Field(ge=0)
    equation: int = Field(ge=0)


class OutlineSection(DTOModel):
    """One entry of the document outline with a stable section id."""

    section_id: str
    parent_section_id: str | None = None
    title: str
    level: int = Field(ge=1)
    page_from: int | None = Field(default=None, ge=1)
    page_to: int | None = Field(default=None, ge=1)
    element_counts: ElementCounts


class DocumentOutlineResult(DocumentScopedResult):
    """Output of ``get_document_outline``."""

    sections: list[OutlineSection]
    truncated: bool
    next_cursor: str | None = None


# read_document_sections --------------------------------------------------------


class SectionBlock(DTOModel):
    """One ordered content block inside a section read."""

    block_id: str
    chunk_id: str | None = None
    element_id: str | None = None
    section_id: str
    sequence: int = Field(ge=0)
    element_type: SectionElementType
    content: str
    page: int | None = Field(default=None, ge=1)
    bbox: BBox | None = None


class SectionReadResult(DocumentScopedResult):
    """Output of ``read_document_sections``."""

    blocks: list[SectionBlock]
    truncated: bool
    next_cursor: str | None = None


# get_document_artifact ---------------------------------------------------------


class ArtifactType(str, Enum):
    PDF = "pdf"
    MARKDOWN = "markdown"
    RESULT_PACKAGE = "result_package"
    MIDDLE_JSON = "middle_json"
    CONTENT_LIST = "content_list"


class ArtifactResource(DTOModel):
    """Short-lived controlled resource reference for one artifact."""

    uri: str
    name: str | None = None
    mime_type: str
    size_bytes: int | None = Field(default=None, ge=0)
    sha256: str | None = Field(default=None, pattern=_SHA256_PATTERN)
    expires_at: datetime | None = None


class DocumentArtifactResult(DocumentScopedResult):
    """Output of ``get_document_artifact``."""

    artifact_type: ArtifactType
    resource: ArtifactResource


__all__ = [
    "ArtifactResource",
    "ArtifactType",
    "BBox",
    "ComponentCode",
    "DatasheetCandidate",
    "DatasheetFileType",
    "DocumentArtifactResult",
    "DocumentLifecycleStatus",
    "DocumentOutlineResult",
    "DocumentScopedResult",
    "DomainErrorCode",
    "DomainErrorPayload",
    "DTOModel",
    "ElementCounts",
    "EvidenceDetail",
    "EvidenceDetailResult",
    "EvidenceHit",
    "EvidenceQuery",
    "IngestDatasheetResult",
    "IngestionArtifacts",
    "IngestionStatusResult",
    "OutlineSection",
    "QueryEvidenceResult",
    "ResolveDatasheetResult",
    "SearchMode",
    "SearchQueryFilters",
    "SectionBlock",
    "SectionElementType",
    "SectionReadResult",
]
