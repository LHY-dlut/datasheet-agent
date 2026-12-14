from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DocumentStatus(str, Enum):
    LEGACY = "legacy"
    UPLOADED = "uploaded"
    PARSING = "parsing"
    PARSED = "parsed"
    NORMALIZING = "normalizing"
    NORMALIZED = "normalized"
    INDEXING = "indexing"
    READY = "ready"
    FAILED = "failed"


class ElementType(str, Enum):
    HEADING = "heading"
    PARAGRAPH = "paragraph"
    TABLE_ROW = "table_row"
    FIGURE = "figure"
    CAPTION = "caption"
    FOOTNOTE = "footnote"
    LIST = "list"


class AnswerConfidence(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class ParameterKind(str, Enum):
    SOURCE = "source"
    DERIVED = "derived"


class ValueQualifier(str, Enum):
    MINIMUM = "min"
    TYPICAL = "typ"
    MAXIMUM = "max"
    NOMINAL = "nominal"
    RANGE = "range"
    UNSPECIFIED = "unspecified"


class BoundingBox(StrictModel):
    x0: float = Field(ge=0)
    y0: float = Field(ge=0)
    x1: float = Field(gt=0)
    y1: float = Field(gt=0)
    page_width: float = Field(gt=0)
    page_height: float = Field(gt=0)
    coordinate_system: str = "pdf_points_top_left"

    @model_validator(mode="after")
    def validate_bounds(self) -> "BoundingBox":
        if self.x1 <= self.x0 or self.y1 <= self.y0:
            raise ValueError("bbox end coordinates must be greater than start coordinates")
        if self.x1 > self.page_width or self.y1 > self.page_height:
            raise ValueError("bbox must fit inside the declared page size")
        return self


class SRMSource(StrictModel):
    item_no: str
    item_uuid: str
    item_name: str = ""
    brand_no: str = ""
    brand_name: str = ""
    brand_enname: str = ""
    brand_style: str = ""
    srm_mpn: str = ""
    supplier_no: str = ""
    supplier_name: str = ""
    supplier_record_id: str = ""
    material_status: str = ""
    material_status_name: str = ""
    attachment_field: Literal["specpdfFile", "specwordFile"]
    original_file_name: str
    file_url: str
    spec_updated_at: str | None = None
    param_raw: str = ""
    fetched_at: AwareDatetime

    @property
    def identity(self) -> tuple[str, str, str, str, str]:
        return (
            self.item_no,
            self.item_uuid,
            self.supplier_record_id,
            self.attachment_field,
            self.file_url,
        )


class Document(StrictModel):
    component_code: str | None = Field(default=None, pattern=r"^[0-9]{12}$")
    document_id: str = Field(min_length=1)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_name: str = Field(min_length=1)
    source_path: Path
    source_type: str = Field(min_length=1)
    page_count: int | None = Field(default=None, ge=1)
    status: DocumentStatus = DocumentStatus.UPLOADED
    manufacturer: str | None = None
    mpn: list[str] = Field(default_factory=list)
    document_type: str | None = None
    revision: str | None = None
    srm_sources: list[SRMSource] = Field(default_factory=list)
    markdown_path: Path | None = None
    artifact_path: Path | None = None
    middle_json_path: Path | None = None
    structured_content_path: Path | None = None
    images_path: Path | None = None
    chunks_path: Path | None = None
    chunk_count: int | None = Field(default=None, ge=0)
    is_legacy: bool = False
    created_at: datetime
    updated_at: datetime
    error: str | None = None


class Chunk(StrictModel):
    chunk_id: str = Field(min_length=1)
    document_id: str = Field(min_length=1)
    parent_id: str | None = None
    neighbor_ids: list[str] = Field(default_factory=list)
    element_type: ElementType
    section_type: str | None = None
    heading_path: list[str] = Field(default_factory=list)
    table_title: str | None = None
    column_headers: list[str] = Field(default_factory=list)
    row_text: str | None = None
    conditions: list[str] = Field(default_factory=list)
    footnotes: list[str] = Field(default_factory=list)
    manufacturer: str | None = None
    mpn: list[str] = Field(default_factory=list)
    applicable_mpn: list[str] = Field(default_factory=list)
    symbols: list[str] = Field(default_factory=list)
    page: int | None = Field(default=None, ge=1)
    bbox: BoundingBox | None = None
    text: str = Field(min_length=1)
    retrieval_text: str = Field(min_length=1)
    text_vector: list[float] | None = None


class Evidence(StrictModel):
    chunk_id: str = Field(min_length=1)
    document_id: str = Field(min_length=1)
    page: int | None = Field(default=None, ge=1)
    bbox: BoundingBox | None = None
    section_title: str | None = None
    # 叶子章节名：完整路径（section_title）之外的短定位，引用匹配时两者都要能用。
    section_leaf: str | None = None
    # 这条证据由哪个工具返回（search_evidence/get_evidence/read_document_sections）。
    source: str | None = None
    bm25_rank: int | None = Field(default=None, ge=1)
    vector_rank: int | None = Field(default=None, ge=1)
    rrf_score: float | None = Field(default=None, ge=0)
    rerank_score: float | None = None
    text: str = Field(min_length=1)
    footnotes: list[str] = Field(default_factory=list)


class ParameterValue(StrictModel):
    name: str = Field(min_length=1)
    value: str = Field(min_length=1)
    unit: str | None = None
    qualifier: ValueQualifier = ValueQualifier.UNSPECIFIED
    kind: ParameterKind = ParameterKind.SOURCE
    formula: str | None = None
    operands: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_derivation(self) -> "ParameterValue":
        if self.kind is ParameterKind.DERIVED and not self.formula:
            raise ValueError("derived parameter values require a formula")
        if self.kind is ParameterKind.SOURCE and (self.formula or self.operands):
            raise ValueError("source parameter values cannot contain derivation metadata")
        return self


class Answer(StrictModel):
    conclusion: str = Field(min_length=1)
    parameter_values: list[ParameterValue] = Field(default_factory=list)
    conditions: dict[str, str] = Field(default_factory=dict)
    category: str | None = None
    applicable_mpn: list[str] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    confidence: AnswerConfidence
