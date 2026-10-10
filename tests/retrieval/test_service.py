from __future__ import annotations

import asyncio

import pytest
from llama_index.core.schema import NodeWithScore, QueryBundle, TextNode
from pydantic import ValidationError

from datasheet_agent.adapters.xinference import RerankResult
from datasheet_agent.config import Settings
from datasheet_agent.retrieval.service import (
    RerankPostprocessor,
    RetrievalService,
    SearchBatchQuery,
)


class FakeModels:
    async def rerank(
        self, query: str, documents: list[str], model: str, *, top_n: int
    ) -> list[RerankResult]:
        return [RerankResult(index=1, score=0.9), RerankResult(index=0, score=0.2)]


@pytest.mark.asyncio
async def test_rerank_postprocessor_reorders_and_records_score() -> None:
    processor = RerankPostprocessor(
        models=FakeModels(),  # type: ignore[arg-type]
        model="reranker",
        top_n=2,
    )
    nodes = [
        NodeWithScore(node=TextNode(id_="a", text="A"), score=0.1),
        NodeWithScore(node=TextNode(id_="b", text="B"), score=0.2),
    ]

    ranked = await processor.apostprocess_nodes(nodes, QueryBundle("q"))

    assert [item.node.node_id for item in ranked] == ["b", "a"]
    assert ranked[0].node.metadata["rerank_score"] == 0.9


@pytest.mark.asyncio
async def test_rerank_weight_zero_preserves_order_and_score() -> None:
    processor = RerankPostprocessor(
        models=FakeModels(),  # type: ignore[arg-type]
        model="reranker",
        top_n=2,
        raw_rank_weight=0.0,
    )
    nodes = [
        NodeWithScore(node=TextNode(id_="a", text="A"), score=0.1),
        NodeWithScore(node=TextNode(id_="b", text="B"), score=0.2),
    ]

    ranked = await processor.apostprocess_nodes(nodes, QueryBundle("q"))

    assert [item.node.node_id for item in ranked] == ["b", "a"]
    assert [item.score for item in ranked] == [0.9, 0.2]
    assert ranked[0].node.metadata["rerank_score"] == 0.9
    assert ranked[1].node.metadata["rerank_score"] == 0.2


@pytest.mark.asyncio
async def test_rerank_weight_positive_boosts_raw_top_candidate_and_keeps_rerank_score() -> None:
    class Ranker:
        async def rerank(
            self, query: str, documents: list[str], model: str, *, top_n: int
        ) -> list[RerankResult]:
            return [
                RerankResult(index=1, score=0.9),  # b: raw rank 2, rerank rank 1
                RerankResult(index=3, score=0.8),  # d: raw rank 4, rerank rank 2
                RerankResult(index=0, score=0.2),  # a: raw rank 1, rerank rank 3
            ]

    processor = RerankPostprocessor(
        models=Ranker(),  # type: ignore[arg-type]
        model="reranker",
        top_n=3,
        raw_rank_weight=0.4,
    )
    nodes = [
        NodeWithScore(node=TextNode(id_="a", text="A"), score=0.1),
        NodeWithScore(node=TextNode(id_="b", text="B"), score=0.2),
        NodeWithScore(node=TextNode(id_="c", text="C"), score=0.3),
        NodeWithScore(node=TextNode(id_="d", text="D"), score=0.4),
    ]

    ranked = await processor.apostprocess_nodes(nodes, QueryBundle("q"))

    # a (raw rank 1, rerank rank 3) 的融合分 0.4/1+0.6/3=0.6 高于 d (0.4/4+0.6/2=0.4)，
    # 因此 raw 高位但 rerank 低位的 a 上升到 d 之前。
    assert [item.node.node_id for item in ranked] == ["b", "a", "d"]
    assert ranked[0].node.metadata["rerank_score"] == 0.9
    assert ranked[1].node.metadata["rerank_score"] == 0.2
    assert ranked[2].node.metadata["rerank_score"] == 0.8
    # NodeWithScore.score 为融合分，不应覆盖 metadata 中的真实 rerank_score。
    assert ranked[1].score == pytest.approx(0.4 / 1 + 0.6 / 3)
    assert ranked[1].node.metadata["rerank_score"] == 0.2


def test_rerank_raw_rank_weight_boundary_validation() -> None:
    Settings(rerank_raw_rank_weight=0.0)
    Settings(rerank_raw_rank_weight=1.0)
    with pytest.raises(ValidationError):
        Settings(rerank_raw_rank_weight=-0.1)
    with pytest.raises(ValidationError):
        Settings(rerank_raw_rank_weight=1.1)


@pytest.mark.asyncio
async def test_search_batch_runs_queries_concurrently_and_preserves_order() -> None:
    service = object.__new__(RetrievalService)
    started: list[str] = []
    unblock_first = asyncio.Event()
    second_started = asyncio.Event()

    async def fake_search(
        document_id: str, question: str, **_kwargs: object
    ) -> list[NodeWithScore]:
        assert document_id == "doc"
        started.append(question)
        if question == "first":
            await unblock_first.wait()
        else:
            second_started.set()
        return [NodeWithScore(node=TextNode(id_=question, text=question), score=1.0)]

    service.search = fake_search  # type: ignore[method-assign]
    task = asyncio.create_task(
        service.search_batch(
            "doc",
            [
                SearchBatchQuery(query_id="one", question="first", limit=3),
                SearchBatchQuery(query_id="two", question="second", limit=4),
            ],
        )
    )
    await asyncio.wait_for(second_started.wait(), timeout=1)
    assert started == ["first", "second"]
    unblock_first.set()

    results = await task

    assert [[node.node.node_id for node in nodes] for nodes in results] == [
        ["first"],
        ["second"],
    ]


@pytest.mark.asyncio
async def test_search_forwards_rrf_weights_to_retriever(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """RetrievalService must plumb the configured weights into HybridRetriever."""

    import datasheet_agent.retrieval.service as retrieval_service_module

    captured: dict[str, object] = {}

    class FakeRetriever:
        def __init__(self, **kwargs: object) -> None:
            captured.update(kwargs)

        async def aretrieve(self, query: object) -> list[object]:
            return []

    monkeypatch.setattr(retrieval_service_module, "HybridRetriever", FakeRetriever)
    service = RetrievalService(
        store=None,  # type: ignore[arg-type]
        models=None,  # type: ignore[arg-type]
        embedding_model="embedding",
        rerank_model="reranker",
        bm25_top_k=50,
        vector_top_k=50,
        num_candidates=300,
        rrf_window=60,
        rank_constant=60,
        rerank_top_n=50,
        bm25_rrf_weight=7.0,
        vector_rrf_weight=3.0,
    )

    nodes = await service.search("doc-a", "question?", rerank=False)

    assert nodes == []
    assert captured["bm25_rrf_weight"] == 7.0
    assert captured["vector_rrf_weight"] == 3.0
    assert captured["mode"] is not None
