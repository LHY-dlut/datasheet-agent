from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any, cast

from llama_index.core.postprocessor.types import BaseNodePostprocessor
from llama_index.core.schema import NodeWithScore, QueryBundle

from datasheet_agent.adapters.elasticsearch import ElasticsearchChunkStore
from datasheet_agent.adapters.xinference import XinferenceClient
from datasheet_agent.domain import Evidence
from datasheet_agent.observability import trace_stage
from datasheet_agent.retrieval.hybrid import HybridRetriever, RetrievalMode


@dataclass(frozen=True)
class SearchBatchQuery:
    """One independently executed retrieval query in a batch."""

    query_id: str
    question: str
    limit: int


class RerankPostprocessor(BaseNodePostprocessor):  # type: ignore[misc]
    """LlamaIndex node postprocessor backed by Xinference rerank."""

    models: Any
    model: str
    top_n: int = 10
    # 0 = 保持 reranker 顺序/score 完全一致；>0 时按 reciprocal-rank 与 raw rank 融合。
    raw_rank_weight: float = 0

    def _postprocess_nodes(
        self,
        nodes: list[NodeWithScore],
        query_bundle: QueryBundle | None = None,
    ) -> list[NodeWithScore]:
        raise RuntimeError("RerankPostprocessor is asynchronous; call apostprocess_nodes()")

    async def apostprocess_nodes(
        self, nodes: list[NodeWithScore], query_bundle: QueryBundle
    ) -> list[NodeWithScore]:
        results = await self.models.rerank(
            query_bundle.query_str,
            [node.node.get_content() for node in nodes],
            self.model,
            top_n=self.top_n,
        )
        if self.raw_rank_weight == 0:
            reranked: list[NodeWithScore] = []
            for result in results:
                if result.index < 0 or result.index >= len(nodes):
                    continue
                original = nodes[result.index]
                original.node.metadata["rerank_score"] = result.score
                reranked.append(NodeWithScore(node=original.node, score=result.score))
            return reranked
        # weight > 0: 只对 reranker 实际返回的候选计算 reciprocal-rank 融合分数。
        # 排序键为 (fusion_score desc, rerank_rank, raw_rank)；metadata 仍保留真实 rerank_score。
        fused: list[tuple[float, int, int, Any]] = []
        for rerank_rank, result in enumerate(results):
            if result.index < 0 or result.index >= len(nodes):
                continue
            raw_rank = result.index + 1
            original = nodes[result.index]
            original.node.metadata["rerank_score"] = result.score
            fusion_score = self.raw_rank_weight / raw_rank + (1 - self.raw_rank_weight) / (
                rerank_rank + 1
            )
            fused.append((fusion_score, rerank_rank, raw_rank, original.node))
        fused.sort(key=lambda item: (-item[0], item[1], item[2]))
        return [
            NodeWithScore(node=node, score=score) for score, _rerank_rank, _raw_rank, node in fused
        ]


class RetrievalService:
    def __init__(
        self,
        *,
        store: ElasticsearchChunkStore,
        models: XinferenceClient,
        embedding_model: str,
        rerank_model: str,
        bm25_top_k: int,
        vector_top_k: int,
        num_candidates: int,
        rrf_window: int,
        rank_constant: int,
        rerank_top_n: int,
        rerank_raw_rank_weight: float = 0,
        bm25_rrf_weight: float = 1.0,
        vector_rrf_weight: float = 1.0,
    ) -> None:
        self.store = store
        self.models = models
        self.embedding_model = embedding_model
        self.reranker = RerankPostprocessor(
            models=models,
            model=rerank_model,
            top_n=rerank_top_n,
            raw_rank_weight=rerank_raw_rank_weight,
        )
        self.bm25_top_k = bm25_top_k
        self.vector_top_k = vector_top_k
        self.num_candidates = num_candidates
        self.rrf_window = rrf_window
        self.rank_constant = rank_constant
        self.bm25_rrf_weight = bm25_rrf_weight
        self.vector_rrf_weight = vector_rrf_weight

    async def search(
        self,
        document_id: str,
        question: str,
        *,
        mode: RetrievalMode = RetrievalMode.HYBRID,
        rerank: bool = True,
        limit: int = 10,
    ) -> list[NodeWithScore]:
        retriever = HybridRetriever(
            store=self.store,
            models=self.models,
            embedding_model=self.embedding_model,
            document_id=document_id,
            mode=mode,
            bm25_top_k=self.bm25_top_k,
            vector_top_k=self.vector_top_k,
            num_candidates=self.num_candidates,
            rrf_window=self.rrf_window,
            rank_constant=self.rank_constant,
            bm25_rrf_weight=self.bm25_rrf_weight,
            vector_rrf_weight=self.vector_rrf_weight,
        )
        query = QueryBundle(question)
        with trace_stage("retrieve", document_id=document_id):
            nodes = cast(list[NodeWithScore], await retriever.aretrieve(query))
        if rerank and nodes:
            with trace_stage("rerank", document_id=document_id):
                nodes = await self.reranker.apostprocess_nodes(nodes, query)
        return nodes[:limit]

    async def search_batch(
        self,
        document_id: str,
        queries: list[SearchBatchQuery],
        *,
        mode: RetrievalMode = RetrievalMode.HYBRID,
        rerank: bool = True,
    ) -> list[list[NodeWithScore]]:
        """Run independent retrievals concurrently, preserving input order."""

        return await asyncio.gather(
            *(
                self.search(
                    document_id,
                    query.question,
                    mode=mode,
                    rerank=rerank,
                    limit=query.limit,
                )
                for query in queries
            )
        )

    @staticmethod
    def evidence(node: NodeWithScore, document_id: str) -> Evidence:
        metadata = node.node.metadata
        if metadata.get("document_id") != document_id:
            raise ValueError("retrieval returned evidence from another document")
        heading = metadata.get("heading_path") or []
        return Evidence(
            chunk_id=node.node.node_id,
            document_id=document_id,
            page=metadata.get("page"),
            bbox=metadata.get("bbox"),
            section_title=" > ".join(heading) if heading else None,
            bm25_rank=metadata.get("bm25_rank"),
            vector_rank=metadata.get("vector_rank"),
            rrf_score=metadata.get("rrf_score"),
            rerank_score=metadata.get("rerank_score"),
            text=node.node.get_content(),
        )
