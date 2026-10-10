"""Single-question HTTP entry point for the tool-calling chat agent."""

import logging
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field

from datasheet_agent.agent import chat
from datasheet_agent.api.retrieval import _require_ready, get_repository
from datasheet_agent.errors import AppError, ErrorCode
from datasheet_agent.ingestion.repository import DocumentRepository

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/v1", tags=["agent"])


class AskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: str = Field(min_length=1)
    question: str = Field(min_length=1, max_length=4000)


class AskResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: str
    answer: str = Field(min_length=1)


async def get_agent(request: Request) -> Any:
    settings = request.app.state.settings
    if not settings.llm_url or not settings.llm_model:
        raise AppError(
            code=ErrorCode.CONFIGURATION_ERROR,
            message="agent model is not configured",
            status_code=503,
        )
    async with request.app.state.agent_lock:
        if request.app.state.agent_graph is None:
            request.app.state.agent_graph = await chat.build_graph(settings)
        return request.app.state.agent_graph


@router.post("/ask", response_model=AskResponse)
async def ask(
    body: AskRequest,
    request: Request,
    repository: Annotated[DocumentRepository, Depends(get_repository)],
) -> AskResponse:
    await _require_ready(repository, body.document_id)
    try:
        graph = await get_agent(request)
        answer = await chat.answer_question(graph, body.document_id, body.question)
    except AppError:
        raise
    except Exception as exc:
        logger.exception("agent question failed")
        raise AppError(
            code=ErrorCode.DEPENDENCY_UNAVAILABLE,
            message="agent could not produce a final answer",
            status_code=502,
        ) from exc
    return AskResponse(document_id=body.document_id, answer=answer)
