import io
from dataclasses import asdict
from typing import Annotated, NoReturn, Protocol, cast

from fastapi import APIRouter, Depends, Header, Path, Request, status
from pydantic import BaseModel, ConfigDict, Field

from datasheet_agent.adapters.srm import SRMAttachment, SRMAuth, SRMClient, SRMDownload, SRMError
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
from datasheet_agent.errors import AppError, ErrorCode
from datasheet_agent.ingestion.service import IngestionService
from datasheet_agent.ingestion.storage import UploadValidationError

router = APIRouter(prefix="/v1", tags=["srm"])


class SRMGateway(Protocol):
    async def query_documents(
        self, material_codes: list[str], auth: SRMAuth
    ) -> list[SRMAttachment]: ...

    async def download(
        self, attachment: SRMAttachment, auth: SRMAuth, *, max_bytes: int
    ) -> SRMDownload: ...


class CandidateDocument(BaseModel):
    model_config = ConfigDict(extra="forbid")

    material_code: str
    item_uuid: str
    brand_style: str
    item_name: str
    file_name: str
    file_type: str
    file_size: int = Field(ge=0)
    ingestible: bool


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


def _candidate(attachment: SRMAttachment) -> CandidateDocument:
    values = asdict(attachment)
    values.pop("file_url")
    return CandidateDocument(**values, ingestible=attachment.file_type == "PDF")


def _raise_srm_error(exc: SRMError) -> NoReturn:
    if exc.status_code in {401, 403}:
        raise AppError(
            code=ErrorCode.UNAUTHORIZED,
            message="SRM authentication or authorization failed",
            status_code=exc.status_code,
        ) from exc
    raise AppError(
        code=ErrorCode.DEPENDENCY_UNAVAILABLE,
        message=str(exc),
        status_code=502,
    ) from exc


async def _query(component_code: str, client: SRMGateway, auth: SRMAuth) -> list[SRMAttachment]:
    try:
        return await client.query_documents([component_code], auth)
    except SRMError as exc:
        _raise_srm_error(exc)


@router.get(
    "/components/{component_code}/documents",
    response_model=CandidateDocumentsResponse,
)
async def list_component_documents(
    component_code: Annotated[str, Path(pattern=r"^\d{12}$")],
    client: Annotated[SRMGateway, Depends(get_srm_client)],
    auth: Annotated[SRMAuth, Depends(get_srm_auth)],
) -> CandidateDocumentsResponse:
    attachments = await _query(component_code, client, auth)
    return CandidateDocumentsResponse(
        component_code=component_code,
        total_count=len(attachments),
        documents=[_candidate(item) for item in attachments],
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
    attachments = await _query(payload.component_code, client, auth)
    candidates = [item for item in attachments if item.file_type == "PDF"]
    if payload.file_name is not None:
        candidates = [item for item in candidates if item.file_name == payload.file_name]
    if not candidates:
        raise AppError(
            code=ErrorCode.NOT_FOUND,
            message="no matching PDF datasheet was found in SRM",
            status_code=404,
            details={"component_code": payload.component_code, "file_name": payload.file_name},
        )
    if len(candidates) > 1:
        raise AppError(
            code=ErrorCode.CONFLICT,
            message="multiple PDF datasheets matched; file_name is required",
            status_code=409,
            details={"file_names": [item.file_name for item in candidates]},
        )

    try:
        downloaded = await client.download(
            candidates[0], auth, max_bytes=request.app.state.settings.upload_max_bytes
        )
        document, reused = await ingestion.ingest_pdf(
            downloaded.file_name, "application/pdf", io.BytesIO(downloaded.body)
        )
    except SRMError as exc:
        _raise_srm_error(exc)
    except UploadValidationError as exc:
        message = str(exc)
        too_large = "limit" in message
        raise AppError(
            code=ErrorCode.PAYLOAD_TOO_LARGE if too_large else ErrorCode.INVALID_REQUEST,
            message=message,
            status_code=413 if too_large else 422,
        ) from exc

    job = await ingestion.get_job(document.document_id)
    return response_for(document, reused=reused, job=job)
