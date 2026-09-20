from __future__ import annotations

from typing import Any

import pytest
from llama_index.core.schema import QueryBundle

from datasheet_agent.adapters.elasticsearch import ElasticsearchChunkStore
from datasheet_agent.domain import Chunk, ElementType
from datasheet_agent.retrieval import HybridRetriever, RetrievalMode


def _hit(chunk_id: str, score: float, document_id: str = "doc-a") -> dict[str, Any]:
    chunk = Chunk(
        chunk_id=chunk_id,
        document_id=document_id,
        element_type=ElementType.PARAGRAPH,
        text=chunk_id,
        retrieval_text=chunk_id,
        text_vector=[0.1, 0.2],
    )
    return {"_score": score, "_source": FakeStore._source(chunk)}


class FakeStore:
    _source = staticmethod(ElasticsearchChunkStore._source)
    chunk_from_hit = staticmethod(ElasticsearchChunkStore.chunk_from_hit)

    async def bm25_search(self, document_id: str, query: str, size: int) -> list[dict[str, Any]]:
        return [_hit("shared", 5), _hit("bm25", 4)]

    async def vector_search(
        self, document_id: str, vector: list[float], *, size: int, num_candidates: int
    ) -> list[dict[str, Any]]:
        return [_hit("vector", 0.9), _hit("shared", 0.8)]


class FakeModels:
    def __init__(self) -> None:
        self.embedded: list[str] = []

    async def embed(self, texts: list[str], model: str) -> list[list[float]]:
        self.embedded.extend(texts)
        return [[0.1, 0.2]]


@pytest.mark.asyncio
async def test_rrf_fuses_channels_and_keeps_rank_trace() -> None:
    retriever = HybridRetriever(
        store=FakeStore(),  # type: ignore[arg-type]
        models=FakeModels(),  # type: ignore[arg-type]
        embedding_model="embedding",
        document_id="doc-a",
        rank_constant=60,
    )

    nodes = await retriever.aretrieve(QueryBundle("question"))

    assert nodes[0].node.node_id == "shared"
    assert nodes[0].node.metadata["bm25_rank"] == 1
    assert nodes[0].node.metadata["vector_rank"] == 2
    assert nodes[0].node.metadata["rrf_score"] == pytest.approx(1 / 61 + 1 / 62)


def test_fusion_drops_hits_from_another_document() -> None:
    retriever = HybridRetriever(
        store=FakeStore(),  # type: ignore[arg-type]
        models=FakeModels(),  # type: ignore[arg-type]
        embedding_model="embedding",
        document_id="doc-a",
    )

    nodes = retriever._fuse([_hit("wrong", 10, "doc-b"), _hit("right", 5)], [])

    assert [node.node.node_id for node in nodes] == ["right"]


@pytest.mark.asyncio
async def test_embedding_input_is_normalized_before_embed() -> None:
    models = FakeModels()
    retriever = HybridRetriever(
        store=FakeStore(),  # type: ignore[arg-type]
        models=models,  # type: ignore[arg-type]
        embedding_model="embedding",
        document_id="doc-a",
        mode=RetrievalMode.VECTOR,
    )

    await retriever.aretrieve(QueryBundle(r"$1 2 5 ^ {\circ} C$ PDMAX"))

    assert models.embedded == [
        r"$1 2 5 ^ {\circ} C$ PDMAX" + "\nSearch aliases: 125 | maximum power dissipation"
    ]
