"""REST endpoints for evidence, outline, and section reads."""

from __future__ import annotations

import asyncio
from typing import Annotated, cast

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, Field, model_validator

from datasheet_agent.domain import BoundingBox, Document, DocumentStatus
from datasheet_agent.errors import AppError, ErrorCode
from datasheet_agent.reading import (
    ReadingError,
    ReadingService,
    element_block_kind,
    section_title_for,
)

router = APIRouter(prefix="/v1", tags=["reading"])

_ERROR_STATUS = {
    "not_found": (ErrorCode.NOT_FOUND, 404),
    "not_ready": (ErrorCode.CONFLICT, 409),
    "stale": (ErrorCode.CONFLICT, 409),
    "invalid": (ErrorCode.INVALID_REQUEST, 422),
}


def get_reading_service(request: Request) -> ReadingService:
    service = getattr(request.app.state, "reading_service", None)
    if service is None:
        raise AppError(
            code=ErrorCode.CONFIGURATION_ERROR,
            message="reading service is not configured",
            status_code=503,
        )
    return cast(ReadingService, service)


def _raise_reading_error(exc: ReadingError) -> AppError:
    code, status_code = _ERROR_STATUS.get(exc.kind, (ErrorCode.INTERNAL_ERROR, 500))
    return AppError(code=code, message=exc.message, status_code=status_code, details=exc.details)


class DocumentMeta(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: str
    source_name: str
    source_type: str
    status: DocumentStatus
    is_legacy: bool
    page_count: int | None
    manufacturer: str | None
    mpn: list[str]
    document_type: str | None
    revision: str | None
    sha256: str


class BoundingBoxModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    x0: float
    y0: float
    x1: float
    y1: float
    page_width: float
    page_height: float
    coordinate_system: str


class EvidenceTableRow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    chunk_id: str
    page: int | None
    row_text: str


class EvidenceTable(BaseModel):
    model_config = ConfigDict(extra="forbid")

    table_title: str | None
    column_headers: list[str]
    footnotes: list[str]
    row_index: int = Field(ge=0)
    row_count: int = Field(ge=1)
    rows: list[EvidenceTableRow]
    truncated: bool


class EvidenceContent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    chunk_id: str
    document_id: str
    element_type: str
    text: str
    retrieval_text: str
    heading_path: list[str]
    section_id: str | None
    section_title: str | None
    page: int | None
    bbox: BoundingBoxModel | None
    conditions: list[str]
    footnotes: list[str]
    symbols: list[str]
    applicable_mpn: list[str]
    neighbor_ids: list[str]
    table: EvidenceTable | None


class EvidenceResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document: DocumentMeta
    artifact_version: str
    evidence: EvidenceContent


class ElementCounts(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: int = Field(ge=0)
    table: int = Field(ge=0)
    image: int = Field(ge=0)
    code_block: int = Field(ge=0)
    equation: int = Field(ge=0)


class OutlineSection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    section_id: str
    parent_section_id: str | None
    title: str
    level: int = Field(ge=1)
    heading_path: list[str]
    page_from: int | None
    page_to: int | None
    chunk_count: int = Field(ge=0)
    element_counts: ElementCounts


class OutlineResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: str
    revision: str | None
    artifact_version: str
    section_count: int = Field(ge=0)
    sections: list[OutlineSection]
    truncated: bool
    next_cursor: str | None


class SectionReadRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    section_ids: list[str] = Field(min_length=1, max_length=20)
    element_types: list[str] | None = None
    cursor: str | None = None
    limit: int = Field(default=50, ge=1, le=200)

    @model_validator(mode="after")
    def validate_unique_section_ids(self) -> SectionReadRequest:
        if len(set(self.section_ids)) != len(self.section_ids):
            raise ValueError("section_ids must be unique")
        return self


class SectionReadBlock(BaseModel):
    model_config = ConfigDict(extra="forbid")

    block_id: str
    chunk_id: str
    section_id: str
    section_title: str | None
    sequence: int = Field(ge=0)
    element_type: str
    element_subtype: str
    content: str
    heading_path: list[str]
    page: int | None
    bbox: BoundingBoxModel | None
    table_title: str | None
    column_headers: list[str]
    footnotes: list[str]
    row_index: int | None = Field(default=None, ge=0)
    row_count: int | None = Field(default=None, ge=1)


class SectionReadResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: str
    revision: str | None
    artifact_version: str
    blocks: list[SectionReadBlock]
    truncated: bool
    next_cursor: str | None


def _document_meta(document: Document) -> DocumentMeta:
    return DocumentMeta(
        document_id=document.document_id,
        source_name=document.source_name,
        source_type=document.source_type,
        status=document.status,
        is_legacy=document.is_legacy,
        page_count=document.page_count,
        manufacturer=document.manufacturer,
        mpn=document.mpn,
        document_type=document.document_type,
        revision=document.revision,
        sha256=document.sha256,
    )


def _bbox_model(bbox: BoundingBox | None) -> BoundingBoxModel | None:
    if bbox is None:
        return None
    return BoundingBoxModel(
        x0=bbox.x0,
        y0=bbox.y0,
        x1=bbox.x1,
        y1=bbox.y1,
        page_width=bbox.page_width,
        page_height=bbox.page_height,
        coordinate_system=bbox.coordinate_system,
    )


@router.get("/evidence/{chunk_id}", response_model=EvidenceResponse)
async def get_evidence(
    chunk_id: str,
    service: Annotated[ReadingService, Depends(get_reading_service)],
    expected_document_id: Annotated[
        str | None,
        Query(description="Verify the chunk belongs to this document id"),
    ] = None,
    max_table_rows: Annotated[
        int, Query(ge=1, le=500, description="Maximum rows returned in the table context")
    ] = 200,
) -> EvidenceResponse:
    try:
        detail = await asyncio.to_thread(
            service.get_evidence,
            chunk_id,
            expected_document_id=expected_document_id,
            max_table_rows=max_table_rows,
        )
    except ReadingError as exc:
        raise _raise_reading_error(exc) from exc
    chunk = detail.chunk
    table = None
    if detail.table is not None:
        table = EvidenceTable(
            table_title=detail.table.table_title,
            column_headers=detail.table.column_headers,
            footnotes=detail.table.footnotes,
            row_index=detail.table.row_index,
            row_count=detail.table.row_count,
            rows=[
                EvidenceTableRow(chunk_id=row.chunk_id, page=row.page, row_text=row.row_text)
                for row in detail.table.rows
            ],
            truncated=detail.table.truncated,
        )
    return EvidenceResponse(
        document=_document_meta(detail.document),
        artifact_version=detail.artifact_version,
        evidence=EvidenceContent(
            chunk_id=chunk.chunk_id,
            document_id=chunk.document_id,
            element_type=chunk.element_type.value,
            text=chunk.text,
            retrieval_text=chunk.retrieval_text,
            heading_path=list(chunk.heading_path),
            section_id=detail.section.section_id if detail.section else None,
            section_title=section_title_for(detail.section),
            page=chunk.page,
            bbox=_bbox_model(chunk.bbox),
            conditions=list(chunk.conditions),
            footnotes=list(chunk.footnotes),
            symbols=list(chunk.symbols),
            applicable_mpn=list(chunk.applicable_mpn),
            neighbor_ids=list(chunk.neighbor_ids),
            table=table,
        ),
    )


@router.get("/documents/{document_id}/outline", response_model=OutlineResponse)
async def get_outline(
    document_id: str,
    service: Annotated[ReadingService, Depends(get_reading_service)],
    cursor: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> OutlineResponse:
    try:
        page = await asyncio.to_thread(service.get_outline, document_id, cursor=cursor, limit=limit)
    except ReadingError as exc:
        raise _raise_reading_error(exc) from exc
    sections = [
        OutlineSection(
            section_id=section.section_id,
            parent_section_id=section.parent_section_id,
            title=section.title,
            level=section.level,
            heading_path=list(section.heading_path),
            page_from=section.page_from,
            page_to=section.page_to,
            chunk_count=section.chunk_seq_to - section.chunk_seq_from + 1,
            element_counts=ElementCounts(
                **{
                    **{kind: 0 for kind in ("text", "table", "image", "code_block", "equation")},
                    **section.element_counts,
                }
            ),
        )
        for section in page.sections
    ]
    return OutlineResponse(
        document_id=page.document.document_id,
        revision=page.document.revision,
        artifact_version=page.artifact_version,
        section_count=page.section_count,
        sections=sections,
        truncated=page.truncated,
        next_cursor=page.next_cursor,
    )


@router.post("/documents/{document_id}/sections:read", response_model=SectionReadResponse)
async def read_sections(
    document_id: str,
    body: SectionReadRequest,
    service: Annotated[ReadingService, Depends(get_reading_service)],
) -> SectionReadResponse:
    try:
        page = await asyncio.to_thread(
            service.read_sections,
            document_id,
            section_ids=body.section_ids,
            element_types=body.element_types,
            cursor=body.cursor,
            limit=body.limit,
        )
    except ReadingError as exc:
        raise _raise_reading_error(exc) from exc
    blocks = [
        SectionReadBlock(
            block_id=block.chunk.chunk_id,
            chunk_id=block.chunk.chunk_id,
            section_id=block.section.section_id,
            section_title=section_title_for(block.section),
            sequence=block.entry.seq,
            element_type=element_block_kind(block.chunk.element_type),
            element_subtype=block.chunk.element_type.value,
            content=block.chunk.text,
            heading_path=list(block.chunk.heading_path),
            page=block.chunk.page,
            bbox=_bbox_model(block.chunk.bbox),
            table_title=block.chunk.table_title,
            column_headers=list(block.chunk.column_headers),
            footnotes=list(block.chunk.footnotes),
            row_index=block.row_index,
            row_count=block.row_count,
        )
        for block in page.blocks
    ]
    return SectionReadResponse(
        document_id=page.document.document_id,
        revision=page.document.revision,
        artifact_version=page.artifact_version,
        blocks=blocks,
        truncated=page.truncated,
        next_cursor=page.next_cursor,
    )
