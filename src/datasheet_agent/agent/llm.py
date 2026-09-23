"""Structured-JSON LLM port for the agent graph.

The port turns one prompt into one validated Pydantic model. The production
implementation reuses the deployment's OpenAI-compatible endpoint through
LlamaIndex's ``OpenAILike``, configured from the same ``DATASHEET_LLM_*``
settings every other service uses. Raw completions are parsed to a JSON
object and validated against the target schema; invalid output triggers at
most ``max_repair_attempts`` repair round-trips before the port gives up
with :class:`AgentLLMError`.
"""

from __future__ import annotations

import json
import logging
from typing import Protocol, TypeVar

from llama_index.llms.openai_like import OpenAILike
from pydantic import BaseModel, ValidationError

from datasheet_agent.config import Settings

from .prompts import format_json_repair_prompt

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

_MAX_PROMPT_CHARS_LOG = 500


class AgentLLMError(Exception):
    """The LLM did not return output validating as the requested schema."""


def _extract_json_object(text: str) -> dict[str, object]:
    """Find the last complete top-level JSON object in a completion."""

    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = stripped.removeprefix("```json").removeprefix("```")
        stripped = stripped.removesuffix("```").strip()
    decoder = json.JSONDecoder()
    objects: list[tuple[int, dict[str, object]]] = []
    for index, character in enumerate(stripped):
        if character != "{":
            continue
        try:
            payload, end = decoder.raw_decode(stripped[index:])
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict):
            objects.append((index + end, payload))
    if not objects:
        raise ValueError("no complete JSON object in completion")
    return max(objects, key=lambda item: item[0])[1]


class AgentLLMPort(Protocol):
    """Minimal protocol the graph needs from a structured LLM."""

    async def complete_structured(self, prompt: str, output_model: type[T]) -> T: ...


class OpenAILikeAgentLLM(AgentLLMPort):
    """``AgentLLMPort`` over a shared OpenAI-compatible deployment."""

    def __init__(self, llm: OpenAILike, *, max_repair_attempts: int = 2) -> None:
        self._llm = llm
        self._max_repair_attempts = max_repair_attempts

    @classmethod
    def from_settings(cls, settings: Settings) -> OpenAILikeAgentLLM:
        """Build the adapter from ``DATASHEET_LLM_*`` settings (as main.py does)."""

        if settings.llm_url is None or settings.llm_model is None:
            raise ValueError("settings.llm_url and settings.llm_model are required")
        llm = OpenAILike(
            model=settings.llm_model,
            api_base=str(settings.llm_url).rstrip("/"),
            api_key=(
                settings.llm_api_key.get_secret_value() if settings.llm_api_key else "not-required"
            ),
            context_window=settings.llm_context_window or 32_768,
            max_tokens=settings.llm_max_tokens,
            additional_kwargs={"response_format": {"type": "json_object"}},
            timeout=settings.llm_request_timeout_seconds,
            is_chat_model=True,
        )
        return cls(llm)

    async def complete_structured(self, prompt: str, output_model: type[T]) -> T:
        text = (await self._llm.acomplete(prompt)).text
        attempts = 0
        while True:
            try:
                payload = _extract_json_object(text)
                return output_model.model_validate(payload)
            except (ValueError, ValidationError) as exc:
                if attempts >= self._max_repair_attempts:
                    logger.warning(
                        "agent LLM output failed schema validation after %d repair(s): %s",
                        attempts,
                        str(exc)[:_MAX_PROMPT_CHARS_LOG],
                    )
                    raise AgentLLMError(
                        f"LLM output failed {output_model.__name__} validation "
                        f"after {attempts + 1} attempt(s): {exc}"
                    ) from exc
                attempts += 1
                repair_prompt = format_json_repair_prompt(prompt, text, str(exc))
                text = (await self._llm.acomplete(repair_prompt)).text


__all__ = [
    "AgentLLMError",
    "AgentLLMPort",
    "OpenAILikeAgentLLM",
]
