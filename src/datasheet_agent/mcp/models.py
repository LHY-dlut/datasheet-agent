"""Typed response models for the knowledge base MCP contract."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field

from datasheet_agent.datasheets.service import CandidateModelSource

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
    DOCUMENT_COMPONENT_CONFLICT = "DOCUMENT_COMPONENT_CONFLICT"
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
    brand_name: str = ""
    model_sources: list[CandidateModelSource] = Field(default_factory=list)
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
    component_code: ComponentCode | None = None
    mineru_task_id: str | None
    status: DocumentLifecycleStatus
    reused: bool


class IngestionArtifacts(DTOModel):
    """Which parsed artifacts currently exist for a document."""

    markdown: bool
    result_package: bool
    middle_json: bool
    structured_content: bool
    images: bool
    chunks: bool


class IngestionStatusResult(DTOModel):
    """Output of ``get_ingestion_status``."""

    trace_id: str
    document_id: str
    component_code: ComponentCode | None = None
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
    footnotes: list[str] = Field(default_factory=list)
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
    footnotes: list[str] = Field(default_factory=list)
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
    STRUCTURED_CONTENT = "structured_content"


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


# Parameter extraction tool ----------------------------------------------------


class ParameterRawValuesDTO(DTOModel):
    min: str | None = None
    typ: str | None = None
    max: str | None = None
    nominal: str | None = None
    unit: str | None = None


class ParameterNormalizedValuesDTO(DTOModel):
    min: float | None = None
    typ: float | None = None
    max: float | None = None
    nominal: float | None = None
    expression_min: str | None = None
    expression_typ: str | None = None
    expression_max: str | None = None
    expression_nominal: str | None = None
    unit: str | None = None


class ParameterFactEvidenceDTO(DTOModel):
    chunk_id: str
    page: int | None = Field(default=None, ge=1)
    bbox: BBox | None = None
    section_id: str | None = None
    section_title: str | None = None
    quote: str = ""


class ParameterFactDTO(DTOModel):
    """One extracted, versioned, evidence-grounded parameter fact."""

    fact_id: str
    document_id: str
    artifact_version: str
    component_code: ComponentCode | None = None
    parameter_key: str
    parameter_name: str
    raw_name: str | None = None
    raw_symbol: str | None = None
    section_domain: str
    status: str
    value_type: str
    raw_values: ParameterRawValuesDTO
    normalized_values: ParameterNormalizedValuesDTO
    conditions: dict[str, str] = Field(default_factory=dict)
    raw_condition_text: str = ""
    applicable_mpn: list[str] = Field(default_factory=list)
    package: str | None = None
    footnotes: list[str] = Field(default_factory=list)
    evidence: list[ParameterFactEvidenceDTO] = Field(default_factory=list)
    conflict: bool = False
    warnings: list[str] = Field(default_factory=list)
    extraction_method: str
    schema_version: str
    extractor_version: str
    created_at: datetime
    updated_at: datetime


class DocumentExtractionItemDTO(DTOModel):
    document_id: str
    source_name: str = ""
    component_code: ComponentCode | None = None
    revision: str | None = None
    artifact_version: str | None = None
    status: str
    cached: bool = False
    facts: list[ParameterFactDTO] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    error: str | None = None


class ExtractDatasheetParametersResult(DTOModel):
    """Output of ``extract_datasheet_parameters``."""

    trace_id: str
    job_id: str
    status: str
    document_ids: list[str]
    profile_id: str | None = None
    parameter_keys: list[str]
    results: list[DocumentExtractionItemDTO] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    error: str | None = None
