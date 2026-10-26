"""One-shot review-oriented datasheet investigation endpoint."""

import asyncio
import logging
import re
from time import monotonic

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator

from datasheet_agent.agent import review
from datasheet_agent.agent.review_models import ReviewResponse
from datasheet_agent.errors import AppError, ErrorCode

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/v1/datasheet-agent", tags=["datasheet-agent"])


def extract_component_code(question: str) -> str:
    codes = set(re.findall(r"(?<!\d)[0-9]{12}(?!\d)", question))
    if len(codes) != 1:
        raise ValueError("问题必须包含且仅包含一个不同的12位器件代码")
    return str(codes.pop())


class ReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1, max_length=4000)

    @field_validator("question", mode="before")
    @classmethod
    def normalize_question(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @field_validator("question")
    @classmethod
    def validate_code(cls, question: str) -> str:
        extract_component_code(question)
        return question


@router.post("/ask", response_model=ReviewResponse)
async def ask(body: ReviewRequest, request: Request) -> ReviewResponse:
    settings = request.app.state.settings
    if not settings.llm_url or not settings.llm_model:
        raise AppError(
            code=ErrorCode.CONFIGURATION_ERROR,
            message="agent model is not configured",
            status_code=503,
        )
    deadline = monotonic() + settings.review_timeout_seconds
    try:

        async def ensure_graph() -> None:
            async with request.app.state.review_agent_lock:
                if request.app.state.review_agent_graph is None:
                    request.app.state.review_agent_graph = await review.build_graph(settings)

        await asyncio.wait_for(ensure_graph(), timeout=max(0.001, deadline - monotonic()))
        graph = request.app.state.review_agent_graph
        result = await graph.ainvoke(
            {
                "question": body.question,
                "component_code": extract_component_code(body.question),
                "deadline": deadline,
            },
            config={"recursion_limit": settings.review_max_tool_calls * 4 + 10},
        )
        return ReviewResponse.model_validate(result["response"])
    except AppError:
        raise
    except TimeoutError:
        return ReviewResponse(
            status="failed",
            answer="请求预算耗尽，未能完成手册查证。",
            warnings=["请求初始化或执行超时"],
        )
    except Exception as exc:
        logger.exception("Review agent failed")
        raise AppError(
            code=ErrorCode.DEPENDENCY_UNAVAILABLE,
            message="datasheet agent could not complete the request",
            status_code=502,
        ) from exc
