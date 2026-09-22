from __future__ import annotations

from typing import Any

import pytest
from llama_index.core.schema import QueryBundle

from datasheet_agent.adapters.elasticsearch import ElasticsearchChunkStore
from datasheet_agent.domain import Chunk, ElementType
from datasheet_agent.retrieval import (
    HybridRetriever,
    RetrievalMode,
    effective_rrf_weights,
)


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


class ScriptedStore(FakeStore):
    """Store with configurable per-channel hit lists."""

    def __init__(
        self,
        bm25: list[dict[str, Any]] | None = None,
        vector: list[dict[str, Any]] | None = None,
    ) -> None:
        self._bm25 = bm25 if bm25 is not None else []
        self._vector = vector if vector is not None else []

    async def bm25_search(self, document_id: str, query: str, size: int) -> list[dict[str, Any]]:
        return list(self._bm25)

    async def vector_search(
        self, document_id: str, vector: list[float], *, size: int, num_candidates: int
    ) -> list[dict[str, Any]]:
        return list(self._vector)


def _retriever(store: FakeStore, **kwargs: Any) -> HybridRetriever:
    defaults: dict[str, Any] = {
        "store": store,  # type: ignore[arg-type]
        "models": FakeModels(),  # type: ignore[arg-type]
        "embedding_model": "embedding",
        "document_id": "doc-a",
    }
    defaults.update(kwargs)
    return HybridRetriever(**defaults)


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


# ---------------------------------------------------------------------------
# Weighted RRF fusion.
# ---------------------------------------------------------------------------


def test_effective_rrf_weights_normalize_to_sum_two() -> None:
    assert effective_rrf_weights(1.0, 1.0) == (1.0, 1.0)
    assert effective_rrf_weights(7.0, 3.0) == pytest.approx((1.4, 0.6))
    assert effective_rrf_weights(8.0, 2.0) == pytest.approx((1.6, 0.4))
    assert effective_rrf_weights(9.0, 1.0) == pytest.approx((1.8, 0.2))
    # Scale invariance: only the ratio matters.
    assert effective_rrf_weights(70.0, 30.0) == pytest.approx((1.4, 0.6))
    for invalid in (0.0, -1.0, float("inf"), float("nan")):
        with pytest.raises(ValueError, match="finite positive"):
            effective_rrf_weights(invalid, 1.0)


def test_weighted_rrf_matches_expected_math() -> None:
    retriever = _retriever(
        ScriptedStore(
            bm25=[_hit("shared", 5), _hit("bm25", 4)],
            vector=[_hit("vector", 0.9), _hit("shared", 0.8)],
        ),
        bm25_rrf_weight=7.0,
        vector_rrf_weight=3.0,
    )

    assert retriever.effective_bm25_rrf_weight == pytest.approx(1.4)
    assert retriever.effective_vector_rrf_weight == pytest.approx(0.6)

    nodes = retriever._fuse(
        [_hit("shared", 5), _hit("bm25", 4)], [_hit("vector", 0.9), _hit("shared", 0.8)]
    )
    by_id = {node.node.node_id: node for node in nodes}
    assert by_id["shared"].node.metadata["rrf_score"] == pytest.approx(1.4 / 61 + 0.6 / 62)
    assert by_id["bm25"].node.metadata["rrf_score"] == pytest.approx(1.4 / 62)
    assert by_id["vector"].node.metadata["rrf_score"] == pytest.approx(0.6 / 61)


def test_default_weights_reproduce_unweighted_scores_exactly() -> None:
    store = ScriptedStore(
        bm25=[_hit("shared", 5), _hit("bm25", 4)],
        vector=[_hit("vector", 0.9), _hit("shared", 0.8)],
    )
    default_nodes = _retriever(store)._fuse(
        [_hit("shared", 5), _hit("bm25", 4)], [_hit("vector", 0.9), _hit("shared", 0.8)]
    )
    explicit_nodes = _retriever(store, bm25_rrf_weight=1.0, vector_rrf_weight=1.0)._fuse(
        [_hit("shared", 5), _hit("bm25", 4)], [_hit("vector", 0.9), _hit("shared", 0.8)]
    )

    assert [node.node.node_id for node in default_nodes] == [
        node.node.node_id for node in explicit_nodes
    ]
    for default, explicit in zip(default_nodes, explicit_nodes, strict=True):
        # Exact equality, not approx: 1:1 effective weights stay exactly 1.0,
        # so the weighted path is bit-for-bit the original RRF formula.
        assert default.node.metadata["rrf_score"] == explicit.node.metadata["rrf_score"]
    by_id = {node.node.node_id: node for node in default_nodes}
    assert by_id["shared"].node.metadata["rrf_score"] == pytest.approx(1 / 61 + 1 / 62)
    assert by_id["bm25"].node.metadata["rrf_score"] == pytest.approx(1 / 62)
    assert by_id["vector"].node.metadata["rrf_score"] == pytest.approx(1 / 61)


def test_heavier_bm25_weight_reorders_candidates() -> None:
    bm25_hits = [_hit("a", 5), _hit("b", 4)]
    vector_hits = [_hit("c", 0.9), _hit("a", 0.8)]

    balanced = _retriever(ScriptedStore(), bm25_rrf_weight=1.0, vector_rrf_weight=1.0)._fuse(
        bm25_hits, vector_hits
    )
    bm25_heavy = _retriever(ScriptedStore(), bm25_rrf_weight=9.0, vector_rrf_weight=1.0)._fuse(
        bm25_hits, vector_hits
    )

    # 1:1 → a > c > b; 9:1 (effective 1.8:0.2) → a > b > c.
    assert [node.node.node_id for node in balanced] == ["a", "c", "b"]
    assert [node.node.node_id for node in bm25_heavy] == ["a", "b", "c"]


def test_missing_vector_channel_scores_bm25_with_weight() -> None:
    retriever = _retriever(ScriptedStore(), bm25_rrf_weight=7.0, vector_rrf_weight=3.0)
    nodes = retriever._fuse([_hit("x", 5), _hit("y", 4)], [])

    assert [node.node.node_id for node in nodes] == ["x", "y"]
    assert nodes[0].node.metadata["rrf_score"] == pytest.approx(1.4 / 61)
    assert nodes[1].node.metadata["rrf_score"] == pytest.approx(1.4 / 62)


def test_duplicate_chunk_across_channels_fuses_into_one_node() -> None:
    retriever = _retriever(ScriptedStore(), bm25_rrf_weight=1.0, vector_rrf_weight=1.0)
    nodes = retriever._fuse([_hit("same", 5)], [_hit("other", 0.9), _hit("same", 0.8)])

    by_id = {node.node.node_id: node for node in nodes}
    assert set(by_id) == {"same", "other"}
    assert by_id["same"].node.metadata["bm25_rank"] == 1
    assert by_id["same"].node.metadata["vector_rank"] == 2
    assert by_id["same"].node.metadata["rrf_score"] == pytest.approx(1 / 61 + 1 / 62)


def test_equal_scores_keep_channel_insertion_order() -> None:
    retriever = _retriever(ScriptedStore())

    nodes = retriever._fuse([_hit("bm25-first", 5)], [_hit("vector-only", 0.9)])

    # Both chunks contribute exactly 1/61; the stable sort must keep the
    # bm25-inserted chunk ahead of the vector-inserted one.
    assert [node.node.node_id for node in nodes] == ["bm25-first", "vector-only"]


@pytest.mark.parametrize("weight", [0.0, -1.0, float("inf"), float("nan")])
def test_retriever_rejects_invalid_weights(weight: float) -> None:
    with pytest.raises(ValueError, match="finite positive"):
        _retriever(ScriptedStore(), bm25_rrf_weight=weight, vector_rrf_weight=1.0)
    with pytest.raises(ValueError, match="finite positive"):
        _retriever(ScriptedStore(), bm25_rrf_weight=1.0, vector_rrf_weight=weight)


def test_pure_bm25_mode_ignores_weights() -> None:
    bm25_hits = [_hit("x", 5.0), _hit("y", 4.0)]
    default = _retriever(ScriptedStore(), mode=RetrievalMode.BM25)
    weighted = _retriever(
        ScriptedStore(), mode=RetrievalMode.BM25, bm25_rrf_weight=9.0, vector_rrf_weight=1.0
    )

    default_nodes = default._fuse(bm25_hits, [])
    weighted_nodes = weighted._fuse(bm25_hits, [])

    assert [node.node.node_id for node in default_nodes] == ["x", "y"]
    assert [node.node.node_id for node in weighted_nodes] == ["x", "y"]
    for default_node, weighted_node in zip(default_nodes, weighted_nodes, strict=True):
        assert default_node.node.metadata["rrf_score"] == weighted_node.node.metadata["rrf_score"]
    # Channel scores stay raw in single-channel mode.
    assert [node.node.metadata["rrf_score"] for node in weighted_nodes] == [5.0, 4.0]


def test_pure_vector_mode_ignores_weights() -> None:
    vector_hits = [_hit("x", 0.9), _hit("y", 0.8)]
    weighted = _retriever(
        ScriptedStore(),
        mode=RetrievalMode.VECTOR,
        bm25_rrf_weight=9.0,
        vector_rrf_weight=1.0,
    )

    nodes = weighted._fuse([], vector_hits)

    assert [node.node.node_id for node in nodes] == ["x", "y"]
    assert nodes[0].node.metadata["rrf_score"] == 0.9
