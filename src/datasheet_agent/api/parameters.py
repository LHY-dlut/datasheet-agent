"""RESTful API endpoints for structured parameter extraction, lookup, and comparison."""

from __future__ import annotations

from typing import Annotated, cast

from fastapi import APIRouter, Depends, Query, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field, model_validator

from datasheet_agent.errors import AppError, ErrorCode
from datasheet_agent.extraction.models import (
    ComparisonMode,
    DocumentParametersPage,
    ExtractionJobRecord,
    JobStatus,
    ParameterComparisonResult,
    ParameterProfile,
    ParameterSpec,
    SectionDomain,
)
from datasheet_agent.extraction.service import ExtractionService
from datasheet_agent.reading import ReadingError

router = APIRouter(prefix="/v1", tags=["parameters"])

_READING_ERROR_STATUS = {
    "not_found": (ErrorCode.NOT_FOUND, 404),
    "not_ready": (ErrorCode.CONFLICT, 409),
    "stale": (ErrorCode.CONFLICT, 409),
    "invalid": (ErrorCode.INVALID_REQUEST, 422),
}


def get_extraction_service(request: Request) -> ExtractionService:
    service = getattr(request.app.state, "extraction_service", None)
    if service is None:
        raise AppError(
            code=ErrorCode.CONFIGURATION_ERROR,
            message="parameter extraction service is not configured",
            status_code=503,
        )
    return cast(ExtractionService, service)


def _raise_reading_error(exc: ReadingError) -> AppError:
    code, status_code = _READING_ERROR_STATUS.get(exc.kind, (ErrorCode.INTERNAL_ERROR, 500))
    return AppError(code=code, message=exc.message, status_code=status_code, details=exc.details)


class ParameterProfilesResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    total_count: int = Field(ge=0)
    profiles: list[ParameterProfile]


class ParameterExtractionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_ids: list[str] | None = Field(default=None, min_length=1, max_length=20)
    component_code: str | None = Field(default=None, pattern=r"^[0-9]{12}$")
    profile_id: str | None = Field(default=None, min_length=1, max_length=64)
    parameter_keys: list[str] | None = Field(default=None, min_length=1, max_length=50)
    parameter_names: list[str] | None = Field(default=None, min_length=1, max_length=50)
    custom_parameters: list[ParameterSpec] | None = Field(default=None, min_length=1, max_length=30)
    target_mpn: str | None = Field(default=None, min_length=1, max_length=128)
    force_refresh: bool = False
    wait: bool = False
    wait_timeout_seconds: float | None = Field(default=None, gt=0, le=600)

    @model_validator(mode="after")
    def validate_targets(self) -> ParameterExtractionRequest:
        if not self.document_ids and not self.component_code:
            raise ValueError("either document_ids or component_code must be provided")
        if (
            not self.profile_id
            and not self.parameter_keys
            and not self.parameter_names
            and not self.custom_parameters
        ):
            raise ValueError(
                "at least one of profile_id, parameter_keys, parameter_names, "
                "or custom_parameters is required"
            )
        return self


class ParameterCompareRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: ComparisonMode = ComparisonMode.SAME_COMPONENT_VERIFY
    document_ids: list[str] | None = Field(default=None, min_length=2, max_length=20)
    component_code: str | None = Field(default=None, pattern=r"^[0-9]{12}$")
    profile_id: str | None = Field(default=None, min_length=1, max_length=64)
    parameter_keys: list[str] | None = Field(default=None, min_length=1, max_length=50)
    parameter_names: list[str] | None = Field(default=None, min_length=1, max_length=50)
    custom_parameters: list[ParameterSpec] | None = Field(default=None, min_length=1, max_length=30)
    target_mpn: str | None = Field(default=None, min_length=1, max_length=128)
    auto_extract: bool = True
    force_refresh: bool = False

    @model_validator(mode="after")
    def validate_targets(self) -> ParameterCompareRequest:
        if not self.document_ids and not self.component_code:
            raise ValueError("either document_ids or component_code must be provided")
        if (
            not self.profile_id
            and not self.parameter_keys
            and not self.parameter_names
            and not self.custom_parameters
        ):
            raise ValueError(
                "at least one of profile_id, parameter_keys, parameter_names, "
                "or custom_parameters is required"
            )
        return self


@router.get("/parameter-profiles", response_model=ParameterProfilesResponse)
async def list_parameter_profiles(
    service: Annotated[ExtractionService, Depends(get_extraction_service)],
    device_type: Annotated[
        str | None, Query(description="Filter by device type or profile id")
    ] = None,
) -> ParameterProfilesResponse:
    profiles = service.list_profiles(device_type=device_type)
    return ParameterProfilesResponse(total_count=len(profiles), profiles=profiles)


@router.post("/parameter-extractions", response_model=ExtractionJobRecord)
async def create_parameter_extraction(
    body: ParameterExtractionRequest,
    response: Response,
    service: Annotated[ExtractionService, Depends(get_extraction_service)],
) -> ExtractionJobRecord:
    try:
        job = await service.start_extraction(
            document_ids=body.document_ids,
            component_code=body.component_code,
            profile_id=body.profile_id,
            parameter_keys=body.parameter_keys,
            parameter_names=body.parameter_names,
            custom_parameters=body.custom_parameters,
            target_mpn=body.target_mpn,
            force_refresh=body.force_refresh,
            wait=body.wait,
            wait_timeout_seconds=body.wait_timeout_seconds,
        )
    except ReadingError as exc:
        raise _raise_reading_error(exc) from exc
    if job.status in {JobStatus.PENDING, JobStatus.RUNNING}:
        response.status_code = status.HTTP_202_ACCEPTED
    else:
        response.status_code = status.HTTP_200_OK
    return job


@router.get("/parameter-extractions/{job_id}", response_model=ExtractionJobRecord)
async def get_parameter_extraction_job(
    job_id: str,
    service: Annotated[ExtractionService, Depends(get_extraction_service)],
) -> ExtractionJobRecord:
    job = await service.get_job(job_id)
    if job is None:
        raise AppError(
            code=ErrorCode.NOT_FOUND,
            message="parameter extraction job not found",
            status_code=404,
            details={"job_id": job_id},
        )
    return job


@router.get("/documents/{document_id}/parameters", response_model=DocumentParametersPage)
async def get_document_parameters(
    document_id: str,
    service: Annotated[ExtractionService, Depends(get_extraction_service)],
    parameter_keys: Annotated[
        list[str] | None,
        Query(description="Filter to specific parameter keys (repeatable query param)"),
    ] = None,
    section_domain: Annotated[SectionDomain | None, Query()] = None,
    mpn: Annotated[str | None, Query(min_length=1, max_length=128)] = None,
    include_not_found: Annotated[bool, Query()] = False,
    cursor: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> DocumentParametersPage:
    try:
        return await service.get_document_parameters(
            document_id,
            parameter_keys=parameter_keys,
            section_domain=section_domain,
            mpn=mpn,
            include_not_found=include_not_found,
            cursor=cursor,
            limit=limit,
        )
    except ReadingError as exc:
        raise _raise_reading_error(exc) from exc


@router.post("/parameters:compare", response_model=ParameterComparisonResult)
async def compare_parameters(
    body: ParameterCompareRequest,
    service: Annotated[ExtractionService, Depends(get_extraction_service)],
) -> ParameterComparisonResult:
    try:
        return await service.compare_parameters(
            mode=body.mode,
            document_ids=body.document_ids,
            component_code=body.component_code,
            profile_id=body.profile_id,
            parameter_keys=body.parameter_keys,
            parameter_names=body.parameter_names,
            custom_parameters=body.custom_parameters,
            target_mpn=body.target_mpn,
            auto_extract=body.auto_extract,
            force_refresh=body.force_refresh,
        )
    except ReadingError as exc:
        raise _raise_reading_error(exc) from exc
