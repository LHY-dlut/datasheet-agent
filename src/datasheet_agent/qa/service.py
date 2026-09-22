from __future__ import annotations

import asyncio
import json
import logging
import re
from dataclasses import dataclass
from typing import Any, cast

from llama_index.core import PromptTemplate
from llama_index.core.postprocessor.types import BaseNodePostprocessor
from llama_index.core.schema import NodeWithScore, QueryBundle
from llama_index.llms.openai_like import OpenAILike
from pydantic import ValidationError

from datasheet_agent.adapters.elasticsearch import ElasticsearchChunkStore
from datasheet_agent.adapters.xinference import XinferenceClient
from datasheet_agent.domain import (
    Answer,
    AnswerConfidence,
    Chunk,
    Evidence,
    ParameterKind,
    ParameterValue,
)
from datasheet_agent.retrieval import HybridRetriever, RetrievalMode

_VALUE_NUMBER = re.compile(r"[-+]?\d+(?:\.\d+)?")
logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class SearchBatchQuery:
    """One independently executed retrieval query in a batch."""

    query_id: str
    question: str
    limit: int


_QA_PROMPT = PromptTemplate(
    """你是器件手册问答助手。只能依据下方证据回答，不得使用外部知识或猜测。
若证据不足、型号冲突、版本冲突，answerable 必须为 false。
计算题必须给出 formula 和 operands；源数值 kind=source，计算结果 kind=derived。
citations 只能填写证据中给出的 chunk_id。输出纯 JSON，不要 Markdown。
只要证据足以支持问题要求的结论，answerable 应为 true。citations 应覆盖答案中的关键数值、
工作条件和分类依据，不要因为不同证据分块分别提供条件和值而拒答。
读取表格时只组合属于同一参数行或明确共享表头的条件和值，不得混入相邻参数行。

JSON 格式：
{{
  "answerable": true,
  "reason": "",
  "conclusion": "简洁结论",
  "parameter_values": [{{
    "name": "参数名", "value": "数值", "unit": "单位或null",
    "qualifier": "min|typ|max|nominal|range|unspecified",
    "kind": "source|derived", "formula": "派生公式或null", "operands": {{}}
  }}],
  "conditions": {{}},
  "applicable_mpn": [],
  "citations": ["chunk-id"]
}}

问题：{question}

证据：
{context}
"""
)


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


class DatasheetQAService:
    def __init__(
        self,
        *,
        store: ElasticsearchChunkStore,
        models: XinferenceClient,
        llm: OpenAILike,
        embedding_model: str,
        rerank_model: str,
        bm25_top_k: int,
        vector_top_k: int,
        num_candidates: int,
        rrf_window: int,
        rank_constant: int,
        rerank_top_n: int,
        answer_context_top_n: int = 10,
        rerank_raw_rank_weight: float = 0,
        bm25_rrf_weight: float = 1.0,
        vector_rrf_weight: float = 1.0,
    ) -> None:
        self.store = store
        self.models = models
        self.llm = llm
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
        self.answer_context_top_n = answer_context_top_n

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
        nodes = cast(list[NodeWithScore], await retriever.aretrieve(query))
        if rerank and nodes:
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

    async def answer(self, document_id: str, question: str) -> Answer:
        ranked = await self.search(
            document_id,
            question,
            rerank=True,
            limit=min(self.answer_context_top_n, self.reranker.top_n),
        )
        if not ranked:
            return self._refusal("手册中未检索到足够证据。")
        expanded = await self._expand(document_id, question, ranked)
        evidence_by_id = {node.node.node_id: self._evidence(node, document_id) for node in expanded}
        context = "\n\n".join(
            f"[chunk_id={chunk_id}]\n{evidence.text}"
            for chunk_id, evidence in evidence_by_id.items()
        )
        prompt = _QA_PROMPT.format(question=question, context=context)
        completion = await self.llm.acomplete(prompt)
        try:
            payload = self._parse_json(completion.text)
        except (ValueError, json.JSONDecodeError):
            logger.warning("LLM returned invalid JSON: %s", completion.text[:2000])
            return self._refusal("模型未返回可校验的结构化答案。")
        if not payload.get("answerable"):
            return self._refusal(str(payload.get("reason") or "证据不足，无法回答。"))

        raw_citations = payload.get("citations")
        citation_ids = (
            [item for item in raw_citations if isinstance(item, str)]
            if isinstance(raw_citations, list)
            else []
        )
        cited = [evidence_by_id[item] for item in citation_ids if item in evidence_by_id]
        if not cited:
            return self._refusal("答案没有引用本次提供的有效证据。")
        parameters, parameter_warnings = self._validated_parameters(
            payload.get("parameter_values", [])
        )
        context_evidence = list(evidence_by_id.values())
        unsupported = self._unsupported_source_values(parameters, context_evidence)
        validation_warnings = list(parameter_warnings)
        if unsupported:
            validation_warnings.append("以下参数未通过机械证据校验：" + "、".join(unsupported))
        conclusion = str(payload.get("conclusion") or "").strip()
        if not conclusion:
            return self._refusal("模型没有给出可验证结论。")
        unsupported_conclusion = self._unsupported_conclusion_numbers(
            conclusion, parameters, context_evidence
        )
        if unsupported_conclusion:
            validation_warnings.append(
                "结论中以下数值未通过机械证据校验：" + "、".join(unsupported_conclusion)
            )
        raw_conditions = payload.get("conditions")
        conditions = raw_conditions if isinstance(raw_conditions, dict) else {}
        raw_mpn = payload.get("applicable_mpn")
        applicable_mpn = raw_mpn if isinstance(raw_mpn, list) else []
        return Answer(
            conclusion=conclusion,
            parameter_values=parameters,
            conditions={str(key): str(value) for key, value in conditions.items()},
            applicable_mpn=[str(item) for item in applicable_mpn if str(item).strip()],
            evidence=cited,
            warnings=validation_warnings,
            confidence=(
                AnswerConfidence.LOW
                if unsupported or unsupported_conclusion
                else AnswerConfidence.HIGH
                if len(cited) >= 2 and not parameter_warnings
                else AnswerConfidence.MEDIUM
            ),
        )

    async def _expand(
        self, document_id: str, question: str, ranked: list[NodeWithScore]
    ) -> list[NodeWithScore]:
        related_ids: list[str] = []
        register_parent_ids: list[str] = []
        seen = {item.node.node_id for item in ranked}
        for item in ranked[:3]:
            metadata = item.node.metadata
            content = item.node.get_content().casefold()
            parent_id = metadata.get("parent_id")
            if (
                isinstance(parent_id, str)
                and ("configuration register" in content or "power-on reset" in content)
                and parent_id not in register_parent_ids
            ):
                register_parent_ids.append(parent_id)
            for related in metadata.get("neighbor_ids") or []:
                if isinstance(related, str) and related not in seen:
                    related_ids.append(related)
                    seen.add(related)
        related = await self.store.get_chunks(related_ids)
        siblings = self._select_register_siblings(
            question,
            await self.store.get_sibling_chunks(document_id, register_parent_ids, size=100),
        )
        expanded = list(ranked)
        for chunk_id in related_ids:
            chunk = related.get(chunk_id)
            if chunk and chunk.document_id == document_id:
                expanded.append(self._chunk_node(chunk))
        for chunk in siblings:
            if chunk.chunk_id not in seen:
                expanded.append(self._chunk_node(chunk))
                seen.add(chunk.chunk_id)
        return expanded

    @staticmethod
    def _select_register_siblings(question: str, chunks: list[Chunk]) -> list[Chunk]:
        if not chunks:
            return []
        query = question.casefold()
        marker_groups = [
            (("总线", "bus voltage"), "vbusct"),
            (("分流", "shunt voltage"), "vshct"),
            (("连续", "模式", "continuous", "mode"), "mode"),
            (("平均", "average", "averaging"), "avg"),
        ]
        selected_markers = {
            marker
            for query_terms, marker in marker_groups
            if any(term in query for term in query_terms)
        }
        structural = ("configuration register", "bit name", "por value")
        selected = [
            chunk
            for chunk in chunks
            if any(term in chunk.retrieval_text.casefold() for term in structural)
            or any(marker in chunk.retrieval_text.casefold() for marker in selected_markers)
        ]
        return selected[:40]

    @staticmethod
    def _chunk_node(chunk: Chunk) -> NodeWithScore:
        from llama_index.core.schema import TextNode

        return NodeWithScore(
            node=TextNode(
                id_=chunk.chunk_id,
                text=chunk.retrieval_text,
                metadata=chunk.model_dump(mode="json", exclude={"text_vector"}),
            ),
            score=0.0,
        )

    @staticmethod
    def _evidence(node: NodeWithScore, document_id: str) -> Evidence:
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

    @staticmethod
    def _parse_json(text: str) -> dict[str, Any]:
        decoder = json.JSONDecoder()
        objects: list[tuple[int, dict[str, Any]]] = []
        for index, character in enumerate(text):
            if character != "{":
                continue
            try:
                payload, end = decoder.raw_decode(text[index:])
            except json.JSONDecodeError:
                continue
            if isinstance(payload, dict):
                objects.append((index + end, payload))
        if not objects:
            raise ValueError("no complete JSON object")
        return max(objects, key=lambda item: item[0])[1]

    @staticmethod
    def _validated_parameters(raw: Any) -> tuple[list[ParameterValue], list[str]]:
        if not isinstance(raw, list):
            return [], ["模型返回的 parameter_values 不是数组，已忽略。"]
        qualifier_aliases = {
            "minimum": "min",
            "typical": "typ",
            "maximum": "max",
            "nom": "nominal",
        }
        parameters: list[ParameterValue] = []
        warnings: list[str] = []
        for index, item in enumerate(raw):
            if not isinstance(item, dict):
                warnings.append(f"parameter_values[{index}] 不是对象，已忽略。")
                continue
            candidate = dict(item)
            qualifier = candidate.get("qualifier")
            if isinstance(qualifier, str):
                candidate["qualifier"] = qualifier_aliases.get(qualifier.casefold(), qualifier)
            try:
                parameters.append(ParameterValue.model_validate(candidate))
            except ValidationError:
                warnings.append(f"parameter_values[{index}] 结构无效，已忽略。")
        return parameters, warnings

    @staticmethod
    def _unsupported_source_values(
        parameters: list[ParameterValue], evidence: list[Evidence]
    ) -> list[str]:
        corpus = _normalize_units(" ".join(item.text for item in evidence)).lower()
        unsupported: list[str] = []
        for parameter in parameters:
            if parameter.kind is ParameterKind.DERIVED:
                continue
            numbers = _VALUE_NUMBER.findall(parameter.value)
            if not numbers:
                continue
            compact_corpus = re.sub(r"\s+", "", corpus)
            raw_value = re.sub(r"\s+", "", _normalize_units(parameter.value).lower())
            if raw_value in compact_corpus:
                continue
            # Models sometimes separate a shared unit from a range value. Every
            # numeric operand must still occur in evidence; the unit must occur
            # when it was not already embedded in the value string.
            has_unit_in_value = bool(re.search(r"[a-zA-Z%]", raw_value))
            unit = re.sub(r"\s+", "", _normalize_units(parameter.unit or "").lower())
            supported = all(number in compact_corpus for number in numbers)
            supported = supported and (not unit or has_unit_in_value or unit in compact_corpus)
            if not supported:
                unsupported.append(f"{parameter.name}={parameter.value}{parameter.unit or ''}")
        return unsupported

    @staticmethod
    def _unsupported_conclusion_numbers(
        conclusion: str,
        parameters: list[ParameterValue],
        evidence: list[Evidence],
    ) -> list[str]:
        evidence_numbers = set(
            _VALUE_NUMBER.findall(_normalize_units(" ".join(item.text for item in evidence)))
        )
        derived_numbers = {
            number
            for parameter in parameters
            if parameter.kind is ParameterKind.DERIVED
            for number in _VALUE_NUMBER.findall(parameter.value)
        }
        return [
            number
            for number in _VALUE_NUMBER.findall(_normalize_units(conclusion))
            if number not in evidence_numbers and number not in derived_numbers
        ]

    @staticmethod
    def _refusal(reason: str) -> Answer:
        return Answer(
            conclusion=reason,
            warnings=[reason],
            confidence=AnswerConfidence.LOW,
        )


def _normalize_units(text: str) -> str:
    return text.replace("μ", "u").replace("µ", "u").replace("°", "")
