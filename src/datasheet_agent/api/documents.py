from datetime import datetime
from typing import Annotated, cast

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile, status
from pydantic import BaseModel, ConfigDict, Field

from datasheet_agent.domain import Document, DocumentStatus
from datasheet_agent.errors import AppError, ErrorCode
from datasheet_agent.ingestion.repository import IngestionJob
from datasheet_agent.ingestion.service import IngestionService, ReprocessConflictError
from datasheet_agent.ingestion.storage import UploadLimitExceededError, UploadValidationError

router = APIRouter(prefix="/v1/documents", tags=["documents"])


class ArtifactAvailability(BaseModel):
    model_config = ConfigDict(extra="forbid")

    markdown: bool
    result_package: bool
    middle_json: bool
    structured_content: bool
    images: bool
    chunks: bool


class DocumentResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: str
    component_code: str | None = None
    source_name: str
    source_type: str
    sha256: str
    page_count: int | None
    status: DocumentStatus
    reused: bool = False
    is_legacy: bool
    artifacts: ArtifactAvailability
    mineru_task_id: str | None = None
    remote_status: str | None = None
    attempts: int = Field(default=0, ge=0)
    chunk_count: int | None = Field(default=None, ge=0)
    error: str | None
    created_at: datetime
    updated_at: datetime


def get_ingestion_service(request: Request) -> IngestionService:
    service = getattr(request.app.state, "ingestion_service", None)
    if service is None:
        raise AppError(
            code=ErrorCode.CONFIGURATION_ERROR,
            message="document ingestion is not configured",
            status_code=503,
        )
    return cast(IngestionService, service)


def response_for(
    document: Document, *, reused: bool = False, job: IngestionJob | None = None
) -> DocumentResponse:
    return DocumentResponse(
        document_id=document.document_id,
        component_code=document.component_code,
        source_name=document.source_name,
        source_type=document.source_type,
        sha256=document.sha256,
        page_count=document.page_count,
        status=document.status,
        reused=reused,
        is_legacy=document.is_legacy,
        artifacts=ArtifactAvailability(
            markdown=bool(document.markdown_path),
            result_package=bool(document.artifact_path),
            middle_json=bool(document.middle_json_path),
            structured_content=bool(document.structured_content_path),
            images=bool(document.images_path),
            chunks=bool(document.chunks_path),
        ),
        mineru_task_id=job.task_id if job else None,
        remote_status=job.remote_status if job else None,
        attempts=job.attempts if job else 0,
        chunk_count=document.chunk_count,
        error=document.error,
        created_at=document.created_at,
        updated_at=document.updated_at,
    )


@router.post("", response_model=DocumentResponse, status_code=status.HTTP_202_ACCEPTED)
async def upload_document(
    file: Annotated[UploadFile, File(description="PDF or DOCX datasheet")],
    service: Annotated[IngestionService, Depends(get_ingestion_service)],
    force_reparse: Annotated[bool, Form(description="显式重解析/升级legacy")] = False,
) -> DocumentResponse:
    try:
        document, reused = await service.ingest_document(
            file.filename or "upload.pdf",
            file.content_type,
            file.file,
            force_reparse=force_reparse,
        )
    except ReprocessConflictError as exc:
        raise AppError(
            code=ErrorCode.CONFLICT, message=str(exc), status_code=409
        ) from exc
    except UploadValidationError as exc:
        message = str(exc)
        code = (
            ErrorCode.PAYLOAD_TOO_LARGE
            if isinstance(exc, UploadLimitExceededError)
            else ErrorCode.INVALID_REQUEST
        )
        status_code = 413 if code is ErrorCode.PAYLOAD_TOO_LARGE else 422
        raise AppError(code=code, message=message, status_code=status_code) from exc
    finally:
        await file.close()
    job = await service.get_job(document.document_id)
    return response_for(document, reused=reused, job=job)


@router.get("/{document_id}", response_model=DocumentResponse)
async def get_document(
    document_id: str,
    service: Annotated[IngestionService, Depends(get_ingestion_service)],
) -> DocumentResponse:
    document = await service.get_document(document_id)
    if document is None:
        raise AppError(
            code=ErrorCode.NOT_FOUND,
            message="document not found",
            status_code=404,
            details={"document_id": document_id},
        )
    job = await service.get_job(document_id)
    return response_for(document, job=job)


@router.post("/{document_id}/retry", response_model=DocumentResponse, status_code=202)
async def retry_document(
    document_id: str,
    service: Annotated[IngestionService, Depends(get_ingestion_service)],
) -> DocumentResponse:
    try:
        document = await service.retry(document_id)
    except KeyError as exc:
        raise AppError(
            code=ErrorCode.NOT_FOUND,
            message="document not found",
            status_code=404,
            details={"document_id": document_id},
        ) from exc
    except RuntimeError as exc:
        raise AppError(code=ErrorCode.CONFLICT, message=str(exc), status_code=409) from exc
    job = await service.get_job(document_id)
    return response_for(document, reused=True, job=job)
