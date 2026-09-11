"""Online golden-set evaluation with an injectable retrieval/QA gateway.

The golden set deliberately stores stable human evidence IDs.  This module reads
the separately versioned evidence-map sidecar and evaluates returned chunk IDs,
which makes score changes attributable to the indexed corpus rather than an
opaque text-matching heuristic.
"""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

import httpx
import yaml
from pydantic import Field

from datasheet_agent.domain import Answer, Evidence
from datasheet_agent.domain.models import StrictModel
from datasheet_agent.evaluation.judge import AnswerJudge, aggregate_judgments
from datasheet_agent.evaluation.models import (
    AnswerPrediction,
    ChunkRetrievalPrediction,
    Difficulty,
    EvaluationSplit,
    EvidenceMap,
    ExpectedResponse,
    GoldenCase,
    GoldenDataset,
    GoldenScalarValue,
    GoldenValueGroup,
    JudgeResult,
    QuestionCategory,
    RetrievalMetrics,
)
from datasheet_agent.retrieval import RetrievalMode


class EvaluationCandidate(StrictModel):
    chunk_id: str = Field(min_length=1)
    document_id: str = Field(min_length=1)
    score: float | None = None
    page: int | None = Field(default=None, ge=1)
    section_title: str | None = None
    text: str = ""

    @classmethod
    def from_evidence(cls, evidence: Evidence) -> EvaluationCandidate:
        return cls(
            chunk_id=evidence.chunk_id,
            document_id=evidence.document_id,
            score=evidence.rerank_score
            if evidence.rerank_score is not None
            else evidence.rrf_score,
            page=evidence.page,
            section_title=evidence.section_title,
            text=evidence.text,
        )


class EvaluationStage(StrictModel):
    stage: str = Field(min_length=1)
    input: dict[str, Any]
    candidates: list[EvaluationCandidate] = Field(default_factory=list)
    latency_ms: float = Field(ge=0)
    error: str | None = None


class CaseFailure(StrictModel):
    stage: str = Field(min_length=1)
    input: dict[str, Any]
    candidates: list[EvaluationCandidate] = Field(default_factory=list)
    error: str = Field(min_length=1)


class OnlineCaseResult(StrictModel):
    id: int = Field(ge=1)
    document_id: str = Field(min_length=1)
    question: str = Field(min_length=1)
    difficulty: Difficulty
    category: QuestionCategory
    stages: list[EvaluationStage] = Field(default_factory=list)
    ranked_chunk_ids: dict[str, list[str]] = Field(default_factory=dict)
    answer: Answer | None = None
    answer_prediction: AnswerPrediction | None = None
    judge_result: JudgeResult | None = None
    failure: CaseFailure | None = None


class OnlineRunConfig(StrictModel):
    modes: list[RetrievalMode] = Field(default_factory=lambda: [RetrievalMode.HYBRID])
    rerank: bool = False
    include_answers: bool = False
    candidate_limit: int = Field(default=50, ge=1, le=200)
    concurrency: int = Field(default=1, ge=1, le=32)


class ModeMetrics(StrictModel):
    mode: str = Field(min_length=1)
    retrieval: RetrievalMetrics


class OnlineEvaluationReport(StrictModel):
    schema_version: str = "1.0"
    generated_at: datetime
    config: OnlineRunConfig
    golden_cases: int = Field(ge=0)
    runnable_cases: int = Field(ge=0)
    mapped_cases: int = Field(ge=0)
    judge: dict[str, str] | None = None
    mode_metrics: list[ModeMetrics] = Field(default_factory=list)
    answers: dict[str, float | int | None] | None = None
    latency_ms: dict[str, dict[str, float | int]] = Field(default_factory=dict)
    cases: list[OnlineCaseResult] = Field(default_factory=list)


class EvaluationGateway(Protocol):
    """Boundary for an online evaluator; test doubles need no model services."""

    async def retrieve(
        self,
        *,
        document_id: str,
        question: str,
        mode: RetrievalMode,
        limit: int,
    ) -> Sequence[EvaluationCandidate]: ...

    async def rerank(
        self,
        *,
        document_id: str,
        question: str,
        mode: RetrievalMode,
        candidates: Sequence[EvaluationCandidate],
        limit: int,
    ) -> Sequence[EvaluationCandidate]: ...

    async def answer(self, *, document_id: str, question: str) -> Answer | AnswerPrediction: ...


def load_evidence_map(path: Path) -> EvidenceMap:
    raw: Any = yaml.safe_load(path.read_text(encoding="utf-8"))
    return EvidenceMap.model_validate(raw)


def relevant_chunk_ids(case: GoldenCase, evidence_map: EvidenceMap) -> set[str]:
    by_evidence = {entry.evidence_id: entry for entry in evidence_map.evidence}
    relevant: set[str] = set()
    for evidence in case.evidence:
        entry = by_evidence.get(evidence.evidence_id)
        if entry is None or entry.document_id != case.document_id:
            continue
        relevant.update(entry.chunk_ids)
    return relevant


def evaluate_chunk_retrieval(
    dataset: GoldenDataset,
    evidence_map: EvidenceMap,
    predictions: list[ChunkRetrievalPrediction],
    split: EvaluationSplit | None = None,
) -> RetrievalMetrics:
    selected = [
        case
        for case in dataset.cases
        if case.runnable
        and (split is None or case.split is split)
        and relevant_chunk_ids(case, evidence_map)
    ]
    prediction_by_id = {prediction.id: prediction for prediction in predictions}
    recalls: dict[int, list[float]] = {5: [], 10: [], 50: []}
    evidence_hits: dict[int, list[float]] = {5: [], 10: [], 50: []}
    reciprocal_ranks: list[float] = []
    ndcgs: list[float] = []
    for case in selected:
        relevant = relevant_chunk_ids(case, evidence_map)
        ranked = list(
            dict.fromkeys(
                prediction_by_id.get(case.id, ChunkRetrievalPrediction(id=case.id)).ranked_chunk_ids
            )
        )
        for cutoff in recalls:
            recalls[cutoff].append(len(relevant.intersection(ranked[:cutoff])) / len(relevant))
            retrieved = set(ranked[:cutoff])
            case_mappings = [
                mapping
                for evidence in case.evidence
                for mapping in evidence_map.evidence
                if mapping.evidence_id == evidence.evidence_id
                and mapping.document_id == case.document_id
            ]
            evidence_hits[cutoff].append(
                sum(bool(retrieved.intersection(mapping.chunk_ids)) for mapping in case_mappings)
                / len(case_mappings)
            )
        first = next((rank for rank, value in enumerate(ranked, 1) if value in relevant), None)
        reciprocal_ranks.append(0.0 if first is None else 1.0 / first)
        dcg = sum(
            1.0 / _log2(rank + 1) for rank, value in enumerate(ranked[:10], 1) if value in relevant
        )
        ideal = sum(1.0 / _log2(rank + 1) for rank in range(1, min(len(relevant), 10) + 1))
        ndcgs.append(dcg / ideal)
    return RetrievalMetrics(
        evaluated_cases=len(selected),
        evidence_hit_at_5=_mean(evidence_hits[5]),
        evidence_hit_at_10=_mean(evidence_hits[10]),
        evidence_hit_at_50=_mean(evidence_hits[50]),
        recall_at_5=_mean(recalls[5]),
        recall_at_10=_mean(recalls[10]),
        recall_at_50=_mean(recalls[50]),
        mrr=_mean(reciprocal_ranks),
        ndcg_at_10=_mean(ndcgs),
    )


async def run_online_evaluation(
    dataset: GoldenDataset,
    evidence_map: EvidenceMap,
    gateway: EvaluationGateway,
    config: OnlineRunConfig | None = None,
    split: EvaluationSplit | None = None,
    judge: AnswerJudge | None = None,
) -> OnlineEvaluationReport:
    settings = config or OnlineRunConfig()
    if settings.include_answers and judge is None:
        raise ValueError("include_answers requires an LLM answer judge")
    cases = [
        case for case in dataset.cases if case.runnable and (split is None or case.split is split)
    ]
    semaphore = asyncio.Semaphore(settings.concurrency)

    async def run_limited(case: GoldenCase) -> OnlineCaseResult:
        async with semaphore:
            return await _run_case(case, gateway, settings, evidence_map, judge)

    results = await asyncio.gather(*(run_limited(case) for case in cases))
    metrics: list[ModeMetrics] = []
    for mode in settings.modes:
        stage_name = _stage_name(mode, settings.rerank)
        predictions = [
            ChunkRetrievalPrediction(
                id=result.id, ranked_chunk_ids=result.ranked_chunk_ids.get(stage_name, [])
            )
            for result in results
        ]
        metrics.append(
            ModeMetrics(
                mode=stage_name,
                retrieval=evaluate_chunk_retrieval(dataset, evidence_map, predictions, split),
            )
        )
    answers = None
    if settings.include_answers:
        judgments = [result.judge_result for result in results if result.judge_result]
        judge_attempts = sum(
            any(stage.stage == "judge" for stage in result.stages) for result in results
        )
        answers = aggregate_judgments(judgments, attempted_cases=judge_attempts).model_dump()
    return OnlineEvaluationReport(
        generated_at=datetime.now(UTC),
        config=settings,
        golden_cases=len(dataset.cases),
        runnable_cases=len(cases),
        mapped_cases=sum(bool(relevant_chunk_ids(case, evidence_map)) for case in cases),
        judge=(
            {"model": judge.model, "rubric_version": judge.rubric_version}
            if settings.include_answers and judge is not None
            else None
        ),
        mode_metrics=metrics,
        answers=answers,
        latency_ms=_latency_summary(results),
        cases=results,
    )


async def _run_case(
    case: GoldenCase,
    gateway: EvaluationGateway,
    config: OnlineRunConfig,
    evidence_map: EvidenceMap,
    judge: AnswerJudge | None,
) -> OnlineCaseResult:
    result = OnlineCaseResult(
        id=case.id,
        document_id=case.document_id,
        question=case.question,
        difficulty=case.difficulty,
        category=case.category,
    )
    for mode in config.modes:
        retrieval_input = _input(case, mode)
        output, stage = await _timed_stage(
            _stage_name(mode, False),
            retrieval_input,
            gateway.retrieve(
                document_id=case.document_id,
                question=case.question,
                mode=mode,
                limit=config.candidate_limit,
            ),
        )
        result.stages.append(stage)
        if stage.error:
            result.failure = CaseFailure(
                stage=stage.stage, input=stage.input, candidates=stage.candidates, error=stage.error
            )
            return result
        candidates = _candidate_list(output)
        final_candidates = candidates
        if config.rerank:
            rerank_output, rerank_stage = await _timed_stage(
                _stage_name(mode, True),
                retrieval_input,
                gateway.rerank(
                    document_id=case.document_id,
                    question=case.question,
                    mode=mode,
                    candidates=candidates,
                    limit=config.candidate_limit,
                ),
            )
            result.stages.append(rerank_stage)
            if rerank_stage.error:
                result.failure = CaseFailure(
                    stage=rerank_stage.stage,
                    input=rerank_stage.input,
                    candidates=rerank_stage.candidates or candidates,
                    error=rerank_stage.error,
                )
                return result
            final_candidates = _candidate_list(rerank_output)
        result.ranked_chunk_ids[_stage_name(mode, config.rerank)] = [
            item.chunk_id for item in final_candidates if item.document_id == case.document_id
        ]
    if config.include_answers:
        answer, answer_stage = await _timed_stage(
            "answer",
            _input(case),
            gateway.answer(document_id=case.document_id, question=case.question),
        )
        result.stages.append(answer_stage)
        if answer_stage.error:
            result.failure = CaseFailure(
                stage=answer_stage.stage,
                input=answer_stage.input,
                candidates=answer_stage.candidates,
                error=answer_stage.error,
            )
            return result
        if isinstance(answer, Answer):
            result.answer = answer
        result.answer_prediction = _as_prediction(case, answer, evidence_map)
        assert judge is not None
        judgment, judge_stage = await _timed_stage(
            "judge", _input(case), judge.evaluate(case, answer)
        )
        result.stages.append(judge_stage)
        if judge_stage.error:
            result.failure = CaseFailure(
                stage=judge_stage.stage,
                input=judge_stage.input,
                candidates=judge_stage.candidates,
                error=judge_stage.error,
            )
            return result
        if not isinstance(judgment, JudgeResult):
            result.failure = CaseFailure(
                stage="judge",
                input=_input(case),
                error="judge returned an invalid result",
            )
            return result
        result.judge_result = judgment
    return result


async def _timed_stage(
    name: str, input_data: dict[str, Any], operation: Any
) -> tuple[Any, EvaluationStage]:
    started = time.perf_counter()
    try:
        output = await operation
        candidates = _candidate_list(output)
        return output, EvaluationStage(
            stage=name,
            input=input_data,
            candidates=candidates,
            latency_ms=(time.perf_counter() - started) * 1000,
        )
    except Exception as exc:
        return None, EvaluationStage(
            stage=name,
            input=input_data,
            latency_ms=(time.perf_counter() - started) * 1000,
            error=f"{type(exc).__name__}: {exc}",
        )


def _as_prediction(
    case: GoldenCase, answer: Answer | AnswerPrediction, evidence_map: EvidenceMap
) -> AnswerPrediction:
    if isinstance(answer, AnswerPrediction):
        return answer
    reverse_mapping: dict[str, list[str]] = {}
    for mapping in evidence_map.evidence:
        if mapping.document_id == case.document_id:
            for chunk_id in mapping.chunk_ids:
                reverse_mapping.setdefault(chunk_id, []).append(mapping.evidence_id)
    cited = [
        evidence_id
        for evidence in answer.evidence
        for evidence_id in reverse_mapping.get(evidence.chunk_id, [])
    ]
    return AnswerPrediction(
        id=case.id,
        response=ExpectedResponse.ANSWER if answer.evidence else ExpectedResponse.REFUSE,
        answer_values=[
            GoldenValueGroup(
                name=value.name,
                values=[
                    GoldenScalarValue(
                        qualifier=value.qualifier.value,
                        value=value.value,
                        unit=value.unit or "",
                    )
                ],
            )
            for value in answer.parameter_values
        ],
        cited_evidence_ids=list(dict.fromkeys(cited)),
    )


def write_online_report(
    report: OnlineEvaluationReport, json_path: Path, markdown_path: Path
) -> None:
    json_path.parent.mkdir(parents=True, exist_ok=True)
    markdown_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(
        json.dumps(report.model_dump(mode="json"), ensure_ascii=False, indent=2), encoding="utf-8"
    )
    rows = [
        "# Datasheet Agent Online Evaluation",
        "",
        f"Generated: {report.generated_at.isoformat()}",
        "",
        "| Mode | Cases | Evidence hit@5 | Evidence hit@10 | Evidence hit@50 | "
        "Chunk coverage@5 | Chunk coverage@10 | Chunk coverage@50 | MRR | nDCG@10 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for metric_item in report.mode_metrics:
        metric = metric_item.retrieval
        rows.append(
            f"| {metric_item.mode} | {metric.evaluated_cases} | "
            f"{metric.evidence_hit_at_5:.3f} | {metric.evidence_hit_at_10:.3f} | "
            f"{metric.evidence_hit_at_50:.3f} | {metric.recall_at_5:.3f} | "
            f"{metric.recall_at_10:.3f} | {metric.recall_at_50:.3f} | {metric.mrr:.3f} | "
            f"{metric.ndcg_at_10:.3f} |"
        )
    if report.answers is not None:
        rows.extend(
            [
                "",
                "## Answer Metrics",
                "",
                f"Judge: `{report.judge['model']}`; rubric: `{report.judge['rubric_version']}`"
                if report.judge
                else "Judge metadata unavailable",
                "",
                "| Metric | Value |",
                "| --- | ---: |",
            ]
        )
        for name, value in report.answers.items():
            formatted = f"{value:.3f}" if isinstance(value, float) else str(value)
            rows.append(f"| {name} | {formatted} |")
    rows.extend(
        [
            "",
            "## Latency",
            "",
            "| Stage | Count | P50 ms | P95 ms |",
            "| --- | ---: | ---: | ---: |",
        ]
    )
    for stage, values in report.latency_ms.items():
        rows.append(f"| {stage} | {values['count']} | {values['p50']:.2f} | {values['p95']:.2f} |")
    failures = [item for item in report.cases if item.failure]
    rows.extend(["", "## Failures", ""])
    if not failures:
        rows.append("None")
    for failed_case in failures:
        assert failed_case.failure is not None
        failure = failed_case.failure
        rows.append(
            f"- case `{failed_case.id}` `{failure.stage}`: {failure.error}; "
            f"candidates={[candidate.chunk_id for candidate in failure.candidates]}"
        )
    markdown_path.write_text("\n".join(rows) + "\n", encoding="utf-8")


class HttpEvaluationGateway:
    """Gateway for the service's public API; no application internals are required."""

    def __init__(self, base_url: str, *, timeout_seconds: float = 180.0) -> None:
        self._client = httpx.AsyncClient(base_url=base_url.rstrip("/"), timeout=timeout_seconds)

    async def aclose(self) -> None:
        await self._client.aclose()

    async def retrieve(
        self, *, document_id: str, question: str, mode: RetrievalMode, limit: int
    ) -> Sequence[EvaluationCandidate]:
        return await self._search(document_id, question, mode, False, limit)

    async def rerank(
        self,
        *,
        document_id: str,
        question: str,
        mode: RetrievalMode,
        candidates: Sequence[EvaluationCandidate],
        limit: int,
    ) -> Sequence[EvaluationCandidate]:
        del candidates
        return await self._search(document_id, question, mode, True, limit)

    async def answer(self, *, document_id: str, question: str) -> Answer:
        response = await self._client.post(
            "/v1/ask", json={"document_id": document_id, "question": question}
        )
        response.raise_for_status()
        return Answer.model_validate(response.json())

    async def _search(
        self, document_id: str, question: str, mode: RetrievalMode, rerank: bool, limit: int
    ) -> list[EvaluationCandidate]:
        response = await self._client.post(
            "/v1/search",
            json={
                "document_id": document_id,
                "question": question,
                "mode": mode.value,
                "rerank": rerank,
                "limit": limit,
            },
        )
        response.raise_for_status()
        payload = response.json()
        results = payload.get("results", []) if isinstance(payload, dict) else []
        return [
            EvaluationCandidate.from_evidence(Evidence.model_validate(item)) for item in results
        ]


def _stage_name(mode: RetrievalMode, rerank: bool) -> str:
    return f"{mode.value}{'+rerank' if rerank else ''}"


def _candidate_list(value: Any) -> list[EvaluationCandidate]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        return []
    return [item for item in value if isinstance(item, EvaluationCandidate)]


def _input(case: GoldenCase, mode: RetrievalMode | None = None) -> dict[str, Any]:
    value: dict[str, Any] = {"document_id": case.document_id, "question": case.question}
    if mode is not None:
        value["mode"] = mode.value
    return value


def _latency_summary(results: Sequence[OnlineCaseResult]) -> dict[str, dict[str, float | int]]:
    stages: dict[str, list[float]] = {}
    for result in results:
        for stage in result.stages:
            stages.setdefault(stage.stage, []).append(stage.latency_ms)
    return {
        name: {
            "count": len(values),
            "p50": _percentile(values, 0.50),
            "p95": _percentile(values, 0.95),
        }
        for name, values in stages.items()
    }


def _percentile(values: Sequence[float], percentile: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, int((len(ordered) - 1) * percentile)))
    return ordered[index]


def _mean(values: Sequence[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def _log2(value: int) -> float:
    # Local import avoids keeping math in the public module surface.
    from math import log2

    return log2(value)
