"""Strongly typed DTOs shared by the agent and its knowledge base MCP client.

The models mirror the published MCP contract in ``doc/mcp-tools.yaml`` and are
deliberately independent from the knowledge service internals: nothing in this
module may import from ``qa``, ``reading`` or ``ingestion.repository``, so the
agent package only couples to the contract, never to the implementation.

The second half of the module adds the agent-side workflow models: task
planning, evidence, deterministic calculation records, coverage, the guarded
final answer, graph input/output and the structured LLM intermediate schemas.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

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


# Agent workflow: task planning -------------------------------------------------


class TaskType(str, Enum):
    """Agent task taxonomy; only P0 types are executable in phase 1."""

    LOCAL_FACT = "local_fact"
    PIN = "pin"
    CONDITION = "condition"
    CALCULATION = "calculation"
    REGISTER_DECODE = "register_decode"
    EXHAUSTIVE = "exhaustive"


class EvidenceRequirement(DTOModel):
    """One evidence slot the plan requires before an answer may be built."""

    requirement_id: str = Field(min_length=1, max_length=64)
    description: str = Field(min_length=1, max_length=1000)
    query: str = Field(min_length=1, max_length=4000)
    section_ids: list[str] = Field(default_factory=list, max_length=50)
    element_types: list[SectionElementType] = Field(default_factory=list)
    page_from: int | None = Field(default=None, ge=1)
    page_to: int | None = Field(default=None, ge=1)
    applicable_mpn: str | None = None
    optional: bool = False


class TaskPlan(DTOModel):
    """Planning output of ``plan_task``; doubles as the LLM schema."""

    task_type: TaskType
    reason: str = Field(default="", max_length=2000)
    sub_questions: list[str] = Field(default_factory=list, max_length=16)
    evidence_requirements: list[EvidenceRequirement] = Field(default_factory=list, max_length=8)
    needs_calculation: bool = False


# Agent workflow: evidence and document identity ---------------------------------


class DocumentOrigin(str, Enum):
    """How the run resolved the document it operates on."""

    DOCUMENT_ID = "document_id"
    COMPONENT_CODE = "component_code"


class AgentDocumentRef(DTOModel):
    """Pinned document identity: every evidence item must match it."""

    document_id: str = Field(min_length=1, max_length=200)
    revision: str | None = None
    artifact_version: str = Field(min_length=1, max_length=128)
    resolved_from: DocumentOrigin


class EvidenceOrigin(str, Enum):
    """Which knowledge base path produced an evidence item."""

    SEARCH = "search"
    GET_EVIDENCE = "get_evidence"
    SECTION_READ = "section_read"


class AgentEvidence(DTOModel):
    """One whitelisted evidence unit the final answer may cite."""

    chunk_id: str = Field(min_length=1, max_length=200)
    document_id: str = Field(min_length=1, max_length=200)
    revision: str | None = None
    artifact_version: str = Field(min_length=1, max_length=128)
    page: int | None = Field(default=None, ge=1)
    bbox: BBox | None = None
    section_id: str | None = None
    section_title: str | None = None
    element_type: str = Field(min_length=1, max_length=64)
    content: str = Field(min_length=1)
    applicable_mpn: list[str] = Field(default_factory=list)
    conditions: dict[str, Any] = Field(default_factory=dict)
    score: float | None = None
    matched_query_ids: list[str] = Field(default_factory=list)
    origin: EvidenceOrigin = EvidenceOrigin.SEARCH


class RequirementAssessment(DTOModel):
    """Per-requirement verdict of the evidence validation node."""

    requirement_id: str = Field(min_length=1, max_length=64)
    satisfied: bool
    refined_query: str | None = Field(default=None, min_length=1, max_length=4000)


class EvidenceRecommendation(str, Enum):
    """What the validation node wants to do about missing slots."""

    DONE = "done"
    REFETCH = "refetch"
    READ_SECTIONS = "read_sections"
    GIVE_UP = "give_up"


class EvidenceEvaluation(DTOModel):
    """LLM intermediate schema of ``validate_evidence``."""

    assessments: list[RequirementAssessment] = Field(default_factory=list, max_length=8)
    recommendation: EvidenceRecommendation = EvidenceRecommendation.DONE
    reason: str = Field(default="", max_length=2000)


# Agent workflow: deterministic calculations --------------------------------------


class CalculationErrorCode(str, Enum):
    """Stable error codes of the deterministic calculation engine."""

    INVALID_EXPRESSION = "INVALID_EXPRESSION"
    UNKNOWN_OPERAND = "UNKNOWN_OPERAND"
    DUPLICATE_OPERAND = "DUPLICATE_OPERAND"
    INVALID_NUMBER = "INVALID_NUMBER"
    INVALID_BASE = "INVALID_BASE"
    INVALID_BIT_RANGE = "INVALID_BIT_RANGE"
    DIVISION_BY_ZERO = "DIVISION_BY_ZERO"
    UNKNOWN_UNIT = "UNKNOWN_UNIT"
    INCOMPATIBLE_UNITS = "INCOMPATIBLE_UNITS"
    INVALID_INPUT_SOURCE = "INVALID_INPUT_SOURCE"
    INVALID_RANGE_BOUNDS = "INVALID_RANGE_BOUNDS"
    UNSUPPORTED_OPERATION = "UNSUPPORTED_OPERATION"


class CalculationInput(DTOModel):
    """One named operand of a calculation with a mandatory provenance source.

    ``source="evidence"`` requires ``evidence_id`` (a chunk id from this run's
    whitelist); ``source="user_input"`` marks values supplied by the question.
    """

    name: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")
    value: str = Field(min_length=1, max_length=200)
    unit: str | None = Field(default=None, max_length=32)
    source: Literal["evidence", "user_input"]
    evidence_id: str | None = Field(default=None, min_length=1, max_length=200)


class FormulaCalculation(DTOModel):
    """``expression`` over named operands; only ``+ - * /`` and unary signs."""

    operation: Literal["formula"]
    expression: str = Field(min_length=1, max_length=200)
    inputs: list[CalculationInput] = Field(min_length=1, max_length=16)
    result_unit: str | None = Field(default=None, max_length=32)


class UnitConversionCalculation(DTOModel):
    """Convert one input value between units of the same quantity family."""

    operation: Literal["unit_conversion"]
    input: CalculationInput
    from_unit: str = Field(min_length=1, max_length=32)
    to_unit: str = Field(min_length=1, max_length=32)


class RangeComparisonCalculation(DTOModel):
    """Compare one input value against optional lower/upper bounds."""

    operation: Literal["range_comparison"]
    input: CalculationInput
    lower: str | None = Field(default=None, min_length=1, max_length=200)
    upper: str | None = Field(default=None, min_length=1, max_length=200)
    lower_inclusive: bool = True
    upper_inclusive: bool = True


class ParseIntegerCalculation(DTOModel):
    """Parse an integer literal with optional base detection."""

    operation: Literal["parse_integer"]
    input: CalculationInput
    base: int | None = Field(default=None, ge=2, le=36)


class FormatBinaryCalculation(DTOModel):
    """Format an integer as zero-padded binary (two's complement with width)."""

    operation: Literal["format_binary"]
    input: CalculationInput
    width: int = Field(ge=1, le=64)


class ExtractBitsCalculation(DTOModel):
    """Extract one bit field from a register value literal."""

    operation: Literal["extract_bits"]
    input: CalculationInput
    bit_offset: int = Field(ge=0, le=63)
    bit_width: int = Field(ge=1, le=64)


CalculationRequest = Annotated[
    ExtractBitsCalculation
    | FormulaCalculation
    | FormatBinaryCalculation
    | ParseIntegerCalculation
    | RangeComparisonCalculation
    | UnitConversionCalculation,
    Field(discriminator="operation"),
]
"""One requested deterministic calculation, discriminated by ``operation``."""


class CalculationRecord(DTOModel):
    """Successful execution of one deterministic calculation."""

    calculation_id: str = Field(min_length=1, max_length=64)
    operation: str = Field(min_length=1, max_length=32)
    expression: str = Field(min_length=1, max_length=400)
    inputs: list[CalculationInput] = Field(default_factory=list, max_length=16)
    result: str = Field(min_length=1, max_length=400)
    result_unit: str | None = Field(default=None, max_length=32)
    detail: dict[str, Any] = Field(default_factory=dict)


class CalculationPlan(DTOModel):
    """LLM intermediate schema of ``calculate``."""

    calculations: list[CalculationRequest] = Field(default_factory=list, max_length=8)
    notes: str = Field(default="", max_length=2000)


# Agent workflow: coverage and the guarded answer --------------------------------


class Coverage(DTOModel):
    """What the run actually processed versus what it planned."""

    complete: bool
    planned_sections: list[str] = Field(default_factory=list, max_length=200)
    processed_sections: list[str] = Field(default_factory=list, max_length=200)
    omitted_sections: list[str] = Field(default_factory=list, max_length=200)
    evidence_requirements_total: int = Field(default=0, ge=0)
    evidence_requirements_met: int = Field(default=0, ge=0)
    retrieval_rounds: int = Field(default=0, ge=0)
    notes: list[str] = Field(default_factory=list, max_length=64)


class AnswerType(str, Enum):
    """Guarded answer disposition."""

    FINAL = "final"
    REFUSAL = "refusal"
    PARTIAL = "partial"


class AgentConfidence(str, Enum):
    """Coarse confidence reported with every answer."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class ValueQualifier(str, Enum):
    """Min/Typ/Max style qualifier of a parameter value."""

    MIN = "min"
    TYP = "typ"
    MAX = "max"
    NOMINAL = "nominal"
    RANGE = "range"
    UNSPECIFIED = "unspecified"


class ParameterValueKind(str, Enum):
    """Whether a value was read from evidence or derived by calculation."""

    SOURCE = "source"
    DERIVED = "derived"


class AgentParameterValue(DTOModel):
    """One parameter value with mechanical provenance requirements."""

    name: str = Field(min_length=1, max_length=200)
    value: str = Field(min_length=1, max_length=200)
    unit: str | None = Field(default=None, max_length=32)
    qualifier: ValueQualifier = ValueQualifier.UNSPECIFIED
    kind: ParameterValueKind = ParameterValueKind.SOURCE
    evidence_ids: list[str] = Field(default_factory=list, max_length=16)
    calculation_id: str | None = Field(default=None, min_length=1, max_length=64)


class AgentAnswer(DTOModel):
    """Final guarded answer; citations resolve only to run evidence."""

    answer_type: AnswerType
    conclusion: str = Field(min_length=1, max_length=8000)
    parameter_values: list[AgentParameterValue] = Field(default_factory=list, max_length=64)
    conditions: dict[str, str] = Field(default_factory=dict)
    calculations: list[CalculationRecord] = Field(default_factory=list, max_length=16)
    documents: list[AgentDocumentRef] = Field(default_factory=list, max_length=4)
    evidence: list[AgentEvidence] = Field(default_factory=list, max_length=64)
    coverage: Coverage
    warnings: list[str] = Field(default_factory=list, max_length=64)
    confidence: AgentConfidence
    markdown: str = Field(default="")


class AnswerDraft(DTOModel):
    """LLM intermediate schema of ``synthesize``."""

    answerable: bool
    reason: str = Field(default="", max_length=2000)
    conclusion: str = Field(default="", max_length=8000)
    parameter_values: list[AgentParameterValue] = Field(default_factory=list, max_length=64)
    conditions: dict[str, str] = Field(default_factory=dict)
    applicable_mpn: list[str] = Field(default_factory=list, max_length=16)
    citations: list[str] = Field(default_factory=list, max_length=64)
    confidence: AgentConfidence = AgentConfidence.LOW


# Agent workflow: graph input, output and interrupt payloads ----------------------


class AgentRequest(DTOModel):
    """Graph input: a question plus exactly one document entry point.

    ``file_name`` optionally pre-selects one SRM candidate and is only valid
    together with ``component_code``; the graph then skips the
    document-selection interrupt when the name matches an ingestible
    candidate.
    """

    question: str = Field(min_length=1, max_length=4000)
    document_id: str | None = Field(default=None, min_length=1, max_length=200)
    component_code: ComponentCode | None = None
    file_name: str | None = Field(default=None, min_length=1, max_length=512)

    @model_validator(mode="after")
    def _exactly_one_entry(self) -> AgentRequest:
        if bool(self.document_id) == bool(self.component_code):
            raise ValueError("exactly one of document_id or component_code is required")
        if self.file_name is not None and self.component_code is None:
            raise ValueError("file_name is only valid together with component_code")
        return self


class DocumentSelection(DTOModel):
    """Resume value answering a ``document_selection`` interrupt."""

    file_name: str = Field(min_length=1, max_length=512)


class DocumentSelectionPayload(DTOModel):
    """Interrupt payload asking the caller to pick one SRM candidate."""

    type: Literal["document_selection"]
    component_code: ComponentCode
    candidates: list[DatasheetCandidate] = Field(min_length=1, max_length=32)
    message: str = Field(min_length=1, max_length=2000)


class IngestionWaitPayload(DTOModel):
    """Interrupt payload telling the caller ingestion is still running."""

    type: Literal["ingestion_wait"]
    document_id: str = Field(min_length=1, max_length=200)
    status: str = Field(min_length=1, max_length=64)
    message: str = Field(min_length=1, max_length=2000)


class AgentFlowErrorCode(str, Enum):
    """Stable codes for terminal (non-answerable) run failures."""

    INVALID_REQUEST = "INVALID_REQUEST"
    DOCUMENT_NOT_FOUND = "DOCUMENT_NOT_FOUND"
    NO_INGESTIBLE_CANDIDATE = "NO_INGESTIBLE_CANDIDATE"
    INGESTION_FAILED = "INGESTION_FAILED"
    VERSION_CONFLICT = "VERSION_CONFLICT"
    TOOL_BUDGET_EXCEEDED = "TOOL_BUDGET_EXCEEDED"
    ACCESS_DENIED = "ACCESS_DENIED"
    DEPENDENCY_UNAVAILABLE = "DEPENDENCY_UNAVAILABLE"
    LLM_UNAVAILABLE = "LLM_UNAVAILABLE"
    INTERNAL_ERROR = "INTERNAL_ERROR"


class AgentFlowError(DTOModel):
    """Terminal run failure carried in state until the refusal sink."""

    code: AgentFlowErrorCode
    message: str = Field(min_length=1, max_length=2000)


class AgentRunOutput(DTOModel):
    """Public graph output contract validated by callers and tests."""

    answer: AgentAnswer | None = None
    document: AgentDocumentRef | None = None
    tool_calls: int = Field(default=0, ge=0)
    warnings: list[str] = Field(default_factory=list, max_length=256)


__all__ = [
    "AgentAnswer",
    "AgentConfidence",
    "AgentDocumentRef",
    "AgentFlowError",
    "AgentFlowErrorCode",
    "AgentParameterValue",
    "AgentRequest",
    "AgentRunOutput",
    "AnswerDraft",
    "AnswerType",
    "ArtifactResource",
    "ArtifactType",
    "BBox",
    "CalculationErrorCode",
    "CalculationInput",
    "CalculationPlan",
    "CalculationRecord",
    "CalculationRequest",
    "ComponentCode",
    "Coverage",
    "DatasheetCandidate",
    "DatasheetFileType",
    "DocumentArtifactResult",
    "DocumentLifecycleStatus",
    "DocumentOrigin",
    "DocumentOutlineResult",
    "DocumentScopedResult",
    "DocumentSelection",
    "DocumentSelectionPayload",
    "DomainErrorCode",
    "DomainErrorPayload",
    "DTOModel",
    "ElementCounts",
    "EvidenceDetail",
    "EvidenceDetailResult",
    "EvidenceEvaluation",
    "EvidenceHit",
    "EvidenceOrigin",
    "EvidenceQuery",
    "EvidenceRecommendation",
    "EvidenceRequirement",
    "ExtractBitsCalculation",
    "FormatBinaryCalculation",
    "FormulaCalculation",
    "IngestDatasheetResult",
    "IngestionArtifacts",
    "IngestionStatusResult",
    "IngestionWaitPayload",
    "OutlineSection",
    "ParameterValueKind",
    "ParseIntegerCalculation",
    "QueryEvidenceResult",
    "RangeComparisonCalculation",
    "RequirementAssessment",
    "ResolveDatasheetResult",
    "SearchMode",
    "SearchQueryFilters",
    "SectionBlock",
    "SectionElementType",
    "SectionReadResult",
    "TaskPlan",
    "TaskType",
    "UnitConversionCalculation",
    "ValueQualifier",
]
