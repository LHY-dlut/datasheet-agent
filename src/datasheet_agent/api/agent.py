"""REST API for persistent datasheet agent runs.

Runs are created asynchronously: ``POST /v1/agent/runs`` persists a queued
run and returns 202; clients poll ``GET /runs/{id}``, page through
``GET /runs/{id}/events`` (cursor = event ``id``), resume a
``waiting_user`` run via ``POST /runs/{id}/messages`` and stop it via
``POST /runs/{id}/cancel``.

Delegated SRM credentials arrive as paired ``coclaw-*`` request headers and
are only materialized into an in-memory :class:`MCPAuthHeaders`; they are
never echoed in responses, events or the run database.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, cast

from fastapi import APIRouter, Depends, Header, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError

from datasheet_agent.adapters.zte_sso import LocalSSOError, LocalSSOProvider
from datasheet_agent.agent.manager import (
    AgentRunManager,
    CredentialsRequiredError,
    RunNotFoundError,
    RunStateError,
)
from datasheet_agent.agent.mcp_client import MCPAuthHeaders
from datasheet_agent.agent.models import AgentAnswer, AgentDocumentRef, AgentRequest
from datasheet_agent.agent.repository import RunConflictError, RunStatus
from datasheet_agent.errors import AppError, ErrorCode

router = APIRouter(prefix="/v1/agent/runs", tags=["agent"])


class CreateAgentRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1, max_length=4000)
    document_id: str | None = Field(default=None, min_length=1, max_length=200)
    component_code: str | None = Field(default=None, pattern=r"^\d{12}$")
    file_name: str | None = Field(default=None, min_length=1, max_length=512)
    client_request_id: str | None = Field(default=None, min_length=1, max_length=200)


class AgentRunMessageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str | None = Field(default=None, min_length=1, max_length=4000)
    selected_file_name: str | None = Field(default=None, min_length=1, max_length=512)


class AgentRunError(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str
    message: str


class AgentRunResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_id: str
    client_request_id: str | None
    status: RunStatus
    current_node: str | None
    waiting_reason: str | None
    interrupt: dict[str, Any] | None
    answer: AgentAnswer | None
    document: AgentDocumentRef | None
    tool_calls: int = Field(ge=0)
    warnings: list[str]
    error: AgentRunError | None
    next_poll_at: datetime | None
    cancel_requested: bool
    created_at: datetime
    updated_at: datetime


class AgentRunEventResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int = Field(ge=1)
    run_id: str
    type: str
    payload: dict[str, Any]
    created_at: datetime


class AgentRunEventsResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    events: list[AgentRunEventResponse]
    next_cursor: int | None


def get_agent_manager(request: Request) -> AgentRunManager:
    manager = getattr(request.app.state, "agent_manager", None)
    if manager is None:
        raise AppError(
            code=ErrorCode.CONFIGURATION_ERROR,
            message="agent runtime is not configured",
            status_code=503,
        )
    return cast(AgentRunManager, manager)


async def get_optional_auth(
    employee_number: Annotated[str | None, Header(alias="coclaw-empno")] = None,
    token: Annotated[str | None, Header(alias="coclaw-token")] = None,
    app_code: Annotated[str | None, Header(alias="coclaw-appcode")] = None,
) -> MCPAuthHeaders | None:
    if employee_number and token:
        return MCPAuthHeaders(
            coclaw_empno=employee_number,
            coclaw_token=SecretStr(token),
            coclaw_appcode=app_code or "",
        )
    if employee_number or token:
        raise AppError(
            code=ErrorCode.UNAUTHORIZED,
            message="coclaw-empno and coclaw-token headers must be provided together",
            status_code=401,
        )
    return None


async def _development_auth(request: Request) -> MCPAuthHeaders | None:
    """Resolve delegated credentials from local UDS only in development."""

    if request.app.state.settings.environment != "development":
        return None
    provider = cast(
        LocalSSOProvider | None,
        getattr(request.app.state, "local_sso_client", None),
    )
    if provider is None:
        return None
    try:
        credentials = await provider.get_credentials()
    except LocalSSOError as exc:
        raise AppError(
            code=ErrorCode.UNAUTHORIZED,
            message="local SSO credentials are unavailable",
            status_code=401,
        ) from exc
    return MCPAuthHeaders(
        coclaw_empno=credentials.employee_number,
        coclaw_token=SecretStr(credentials.token),
        coclaw_appcode=credentials.app_code,
    )


def _run_response(record: Any) -> AgentRunResponse:
    return AgentRunResponse(
        run_id=record.run_id,
        client_request_id=record.client_request_id,
        status=record.status,
        current_node=record.current_node,
        waiting_reason=record.waiting_reason,
        interrupt=record.interrupt,
        answer=AgentAnswer.model_validate(record.answer) if record.answer else None,
        document=AgentDocumentRef.model_validate(record.document) if record.document else None,
        tool_calls=record.tool_calls,
        warnings=list(record.warnings),
        error=AgentRunError.model_validate(record.error) if record.error else None,
        next_poll_at=record.next_poll_at,
        cancel_requested=record.cancel_requested,
        created_at=record.created_at,
        updated_at=record.updated_at,
    )


def _manager_error(exc: Exception) -> AppError:
    if isinstance(exc, RunNotFoundError):
        return AppError(code=ErrorCode.NOT_FOUND, message=str(exc), status_code=404)
    if isinstance(exc, CredentialsRequiredError):
        return AppError(code=ErrorCode.UNAUTHORIZED, message=str(exc), status_code=401)
    if isinstance(exc, RunStateError | RunConflictError):
        return AppError(code=ErrorCode.CONFLICT, message=str(exc), status_code=409)
    return AppError(code=ErrorCode.INTERNAL_ERROR, message=str(exc), status_code=500)


@router.post("", response_model=AgentRunResponse, status_code=status.HTTP_202_ACCEPTED)
async def create_run(
    body: CreateAgentRunRequest,
    request_context: Request,
    manager: Annotated[AgentRunManager, Depends(get_agent_manager)],
    auth: Annotated[MCPAuthHeaders | None, Depends(get_optional_auth)],
) -> AgentRunResponse:
    try:
        request = AgentRequest.model_validate(body.model_dump(exclude={"client_request_id"}))
    except ValidationError as exc:
        raise AppError(
            code=ErrorCode.INVALID_REQUEST,
            message=exc.errors()[0].get("msg", "invalid agent request"),
            status_code=422,
        ) from exc
    if request.component_code is not None and auth is None:
        auth = await _development_auth(request_context)
    if request.component_code is not None and auth is None:
        raise AppError(
            code=ErrorCode.UNAUTHORIZED,
            message=(
                "component_code runs require delegated SRM credentials: "
                "provide coclaw-empno and coclaw-token headers"
            ),
            status_code=401,
        )
    try:
        record, _created = await manager.submit(
            request, client_request_id=body.client_request_id, auth=auth
        )
    except RunConflictError as exc:
        raise _manager_error(exc) from exc
    return _run_response(record)


@router.get("/{run_id}", response_model=AgentRunResponse)
async def get_run(
    run_id: str,
    manager: Annotated[AgentRunManager, Depends(get_agent_manager)],
) -> AgentRunResponse:
    try:
        record = await manager.get_run(run_id)
    except RunNotFoundError as exc:
        raise _manager_error(exc) from exc
    return _run_response(record)


@router.post(
    "/{run_id}/messages",
    response_model=AgentRunResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def send_message(
    run_id: str,
    body: AgentRunMessageRequest,
    request_context: Request,
    manager: Annotated[AgentRunManager, Depends(get_agent_manager)],
    auth: Annotated[MCPAuthHeaders | None, Depends(get_optional_auth)],
) -> AgentRunResponse:
    try:
        if auth is None:
            record = await manager.get_run(run_id)
            if record.request.component_code is not None:
                auth = await _development_auth(request_context)
        record = await manager.resume_with_message(
            run_id,
            message=body.message,
            selected_file_name=body.selected_file_name,
            auth=auth,
        )
    except (RunNotFoundError, RunStateError, CredentialsRequiredError) as exc:
        raise _manager_error(exc) from exc
    return _run_response(record)


@router.post(
    "/{run_id}/cancel",
    response_model=AgentRunResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def cancel_run(
    run_id: str,
    manager: Annotated[AgentRunManager, Depends(get_agent_manager)],
) -> AgentRunResponse:
    try:
        record = await manager.cancel(run_id)
    except (RunNotFoundError, RunStateError) as exc:
        raise _manager_error(exc) from exc
    return _run_response(record)


@router.get("/{run_id}/events", response_model=AgentRunEventsResponse)
async def list_events(
    run_id: str,
    manager: Annotated[AgentRunManager, Depends(get_agent_manager)],
    cursor: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> AgentRunEventsResponse:
    try:
        events, next_cursor = await manager.list_events(run_id, after_id=cursor, limit=limit)
    except RunNotFoundError as exc:
        raise _manager_error(exc) from exc
    return AgentRunEventsResponse(
        events=[
            AgentRunEventResponse(
                id=event.id,
                run_id=event.run_id,
                type=event.type,
                payload=event.payload,
                created_at=event.created_at,
            )
            for event in events
        ],
        next_cursor=next_cursor,
    )
