from typing import Annotated, cast

from fastapi import APIRouter, Depends, Header, Path, Request, status
from pydantic import BaseModel, ConfigDict, Field

from datasheet_agent.adapters.srm import SRMAuth, SRMClient
from datasheet_agent.adapters.zte_sso import (
    LocalSSOError,
    LocalSSOProvider,
    credentials_from_environment,
)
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


def get_srm_client(request: Request) -> SRMGateway:
    client = getattr(request.app.state, "srm_client", None)
    if client is None:
        raise AppError(
            code=ErrorCode.CONFIGURATION_ERROR,
            message="SRM integration is not configured",
            status_code=503,
        )
    return cast(SRMClient, client)


def get_local_sso_provider(request: Request) -> LocalSSOProvider | None:
    return cast(LocalSSOProvider | None, getattr(request.app.state, "local_sso_client", None))


async def get_srm_auth(
    request: Request,
    local_sso: Annotated[LocalSSOProvider | None, Depends(get_local_sso_provider)],
    employee_number: Annotated[str | None, Header(alias="coclaw-empno")] = None,
    token: Annotated[str | None, Header(alias="coclaw-token")] = None,
    app_code: Annotated[str | None, Header(alias="coclaw-appcode")] = None,
) -> SRMAuth:
    if employee_number and token:
        return SRMAuth(employee_number=employee_number, token=token, app_code=app_code or "")
    if employee_number or token:
        raise AppError(
            code=ErrorCode.UNAUTHORIZED,
            message="coclaw-empno and coclaw-token headers must be provided together",
            status_code=401,
        )

    if request.app.state.settings.environment == "development":
        environment_credentials = credentials_from_environment()
        if environment_credentials is not None:
            return SRMAuth(
                employee_number=environment_credentials.employee_number,
                token=environment_credentials.token,
                app_code=environment_credentials.app_code,
            )
        if local_sso is not None:
            try:
                credentials = await local_sso.get_credentials()
            except LocalSSOError as exc:
                raise AppError(
                    code=ErrorCode.UNAUTHORIZED,
                    message=(
                        "SRM credentials are unavailable from headers, environment, or local SSO"
                    ),
                    status_code=401,
                ) from exc
            return SRMAuth(
                employee_number=credentials.employee_number,
                token=credentials.token,
                app_code=credentials.app_code,
            )

    raise AppError(
        code=ErrorCode.UNAUTHORIZED,
        message="coclaw-empno and coclaw-token headers are required",
        status_code=401,
    )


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
    )
    return response_for(result.document, reused=result.reused, job=result.job)
