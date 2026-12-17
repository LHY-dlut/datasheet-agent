"""Domain and transport-agnostic models for datasheet parameter extraction."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ExtractionStrictModel(BaseModel):
    """Base model forbidding unexpected fields."""

    model_config = ConfigDict(extra="forbid")


class SectionDomain(str, Enum):
    """Semantic table/section categories inside a component datasheet."""

    ABSOLUTE_MAX_RATINGS = "absolute_max_ratings"
    RECOMMENDED_OPERATING = "recommended_operating"
    ELECTRICAL_CHARACTERISTICS = "electrical_characteristics"
    SWITCHING_TIMING = "switching_timing"
    THERMAL_CHARACTERISTICS = "thermal_characteristics"
    PIN_FUNCTIONS = "pin_functions"
    PACKAGE_ORDERING = "package_ordering"
    APPLICATION_NOTES = "application_notes"
    OTHER = "other"


class ParameterDimension(str, Enum):
    """Physical dimension used for unit validation and normalization."""

    VOLTAGE = "voltage"
    CURRENT = "current"
    RESISTANCE = "resistance"
    CAPACITANCE = "capacitance"
    FREQUENCY = "frequency"
    TIME = "time"
    TEMPERATURE = "temperature"
    POWER = "power"
    CHARGE = "charge"
    RATIO = "ratio"
    THERMAL_RESISTANCE = "thermal_resistance"
    LENGTH = "length"
    ENUM = "enum"
    TEXT = "text"


class ExtractionStatus(str, Enum):
    """Outcome of extracting a parameter from a document."""

    FOUND = "found"
    NOT_FOUND = "not_found"
    AMBIGUOUS = "ambiguous"
    NOT_APPLICABLE = "not_applicable"


class ValueType(str, Enum):
    """Representation kind of a parameter's value."""

    NUMERIC = "numeric"
    RANGE = "range"
    EXPRESSION = "expression"
    ENUM = "enum"
    TEXT = "text"


class JobStatus(str, Enum):
    """Lifecycle status of an extraction job."""

    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    PARTIAL = "partial"
    FAILED = "failed"


class AlignmentStatus(str, Enum):
    """Cross-document verification outcome for a parameter."""

    CONSISTENT = "consistent"
    CONDITIONAL_DIFFERENCE = "conditional_difference"
    CONFLICT = "conflict"
    PARTIAL_MISSING = "partial_missing"
    ALL_MISSING = "all_missing"


class ComparisonMode(str, Enum):
    """Multi-datasheet comparison modes."""

    SAME_COMPONENT_VERIFY = "same_component_verify"
    CROSS_DEVICE_COMPARE = "cross_device_compare"


class ParameterSpec(ExtractionStrictModel):
    """Definition of one target parameter to extract."""

    key: str = Field(min_length=1, max_length=128, pattern=r"^[a-z][a-z0-9_]*$")
    display_name: str = Field(min_length=1, max_length=200)
    symbols: list[str] = Field(default_factory=list)
    aliases: list[str] = Field(default_factory=list)
    allowed_domains: list[SectionDomain] = Field(default_factory=list)
    excluded_domains: list[SectionDomain] = Field(default_factory=list)
    dimension: ParameterDimension = ParameterDimension.TEXT
    canonical_unit: str | None = None
    expected_qualifiers: list[str] = Field(default_factory=lambda: ["min", "typ", "max"])
    key_conditions: list[str] = Field(default_factory=list)
    description: str = ""


class ParameterProfile(ExtractionStrictModel):
    """Reusable parameter template for a component category."""

    profile_id: str = Field(min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9_-]*$")
    device_type: str = Field(min_length=1, max_length=64)
    display_name: str = Field(min_length=1, max_length=200)
    description: str = ""
    schema_version: str = Field(default="1.0.0", min_length=1)
    parameters: list[ParameterSpec] = Field(min_length=1)


class RawParameterValues(ExtractionStrictModel):
    """Verbatim values and unit as stated in the datasheet."""

    min: str | None = None
    typ: str | None = None
    max: str | None = None
    nominal: str | None = None
    unit: str | None = None


class NormalizedParameterValues(ExtractionStrictModel):
    """Deterministically normalized values in canonical_unit, plus normalized expressions."""

    min: float | None = None
    typ: float | None = None
    max: float | None = None
    nominal: float | None = None
    expression_min: str | None = None
    expression_typ: str | None = None
    expression_max: str | None = None
    expression_nominal: str | None = None
    unit: str | None = None


class FactEvidence(ExtractionStrictModel):
    """Traceable source pointer back to an exact chunk and page."""

    chunk_id: str = Field(min_length=1)
    page: int | None = Field(default=None, ge=1)
    bbox: list[float] | None = Field(default=None, min_length=4, max_length=4)
    section_id: str | None = None
    section_title: str | None = None
    quote: str = ""


class ExtractedParameterFact(ExtractionStrictModel):
    """Versioned, conditional, evidence-grounded extracted parameter fact."""

    fact_id: str = Field(min_length=1)
    document_id: str = Field(min_length=1)
    artifact_version: str = Field(min_length=1)
    component_code: str | None = None
    parameter_key: str = Field(min_length=1)
    parameter_name: str = Field(min_length=1)
    raw_name: str | None = None
    raw_symbol: str | None = None
    section_domain: SectionDomain = SectionDomain.OTHER
    status: ExtractionStatus = ExtractionStatus.FOUND
    value_type: ValueType = ValueType.TEXT
    raw_values: RawParameterValues = Field(default_factory=RawParameterValues)
    normalized_values: NormalizedParameterValues = Field(default_factory=NormalizedParameterValues)
    conditions: dict[str, str] = Field(default_factory=dict)
    raw_condition_text: str = ""
    applicable_mpn: list[str] = Field(default_factory=list)
    package: str | None = None
    footnotes: list[str] = Field(default_factory=list)
    evidence: list[FactEvidence] = Field(default_factory=list)
    conflict: bool = False
    warnings: list[str] = Field(default_factory=list)
    extraction_method: str = "llm_structured_v1"
    schema_version: str = "1.0.0"
    extractor_version: str = "1.0.0"
    created_at: datetime
    updated_at: datetime


class DocumentExtractionResult(ExtractionStrictModel):
    """Extraction outcome for a single datasheet document."""

    document_id: str
    source_name: str = ""
    component_code: str | None = None
    revision: str | None = None
    artifact_version: str | None = None
    status: JobStatus
    cached: bool = False
    facts: list[ExtractedParameterFact] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    error: str | None = None


class ExtractionJobRecord(ExtractionStrictModel):
    """Persistent extraction job covering one or multiple documents."""

    job_id: str
    request_fingerprint: str
    document_ids: list[str]
    profile_id: str | None = None
    parameter_keys: list[str]
    target_mpn: str | None = None
    status: JobStatus
    results: list[DocumentExtractionResult] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    error: str | None = None
    schema_version: str = "1.0.0"
    extractor_version: str = "1.0.0"
    created_at: datetime
    updated_at: datetime


class DocumentParametersPage(ExtractionStrictModel):
    """Paginated read result for one document's cached parameter facts."""

    document_id: str
    revision: str | None = None
    artifact_version: str
    parameter_keys_covered: list[str] = Field(default_factory=list)
    facts: list[ExtractedParameterFact] = Field(default_factory=list)
    truncated: bool = False
    next_cursor: str | None = None


class ComparisonDocumentMeta(ExtractionStrictModel):
    """Summary metadata of one document participating in a comparison."""

    document_id: str
    source_name: str = ""
    component_code: str | None = None
    revision: str | None = None
    artifact_version: str | None = None
    manufacturer: str | None = None
    mpn: list[str] = Field(default_factory=list)


class ComparisonCell(ExtractionStrictModel):
    """One document's extracted facts for a single parameter."""

    document_id: str
    source_name: str = ""
    status: ExtractionStatus
    facts: list[ExtractedParameterFact] = Field(default_factory=list)
    summary_text: str = ""


class ConflictDetail(ExtractionStrictModel):
    """Explicit description of a cross-document conflict under equivalent conditions."""

    parameter_key: str
    condition_key: str
    description: str
    document_values: dict[str, str] = Field(default_factory=dict)
    evidence_chunk_ids: dict[str, list[str]] = Field(default_factory=dict)


class ParameterAlignmentRow(ExtractionStrictModel):
    """One parameter row aligned across multiple datasheets."""

    parameter_key: str
    parameter_name: str
    canonical_unit: str | None = None
    alignment_status: AlignmentStatus
    summary: str = ""
    cells: list[ComparisonCell] = Field(default_factory=list)
    conflicts: list[ConflictDetail] = Field(default_factory=list)
    missing_document_ids: list[str] = Field(default_factory=list)
    stats: dict[str, Any] = Field(default_factory=dict)


class ParameterComparisonResult(ExtractionStrictModel):
    """Result of comparing parameters across multiple datasheets."""

    mode: ComparisonMode
    profile_id: str | None = None
    parameter_keys: list[str]
    documents: list[ComparisonDocumentMeta] = Field(default_factory=list)
    rows: list[ParameterAlignmentRow] = Field(default_factory=list)
    conflicts: list[ConflictDetail] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
