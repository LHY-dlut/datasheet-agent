from __future__ import annotations

import asyncio
import math
from enum import Enum
from typing import Any

from llama_index.core.base.base_retriever import BaseRetriever
from llama_index.core.schema import NodeWithScore, QueryBundle, TextNode

from datasheet_agent.adapters.elasticsearch import ElasticsearchChunkStore
from datasheet_agent.adapters.xinference import XinferenceClient
from datasheet_agent.domain import Chunk
from datasheet_agent.normalization.retrieval_text import normalize_query


class RetrievalMode(str, Enum):
    BM25 = "bm25"
    VECTOR = "vector"
    HYBRID = "hybrid"


def _positive_finite(name: str, value: float) -> float:
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"{name} must be a finite positive number, got {value!r}")
    return float(value)


def effective_rrf_weights(bm25_weight: float, vector_weight: float) -> tuple[float, float]:
    """Normalize requested channel weights so they sum to 2.

    A 1:1 request stays exactly 1:1, so weighted RRF with defaults reproduces
    the historical unweighted ``1/(k + rank)`` scores bit-for-bit.  A 7:3
    request becomes 1.4:0.6, keeping the fused-score magnitude comparable
    across weight profiles.
    """

    bm25 = _positive_finite("bm25_weight", bm25_weight)
    vector = _positive_finite("vector_weight", vector_weight)
    total = bm25 + vector
    return 2 * bm25 / total, 2 * vector / total


class HybridRetriever(BaseRetriever):  # type: ignore[misc]
    """LlamaIndex retriever backed by document-scoped ES BM25 and kNN channels."""

    def __init__(
        self,
        *,
        store: ElasticsearchChunkStore,
        models: XinferenceClient,
        embedding_model: str,
        document_id: str,
        mode: RetrievalMode = RetrievalMode.HYBRID,
        bm25_top_k: int = 50,
        vector_top_k: int = 50,
        num_candidates: int = 300,
        rrf_window: int = 60,
        rank_constant: int = 60,
        bm25_rrf_weight: float = 1.0,
        vector_rrf_weight: float = 1.0,
    ) -> None:
        super().__init__()
        self.store = store
        self.models = models
        self.embedding_model = embedding_model
        self.document_id = document_id
        self.mode = mode
        self.bm25_top_k = bm25_top_k
        self.vector_top_k = vector_top_k
        self.num_candidates = num_candidates
        self.rrf_window = rrf_window
        self.rank_constant = rank_constant
        # Requested weights are recorded verbatim; the fused score uses the
        # normalized pair (sum = 2).  Weights only apply to HYBRID mode — the
        # single-channel modes keep their raw channel score and ranking.
        self.bm25_rrf_weight = _positive_finite("bm25_rrf_weight", bm25_rrf_weight)
        self.vector_rrf_weight = _positive_finite("vector_rrf_weight", vector_rrf_weight)
        self.effective_bm25_rrf_weight, self.effective_vector_rrf_weight = effective_rrf_weights(
            self.bm25_rrf_weight, self.vector_rrf_weight
        )

    def _retrieve(self, query_bundle: QueryBundle) -> list[NodeWithScore]:
        raise RuntimeError("HybridRetriever is asynchronous; call aretrieve()")

    async def _aretrieve(self, query_bundle: QueryBundle) -> list[NodeWithScore]:
        question = normalize_query(query_bundle.query_str.strip())
        if not question:
            return []

        bm25_hits: list[dict[str, Any]] = []
        vector_hits: list[dict[str, Any]] = []
        tasks: list[asyncio.Task[list[dict[str, Any]]]] = []
        channels: list[str] = []
        if self.mode in {RetrievalMode.BM25, RetrievalMode.HYBRID}:
            tasks.append(
                asyncio.create_task(
                    self.store.bm25_search(self.document_id, question, self.bm25_top_k)
                )
            )
            channels.append("bm25")
        if self.mode in {RetrievalMode.VECTOR, RetrievalMode.HYBRID}:
            vectors = await self.models.embed([question], self.embedding_model)
            tasks.append(
                asyncio.create_task(
                    self.store.vector_search(
                        self.document_id,
                        vectors[0],
                        size=self.vector_top_k,
                        num_candidates=self.num_candidates,
                    )
                )
            )
            channels.append("vector")
        for channel, hits in zip(channels, await asyncio.gather(*tasks), strict=True):
            if channel == "bm25":
                bm25_hits = hits
            else:
                vector_hits = hits
        return self._fuse(bm25_hits, vector_hits)

    def _fuse(
        self, bm25_hits: list[dict[str, Any]], vector_hits: list[dict[str, Any]]
    ) -> list[NodeWithScore]:
        entries: dict[str, dict[str, Any]] = {}
        channel_weights = {
            "bm25": self.effective_bm25_rrf_weight,
            "vector": self.effective_vector_rrf_weight,
        }
        for channel, hits in (("bm25", bm25_hits), ("vector", vector_hits)):
            weight = channel_weights[channel]
            for rank, hit in enumerate(hits[: self.rrf_window], start=1):
                chunk = self.store.chunk_from_hit(hit)
                if chunk.document_id != self.document_id:
                    continue
                entry = entries.setdefault(
                    chunk.chunk_id,
                    {"chunk": chunk, "rrf_score": 0.0},
                )
                entry[f"{channel}_rank"] = rank
                entry[f"{channel}_score"] = float(hit.get("_score") or 0.0)
                entry["rrf_score"] += weight / (self.rank_constant + rank)

        if self.mode is not RetrievalMode.HYBRID:
            channel = self.mode.value
            for entry in entries.values():
                entry["rrf_score"] = entry.get(f"{channel}_score", 0.0)
        ordered = sorted(entries.values(), key=lambda item: item["rrf_score"], reverse=True)
        return [self._node(entry) for entry in ordered[: self.rrf_window]]

    @staticmethod
    def _node(entry: dict[str, Any]) -> NodeWithScore:
        chunk: Chunk = entry["chunk"]
        metadata = chunk.model_dump(mode="json", exclude={"text_vector"})
        metadata.update(
            {
                "bm25_rank": entry.get("bm25_rank"),
                "bm25_score": entry.get("bm25_score"),
                "vector_rank": entry.get("vector_rank"),
                "vector_score": entry.get("vector_score"),
                "rrf_score": entry["rrf_score"],
            }
        )
        return NodeWithScore(
            node=TextNode(id_=chunk.chunk_id, text=chunk.retrieval_text, metadata=metadata),
            score=float(entry["rrf_score"]),
        )
