from __future__ import annotations

import asyncio
from typing import Annotated, cast

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field

from datasheet_agent.domain import Answer, DocumentStatus, Evidence
from datasheet_agent.errors import AppError, ErrorCode
from datasheet_agent.indexing import DocumentPipeline
from datasheet_agent.ingestion.repository import DocumentRepository
from datasheet_agent.qa import DatasheetQAService
from datasheet_agent.retrieval import RetrievalMode

router = APIRouter(prefix="/v1", tags=["retrieval", "qa"])


class SearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: str = Field(min_length=1)
    question: str = Field(min_length=1, max_length=4000)
    mode: RetrievalMode = RetrievalMode.HYBRID
    rerank: bool = True
    limit: int = Field(default=10, ge=1, le=50)


class AskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: str = Field(min_length=1)
    question: str = Field(min_length=1, max_length=4000)


class SearchResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: str
    mode: RetrievalMode
    results: list[Evidence]


def get_qa_service(request: Request) -> DatasheetQAService:
    service = getattr(request.app.state, "qa_service", None)
    if service is None:
        raise AppError(
            code=ErrorCode.CONFIGURATION_ERROR,
            message="retrieval and QA are not configured",
            status_code=503,
        )
    return cast(DatasheetQAService, service)


def get_pipeline(request: Request) -> DocumentPipeline:
    pipeline = getattr(request.app.state, "document_pipeline", None)
    if pipeline is None:
        raise AppError(
            code=ErrorCode.CONFIGURATION_ERROR,
            message="document indexing is not configured",
            status_code=503,
        )
    return cast(DocumentPipeline, pipeline)


def get_repository(request: Request) -> DocumentRepository:
    return DocumentRepository(request.app.state.settings.database_path)


async def _require_ready(repository: DocumentRepository, document_id: str) -> None:
    document = await asyncio.to_thread(repository.get_document, document_id)
    if document is None:
        raise AppError(
            code=ErrorCode.NOT_FOUND,
            message="document not found",
            status_code=404,
            details={"document_id": document_id},
        )
    if document.status is not DocumentStatus.READY:
        raise AppError(
            code=ErrorCode.CONFLICT,
            message="document is not ready for retrieval",
            status_code=409,
            details={"document_id": document_id, "status": document.status.value},
        )


@router.post("/search", response_model=SearchResponse)
async def search(
    body: SearchRequest,
    service: Annotated[DatasheetQAService, Depends(get_qa_service)],
    repository: Annotated[DocumentRepository, Depends(get_repository)],
) -> SearchResponse:
    await _require_ready(repository, body.document_id)
    nodes = await service.search(
        body.document_id,
        body.question,
        mode=body.mode,
        rerank=body.rerank,
        limit=body.limit,
    )
    return SearchResponse(
        document_id=body.document_id,
        mode=body.mode,
        results=[service._evidence(node, body.document_id) for node in nodes],
    )


@router.post("/ask", response_model=Answer)
async def ask(
    body: AskRequest,
    service: Annotated[DatasheetQAService, Depends(get_qa_service)],
    repository: Annotated[DocumentRepository, Depends(get_repository)],
) -> Answer:
    await _require_ready(repository, body.document_id)
    return await service.answer(body.document_id, body.question)


@router.post("/documents/{document_id}/reindex", status_code=202)
async def reindex(
    document_id: str,
    pipeline: Annotated[DocumentPipeline, Depends(get_pipeline)],
    repository: Annotated[DocumentRepository, Depends(get_repository)],
) -> dict[str, str]:
    document = await asyncio.to_thread(repository.get_document, document_id)
    if document is None:
        raise AppError(
            code=ErrorCode.NOT_FOUND,
            message="document not found",
            status_code=404,
            details={"document_id": document_id},
        )
    if not pipeline._can_process(document):
        raise AppError(
            code=ErrorCode.CONFLICT,
            message="document has no parsed content to index",
            status_code=409,
            details={"document_id": document_id, "status": document.status.value},
        )
    pipeline.schedule(document_id)
    return {"document_id": document_id, "status": "accepted"}
