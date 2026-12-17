import asyncio
from typing import Annotated, cast

from fastapi import APIRouter, Depends, Path, Request, status
from pydantic import BaseModel, ConfigDict, Field

from datasheet_agent.adapters.srm import SRMAuth, SRMClient
from datasheet_agent.adapters.zte_robot_auth import get_robot_credentials
from datasheet_agent.api.documents import (
    DocumentResponse,
    get_ingestion_service,
    response_for,
)
from datasheet_agent.datasheets import CandidateDocument, ingest_datasheet, resolve_datasheet
from datasheet_agent.datasheets.service import SRMGateway
from datasheet_agent.errors import AppError, ErrorCode
from datasheet_agent.ingestion.service import IngestionService

router = APIRouter(prefix="/v1", tags=["srm"])


class CandidateDocumentsResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    component_code: str
    total_count: int = Field(ge=0)
    documents: list[CandidateDocument]


class SRMIngestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    component_code: str = Field(pattern=r"^\d{12}$")
    file_name: str | None = Field(default=None, min_length=1, max_length=500)
    force_reparse: bool = Field(default=False, description="显式重解析/升级legacy")


def get_srm_client(request: Request) -> SRMGateway:
    client = getattr(request.app.state, "srm_client", None)
    if client is None:
        raise AppError(
            code=ErrorCode.CONFIGURATION_ERROR,
            message="SRM integration is not configured",
            status_code=503,
        )
    return cast(SRMClient, client)


async def get_srm_auth() -> SRMAuth:
    try:
        employee_number, token = await asyncio.to_thread(get_robot_credentials)
    except RuntimeError as exc:
        raise AppError(
            code=ErrorCode.CONFIGURATION_ERROR,
            message="SRM robot credentials unavailable",
            status_code=503,
        ) from exc
    return SRMAuth(employee_number=employee_number, token=token)


@router.get(
    "/components/{component_code}/documents",
    response_model=CandidateDocumentsResponse,
)
async def list_component_documents(
    component_code: Annotated[str, Path(pattern=r"^\d{12}$")],
    client: Annotated[SRMGateway, Depends(get_srm_client)],
    auth: Annotated[SRMAuth, Depends(get_srm_auth)],
) -> CandidateDocumentsResponse:
    candidates = await resolve_datasheet(component_code, client=client, auth=auth)
    return CandidateDocumentsResponse(
        component_code=component_code,
        total_count=len(candidates),
        documents=candidates,
    )


@router.post(
    "/srm/documents:ingest",
    response_model=DocumentResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def ingest_srm_document(
    payload: SRMIngestRequest,
    request: Request,
    client: Annotated[SRMGateway, Depends(get_srm_client)],
    auth: Annotated[SRMAuth, Depends(get_srm_auth)],
    ingestion: Annotated[IngestionService, Depends(get_ingestion_service)],
) -> DocumentResponse:
    result = await ingest_datasheet(
        payload.component_code,
        file_name=payload.file_name,
        client=client,
        ingestion=ingestion,
        auth=auth,
        max_bytes=request.app.state.settings.upload_max_bytes,
        force_reparse=payload.force_reparse,
    )
    return response_for(result.document, reused=result.reused, job=result.job)
