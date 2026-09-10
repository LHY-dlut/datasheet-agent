from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import httpx
from pydantic import BaseModel, ConfigDict


class ExternalModelError(RuntimeError):
    pass


class RerankResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    index: int
    score: float


class XinferenceClient:
    """Async client for Xinference's OpenAI-compatible embedding and rerank APIs."""

    def __init__(
        self,
        base_url: str,
        *,
        api_key: str | None = None,
        timeout_seconds: float = 60.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            headers=headers,
            timeout=httpx.Timeout(timeout_seconds),
            transport=transport,
        )

    async def close(self) -> None:
        await self._client.aclose()

    async def embed(self, texts: Sequence[str], model: str) -> list[list[float]]:
        if not texts:
            return []
        response = await self._client.post(
            "/v1/embeddings", json={"model": model, "input": list(texts)}
        )
        payload = self._response_json(response, "embedding")
        rows = payload.get("data")
        if not isinstance(rows, list):
            raise ExternalModelError("embedding response has no data array")
        ordered = sorted(rows, key=lambda item: int(item.get("index", 0)))
        vectors = [item.get("embedding") for item in ordered]
        if len(vectors) != len(texts) or not all(isinstance(vector, list) for vector in vectors):
            raise ExternalModelError("embedding response does not match input batch")
        return [[float(value) for value in vector] for vector in vectors]

    async def rerank(
        self,
        query: str,
        documents: Sequence[str],
        model: str,
        *,
        top_n: int,
    ) -> list[RerankResult]:
        if not documents:
            return []
        response = await self._client.post(
            "/v1/rerank",
            json={
                "model": model,
                "query": query,
                "documents": list(documents),
                "top_n": min(top_n, len(documents)),
            },
        )
        payload = self._response_json(response, "rerank")
        rows = payload.get("results")
        if not isinstance(rows, list):
            raise ExternalModelError("rerank response has no results array")
        results: list[RerankResult] = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            score = row.get("relevance_score", row.get("score"))
            if isinstance(row.get("index"), int) and isinstance(score, (int, float)):
                results.append(RerankResult(index=row["index"], score=float(score)))
        return results

    @staticmethod
    def _response_json(response: httpx.Response, operation: str) -> dict[str, Any]:
        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise ExternalModelError(
                f"{operation} service returned HTTP {response.status_code}"
            ) from exc
        try:
            payload = response.json()
        except ValueError as exc:
            raise ExternalModelError(f"{operation} service returned invalid JSON") from exc
        if not isinstance(payload, dict):
            raise ExternalModelError(f"{operation} service returned invalid payload")
        return payload
