"""Online golden-set evaluation with an injectable retrieval/QA gateway.

The golden set deliberately stores stable human evidence IDs.  This module reads
the separately versioned evidence-map sidecar and evaluates returned chunk IDs,
which makes score changes attributable to the indexed corpus rather than an
opaque text-matching heuristic.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, Protocol

import httpx
import yaml
from pydantic import Field

from datasheet_agent.domain import Answer, AnswerConfidence, Evidence
from datasheet_agent.domain.models import StrictModel
from datasheet_agent.evaluation.atomic import atomic_groups
from datasheet_agent.evaluation.judge import AnswerJudge, aggregate_judgments
from datasheet_agent.evaluation.models import (
    AnswerPrediction,
    AtomicCaseOutcome,
    AtomicRerankComparison,
    AtomicRetrievalCase,
    AtomicRetrievalDataset,
    AtomicRetrievalMetrics,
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
    RetrievalExperimentConfig,
    RetrievalMetrics,
)
from datasheet_agent.retrieval import RetrievalMode


class EvaluationCandidate(StrictModel):
    chunk_id: str = Field(min_length=1)
    document_id: str = Field(min_length=1)
    score: float | None = None
    bm25_rank: int | None = Field(default=None, ge=1)
    vector_rank: int | None = Field(default=None, ge=1)
    rrf_score: float | None = Field(default=None, ge=0)
    rerank_score: float | None = None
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
            bm25_rank=evidence.bm25_rank,
            vector_rank=evidence.vector_rank,
            rrf_score=evidence.rrf_score,
            rerank_score=evidence.rerank_score,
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
    # Explicit physical index/build identifier for remote runs.  It is recorded
    # verbatim, never pretended to be a content hash.
    index_version: str | None = None
    # Auditable retrieval configuration for ablation runs.  Values must come
    # from the evaluated service's resolved settings, not the label.
    experiment: RetrievalExperimentConfig | None = None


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


class AtomicOnlineCaseResult(StrictModel):
    id: str = Field(min_length=3)
    document_id: str = Field(min_length=1)
    query: str = Field(min_length=1)
    ranked_candidates: dict[str, list[EvaluationCandidate]] = Field(default_factory=dict)
    failure: CaseFailure | None = None


class AtomicStageMetrics(StrictModel):
    """Per-stage atomic metrics; a run with rerank keeps raw and rerank rows."""

    stage: str = Field(min_length=1)
    overall: AtomicRetrievalMetrics
    groups: dict[str, AtomicRetrievalMetrics] = Field(default_factory=dict)


class AtomicOnlineEvaluationReport(StrictModel):
    schema_version: str = "1.2"
    generated_at: datetime
    config: OnlineRunConfig
    source_versions: dict[str, str] = Field(default_factory=dict)
    mode_metrics: list[AtomicStageMetrics] = Field(default_factory=list)
    cases: list[AtomicOnlineCaseResult] = Field(default_factory=list)
    outcomes: list[AtomicCaseOutcome] = Field(default_factory=list)
    comparisons: list[AtomicRerankComparison] = Field(default_factory=list)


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
    # The service returns at most the requested candidate_limit. @20 is the
    # largest stable comparison cutoff in the frozen benchmark.
    recalls: dict[int, list[float]] = {5: [], 10: [], 20: []}
    evidence_hits: dict[int, list[float]] = {5: [], 10: [], 20: []}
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
        evidence_hit_at_20=_mean(evidence_hits[20]),
        recall_at_5=_mean(recalls[5]),
        recall_at_10=_mean(recalls[10]),
        recall_at_20=_mean(recalls[20]),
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


async def run_atomic_online_evaluation(
    atomic: AtomicRetrievalDataset,
    evidence_map: EvidenceMap,
    gateway: EvaluationGateway,
    config: OnlineRunConfig | None = None,
    split: EvaluationSplit | None = None,
) -> AtomicOnlineEvaluationReport:
    """Run only atomic queries through /v1/search; no answer generation is involved."""
    settings = config or OnlineRunConfig()
    samples = [item for item in atomic.cases if split is None or item.split is split]
    semaphore = asyncio.Semaphore(settings.concurrency)

    async def run_one(sample: Any) -> AtomicOnlineCaseResult:
        async with semaphore:
            result = AtomicOnlineCaseResult(
                id=sample.id, document_id=sample.document_id, query=sample.query
            )
            for mode in settings.modes:
                raw_stage = _stage_name(mode, False)
                rerank_stage = _stage_name(mode, True)
                try:
                    candidates = await gateway.retrieve(
                        document_id=sample.document_id,
                        question=sample.query,
                        mode=mode,
                        limit=settings.candidate_limit,
                    )
                except Exception as exc:
                    # Raw retrieval failed before rerank was attempted.  The
                    # failure must point at the raw stage so downstream reports
                    # don't mis-attribute it to a rerank that never ran.
                    result.failure = CaseFailure(
                        stage=raw_stage,
                        input={"document_id": sample.document_id, "query": sample.query},
                        error=f"{type(exc).__name__}: {exc}",
                    )
                    break
                result.ranked_candidates[raw_stage] = [
                    item for item in candidates if item.document_id == sample.document_id
                ]
                if not settings.rerank:
                    continue
                try:
                    reranked = await gateway.rerank(
                        document_id=sample.document_id,
                        question=sample.query,
                        mode=mode,
                        candidates=candidates,
                        limit=settings.candidate_limit,
                    )
                except Exception as exc:
                    # Rerank failed but raw candidates are kept so the raw
                    # stage is still scored against the actual retrieval output.
                    result.failure = CaseFailure(
                        stage=rerank_stage,
                        input={"document_id": sample.document_id, "query": sample.query},
                        error=f"{type(exc).__name__}: {exc}",
                    )
                    break
                result.ranked_candidates[rerank_stage] = [
                    item for item in reranked if item.document_id == sample.document_id
                ]
            return result

    results = await asyncio.gather(*(run_one(sample) for sample in samples))
    # One row per (mode, stage); rerank runs additionally keep the raw stage so
    # rerank deltas stay attributable within a single run.
    stage_names = [
        _stage_name(mode, rerank)
        for mode in settings.modes
        for rerank in ((False, True) if settings.rerank else (False,))
    ]
    mode_metrics: list[AtomicStageMetrics] = []
    for name in dict.fromkeys(stage_names):
        predictions = [
            ChunkRetrievalPrediction(
                id=item.id,
                ranked_chunk_ids=[
                    candidate.chunk_id for candidate in item.ranked_candidates.get(name, [])
                ],
            )
            for item in results
        ]
        groups = atomic_groups(atomic, evidence_map, predictions, split)
        overall = groups.pop("all")
        mode_metrics.append(AtomicStageMetrics(stage=name, overall=overall, groups=groups))
    outcomes, comparisons = _atomic_outcomes_and_comparisons(
        atomic, evidence_map, results, settings
    )
    atomic_json = json.dumps(atomic.model_dump(mode="json"), ensure_ascii=False, sort_keys=True)
    evidence_map_json = json.dumps(
        evidence_map.model_dump(mode="json"), ensure_ascii=False, sort_keys=True
    )
    # index_version is always present; the literal "unspecified" means the
    # operator didn't pass --index-version and the report must NOT claim the
    # value was a content hash or auto-detected build identifier.
    source_versions = {
        "golden_sha256": atomic.source_golden_sha256,
        "atomic_sha256": hashlib.sha256(atomic_json.encode()).hexdigest(),
        "evidence_map_sha256": hashlib.sha256(evidence_map_json.encode()).hexdigest(),
        "index_version": settings.index_version or "unspecified",
    }
    for document_id, details in evidence_map.documents.items():
        if document_id in {sample.document_id for sample in samples} and isinstance(
            details.get("chunks_sha256"), str
        ):
            source_versions[f"chunks:{document_id}"] = details["chunks_sha256"]
    return AtomicOnlineEvaluationReport(
        generated_at=datetime.now(UTC),
        config=settings,
        source_versions=source_versions,
        mode_metrics=mode_metrics,
        cases=results,
        outcomes=outcomes,
        comparisons=comparisons,
    )


def _atomic_outcomes_and_comparisons(
    atomic: AtomicRetrievalDataset,
    evidence_map: EvidenceMap,
    results: Sequence[AtomicOnlineCaseResult],
    settings: OnlineRunConfig,
) -> tuple[list[AtomicCaseOutcome], list[AtomicRerankComparison]]:
    """Compute per-case outcomes and, when rerank ran, per-mode comparisons.

    Outcomes are emitted for every stage the runner *intended* to run so a
    failed raw stage still surfaces an empty row (failure is kept on the
    case itself, never silently dropped). Comparisons only exist when a run
    asked for rerank; classification rules are documented on
    :class:`AtomicRerankComparison`.
    """
    by_sample = {item.id: item for item in atomic.cases}
    outcomes: list[AtomicCaseOutcome] = []
    for case_result in results:
        sample = by_sample.get(case_result.id)
        if sample is None:
            continue
        for stage in _expected_stages(case_result, settings):
            outcomes.append(_compute_atomic_case_outcome(sample, evidence_map, case_result, stage))
    comparisons: list[AtomicRerankComparison] = []
    if settings.rerank:
        by_case = {item.id: item for item in results}
        for mode in settings.modes:
            for sample in atomic.cases:
                rerank_case = by_case.get(sample.id)
                if rerank_case is None:
                    continue
                comparisons.append(
                    _compare_atomic_rerank(sample, evidence_map, rerank_case, mode.value)
                )
    return outcomes, comparisons


def _expected_stages(case_result: AtomicOnlineCaseResult, settings: OnlineRunConfig) -> list[str]:
    """Return every stage the runner *intended* to run, in stable order.

    ``ranked_candidates`` only records stages that produced candidates, so a
    failed raw stage leaves no trace; reconstructing the intended list from
    the configured modes guarantees the failed stage still gets an empty
    outcome and (when rerank was requested) the comparison stays valid.
    """
    rerank = settings.rerank
    intended = [
        stage_name
        for mode in settings.modes
        for stage_name in (
            _stage_name(mode, False),
            _stage_name(mode, True) if rerank else None,
        )
        if stage_name is not None
    ]
    # Failures mark the stage at which the loop broke, so anything *after*
    # that stage was never attempted and must not appear in the output.
    failure_stage = case_result.failure.stage if case_result.failure else None
    return [stage for stage in intended if failure_stage is None or stage <= failure_stage]


def _compute_atomic_case_outcome(
    sample: AtomicRetrievalCase,
    evidence_map: EvidenceMap,
    case_result: AtomicOnlineCaseResult,
    stage: str,
) -> AtomicCaseOutcome:
    """Derive the three-signal outcome for one (case, stage) cell.

    The candidate list is deduplicated by ``chunk_id`` so a reranked order
    that re-inserts a chunk cannot inflate its rank, and empty stages stay
    empty (the boolean + null rank travel together).
    """
    candidates = case_result.ranked_candidates.get(stage, [])
    ranked_chunk_ids = list(dict.fromkeys(candidate.chunk_id for candidate in candidates))
    relevant_by_evidence = _relevant_chunks_by_evidence(sample, evidence_map)
    top_ten = set(ranked_chunk_ids[:10])
    if not ranked_chunk_ids:
        return AtomicCaseOutcome(
            case_id=sample.id,
            stage=stage,
            evidence_hit_at_10=0.0,
            requirement_success_at_10=0.0,
            first_relevant_rank=None,
            empty=True,
        )
    coverage = [
        bool(top_ten.intersection(chunk_ids)) for chunk_ids in relevant_by_evidence.values()
    ]
    evidence_hit = sum(coverage) / len(coverage) if coverage else 0.0
    success = 1.0 if coverage and all(coverage) else 0.0
    relevant_union = set().union(*relevant_by_evidence.values()) if relevant_by_evidence else set()
    first_rank = next(
        (rank for rank, chunk_id in enumerate(ranked_chunk_ids, 1) if chunk_id in relevant_union),
        None,
    )
    return AtomicCaseOutcome(
        case_id=sample.id,
        stage=stage,
        evidence_hit_at_10=evidence_hit,
        requirement_success_at_10=success,
        first_relevant_rank=first_rank,
    )


def _compare_atomic_rerank(
    sample: AtomicRetrievalCase,
    evidence_map: EvidenceMap,
    case_result: AtomicOnlineCaseResult,
    mode: str,
) -> AtomicRerankComparison:
    raw = _compute_atomic_case_outcome(
        sample, evidence_map, case_result, _stage_name_value(mode, False)
    )
    rerank = _compute_atomic_case_outcome(
        sample, evidence_map, case_result, _stage_name_value(mode, True)
    )
    return AtomicRerankComparison(
        case_id=sample.id,
        mode=mode,
        classification=_classify_rerank_change(raw, rerank),
        raw=raw,
        rerank=rerank,
    )


def _classify_rerank_change(
    raw: AtomicCaseOutcome, rerank: AtomicCaseOutcome
) -> Literal["improved", "regressed", "unchanged"]:
    """Apply the documented priority list to a (raw, rerank) outcome pair."""
    if rerank.requirement_success_at_10 > raw.requirement_success_at_10:
        return "improved"
    if rerank.requirement_success_at_10 < raw.requirement_success_at_10:
        return "regressed"
    if rerank.evidence_hit_at_10 > raw.evidence_hit_at_10:
        return "improved"
    if rerank.evidence_hit_at_10 < raw.evidence_hit_at_10:
        return "regressed"
    raw_rank = raw.first_relevant_rank
    rerank_rank = rerank.first_relevant_rank
    if rerank_rank is not None and (raw_rank is None or rerank_rank < raw_rank):
        return "improved"
    if raw_rank is not None and (rerank_rank is None or rerank_rank > raw_rank):
        return "regressed"
    return "unchanged"


def _relevant_chunks_by_evidence(
    sample: AtomicRetrievalCase, evidence_map: EvidenceMap
) -> dict[str, set[str]]:
    """Resolve the sample's required evidence IDs into their chunk sets.

    Cross-document or unmapped evidence is dropped here too, mirroring the
    evidence map's invariant that mappings only exist for matching documents.
    """
    by_evidence = {entry.evidence_id: entry for entry in evidence_map.evidence}
    relevant: dict[str, set[str]] = {}
    for evidence_id in sample.required_evidence_ids:
        entry = by_evidence.get(evidence_id)
        if entry is None or entry.document_id != sample.document_id:
            continue
        relevant[evidence_id] = set(entry.chunk_ids)
    return relevant


def _stage_name_value(mode_value: str, rerank: bool) -> str:
    """Stage-name helper that mirrors ``_stage_name`` without depending on the enum.

    Outcomes and comparisons live outside the gateway loop, where storing the
    :class:`RetrievalMode` enum would force a needless import on the read
    side.  String composition keeps the comparison API identical to the
    stage names emitted by the runner.
    """
    return f"{mode_value}{'+rerank' if rerank else ''}"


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
        f"Candidate limit: {report.config.candidate_limit} (metrics are capped at @20; "
        "candidates above that limit are not retrievable in a single call)",
        "",
        "| Mode | Cases | Evidence hit@5 | Evidence hit@10 | Evidence hit@20 | "
        "Chunk coverage@5 | Chunk coverage@10 | Chunk coverage@20 | MRR | nDCG@10 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for metric_item in report.mode_metrics:
        metric = metric_item.retrieval
        rows.append(
            f"| {metric_item.mode} | {metric.evaluated_cases} | "
            f"{metric.evidence_hit_at_5:.3f} | {metric.evidence_hit_at_10:.3f} | "
            f"{metric.evidence_hit_at_20:.3f} | {metric.recall_at_5:.3f} | "
            f"{metric.recall_at_10:.3f} | {metric.recall_at_20:.3f} | {metric.mrr:.3f} | "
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


def write_atomic_online_report(
    report: AtomicOnlineEvaluationReport, json_path: Path, markdown_path: Path
) -> None:
    """Persist a full atomic online evaluation report.

    The JSON mirrors :meth:`AtomicOnlineEvaluationReport.model_dump` so callers
    can replay the report; the Markdown is a compact, fixed-shape summary that
    makes per-stage overall and group metrics greppable without re-parsing JSON.
    """
    json_path.parent.mkdir(parents=True, exist_ok=True)
    markdown_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(
        json.dumps(report.model_dump(mode="json"), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    index_version = report.source_versions.get("index_version", "unspecified")
    failures = [item for item in report.cases if item.failure is not None]
    rows: list[str] = [
        "# Datasheet Agent Atomic Online Evaluation",
        "",
        f"Generated: {report.generated_at.isoformat()}",
        f"Candidate limit: {report.config.candidate_limit}",
        f"Index version: {index_version}",
        f"Failures: {len(failures)}",
        "",
    ]
    rows.extend(_experiment_rows(report.config.experiment))
    rows.extend(["## Stages", ""])
    for stage in report.mode_metrics:
        rows.append(f"### {stage.stage} — overall ({stage.overall.evaluated_requirements} cases)")
        rows.append("")
        rows.append("| Metric | Value |")
        rows.append("| --- | ---: |")
        rows.append(f"| Evidence hit@5 | {stage.overall.evidence_hit_at_5:.3f} |")
        rows.append(f"| Evidence hit@10 | {stage.overall.evidence_hit_at_10:.3f} |")
        rows.append(f"| Evidence hit@20 | {stage.overall.evidence_hit_at_20:.3f} |")
        rows.append(f"| Requirement success@5 | {stage.overall.requirement_success_at_5:.3f} |")
        rows.append(f"| Requirement success@10 | {stage.overall.requirement_success_at_10:.3f} |")
        rows.append(f"| Requirement success@20 | {stage.overall.requirement_success_at_20:.3f} |")
        rows.append(f"| Chunk recall@5 | {stage.overall.chunk_recall_at_5:.3f} |")
        rows.append(f"| Chunk recall@10 | {stage.overall.chunk_recall_at_10:.3f} |")
        rows.append(f"| Chunk recall@20 | {stage.overall.chunk_recall_at_20:.3f} |")
        rows.append(f"| MRR | {stage.overall.mrr:.3f} |")
        rows.append(f"| nDCG@10 | {stage.overall.ndcg_at_10:.3f} |")
        rows.append("")
        rows.append(
            "| Group | Cases | Evidence hit@5/10/20 | "
            "Requirement success@5/10/20 | Chunk recall@5/10/20 | MRR | nDCG@10 |"
        )
        rows.append("| --- | ---: | ---: | ---: | ---: | ---: | ---: |")
        for group_name, metrics in sorted(stage.groups.items()):
            rows.append(
                f"| {group_name} | {metrics.evaluated_requirements} | "
                f"{metrics.evidence_hit_at_5:.3f}/{metrics.evidence_hit_at_10:.3f}/"
                f"{metrics.evidence_hit_at_20:.3f} | "
                f"{metrics.requirement_success_at_5:.3f}/"
                f"{metrics.requirement_success_at_10:.3f}/"
                f"{metrics.requirement_success_at_20:.3f} | "
                f"{metrics.chunk_recall_at_5:.3f}/"
                f"{metrics.chunk_recall_at_10:.3f}/"
                f"{metrics.chunk_recall_at_20:.3f} | "
                f"{metrics.mrr:.3f} | {metrics.ndcg_at_10:.3f} |"
            )
        rows.append("")
    rows.extend(_per_case_rerank_changes_rows(report))
    if failures:
        rows.append("## Failures")
        rows.append("")
        for failed_case in failures:
            assert failed_case.failure is not None
            rows.append(
                f"- case `{failed_case.id}` stage `{failed_case.failure.stage}`: "
                f"{failed_case.failure.error}"
            )
        rows.append("")
    markdown_path.write_text("\n".join(rows), encoding="utf-8")


def _experiment_rows(experiment: RetrievalExperimentConfig | None) -> list[str]:
    """Render the optional experiment block; absent experiments stay silent."""
    if experiment is None:
        return []
    if experiment.weights_status == "applied":
        weights = (
            f"requested bm25={experiment.requested_bm25_rrf_weight} / "
            f"vector={experiment.requested_vector_rrf_weight}; effective "
            f"bm25={experiment.effective_bm25_rrf_weight} / "
            f"vector={experiment.effective_vector_rrf_weight} (applied to hybrid RRF)"
        )
    else:
        weights = (
            f"requested bm25={experiment.requested_bm25_rrf_weight} / "
            f"vector={experiment.requested_vector_rrf_weight}; "
            "N/A — ignored for a single-channel run"
        )
    return [
        "## Experiment",
        "",
        f"Label: {experiment.label}",
        f"Modes: {', '.join(mode.value for mode in experiment.modes)}",
        f"Weights: {weights}",
        f"BM25 top_k: {experiment.bm25_top_k}",
        f"Vector top_k: {experiment.vector_top_k}",
        f"kNN num_candidates: {experiment.num_candidates}",
        f"RRF window: {experiment.rrf_window}",
        f"RRF rank constant: {experiment.rrf_rank_constant}",
        f"Rerank top_n: {experiment.rerank_top_n}",
        f"Rerank raw-rank weight: {experiment.rerank_raw_rank_weight}",
        f"Elasticsearch index: {experiment.elasticsearch_index_name}",
        f"Elasticsearch index alias: {experiment.elasticsearch_index_alias}",
        "",
    ]


def _per_case_rerank_changes_rows(report: AtomicOnlineEvaluationReport) -> list[str]:
    """Build the Markdown rows for the per-case rerank audit table.

    Even runs without rerank comparisons get a stable "none" footer so the
    report shape stays predictable; ``unchanged`` rows are still listed for
    auditing the delta computation, not only the regressed/improved tails.
    """
    rows: list[str] = ["## Per-case rerank changes", ""]
    if not report.comparisons:
        rows.append("No rerank comparisons (run without --rerank).")
        rows.append("")
        return rows
    counts = {"improved": 0, "regressed": 0, "unchanged": 0}
    rows.append(
        "| Case | Mode | Classification | Raw success@10 | Rerank success@10 | "
        "Raw hit@10 | Rerank hit@10 | Raw first rank | Rerank first rank |"
    )
    rows.append("| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |")
    for comparison in report.comparisons:
        counts[comparison.classification] += 1
        rows.append(
            f"| `{comparison.case_id}` | {comparison.mode} | {comparison.classification} | "
            f"{comparison.raw.requirement_success_at_10:.3f} | "
            f"{comparison.rerank.requirement_success_at_10:.3f} | "
            f"{comparison.raw.evidence_hit_at_10:.3f} | "
            f"{comparison.rerank.evidence_hit_at_10:.3f} | "
            f"{_rank_cell(comparison.raw.first_relevant_rank)} | "
            f"{_rank_cell(comparison.rerank.first_relevant_rank)} |"
        )
    rows.append("")
    rows.append(
        f"Total comparisons: {len(report.comparisons)} "
        f"(improved={counts['improved']}, regressed={counts['regressed']}, "
        f"unchanged={counts['unchanged']})"
    )
    rows.append("")
    return rows


def _rank_cell(rank: int | None) -> str:
    """Render the first-relevant rank as a Markdown cell (``-`` when missing)."""
    return str(rank) if rank is not None else "—"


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
        payload = response.json()
        if payload.get("document_id") != document_id:
            raise ValueError("agent response document_id mismatch")
        # HTTP returns the agent's natural-language answer. It does not expose
        # structured parameters or citations; use evaluate-chat for tool evidence.
        return Answer(conclusion=payload["answer"], confidence=AnswerConfidence.LOW)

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
