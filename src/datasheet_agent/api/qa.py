from __future__ import annotations

import asyncio
from typing import Annotated, cast

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field, model_validator

from datasheet_agent.domain import Answer, DocumentStatus, Evidence
from datasheet_agent.errors import AppError, ErrorCode
from datasheet_agent.indexing import DocumentPipeline
from datasheet_agent.ingestion.repository import DocumentRepository
from datasheet_agent.qa import DatasheetQAService, SearchBatchQuery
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


class BatchSearchQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query_id: str = Field(min_length=1, max_length=200)
    query: str = Field(min_length=1, max_length=4000)
    limit: int = Field(default=10, ge=1, le=50)


class BatchSearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: str = Field(min_length=1)
    mode: RetrievalMode = RetrievalMode.HYBRID
    rerank: bool = True
    queries: list[BatchSearchQuery] = Field(min_length=1, max_length=8)

    @model_validator(mode="after")
    def validate_unique_query_ids(self) -> BatchSearchRequest:
        query_ids = [query.query_id for query in self.queries]
        if len(set(query_ids)) != len(query_ids):
            raise ValueError("query_id values must be unique within a batch")
        return self


class BatchSearchResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query_id: str
    results: list[Evidence]


class BatchSearchResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: str
    mode: RetrievalMode
    results: list[BatchSearchResult]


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


@router.post("/search:batch", response_model=BatchSearchResponse)
async def search_batch(
    body: BatchSearchRequest,
    service: Annotated[DatasheetQAService, Depends(get_qa_service)],
    repository: Annotated[DocumentRepository, Depends(get_repository)],
) -> BatchSearchResponse:
    await _require_ready(repository, body.document_id)
    queries = [
        SearchBatchQuery(query_id=query.query_id, question=query.query, limit=query.limit)
        for query in body.queries
    ]
    ranked_by_query = await service.search_batch(
        body.document_id,
        queries,
        mode=body.mode,
        rerank=body.rerank,
    )
    return BatchSearchResponse(
        document_id=body.document_id,
        mode=body.mode,
        results=[
            BatchSearchResult(
                query_id=query.query_id,
                results=[service._evidence(node, body.document_id) for node in nodes],
            )
            for query, nodes in zip(queries, ranked_by_query, strict=True)
        ],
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
