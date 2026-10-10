import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from datasheet_agent.evaluation.models import (
    AnswerPrediction,
    AtomicCaseOutcome,
    AtomicRetrievalCase,
    AtomicRetrievalDataset,
    DataSource,
    Difficulty,
    EvaluationSplit,
    EvidenceFormat,
    EvidenceMap,
    ExpectedResponse,
    GoldenCase,
    GoldenDataset,
    GoldenEvidence,
    JudgeDimension,
    JudgeResult,
    QuestionCategory,
    RetrievalExperimentConfig,
    RetrievalScope,
    ReviewStatus,
    SourceReview,
)
from datasheet_agent.evaluation.runner import (
    AtomicOnlineCaseResult,
    EvaluationCandidate,
    OnlineRunConfig,
    _classify_rerank_change,
    _compute_atomic_case_outcome,
    _relevant_chunks_by_evidence,
    evaluate_chunk_retrieval,
    run_atomic_online_evaluation,
    run_online_evaluation,
    write_atomic_online_report,
    write_online_report,
)
from datasheet_agent.retrieval import RetrievalMode


def _dataset() -> GoldenDataset:
    return GoldenDataset(
        schema_version="1.3",
        metadata={},
        cases=[
            GoldenCase(
                id=1,
                difficulty=Difficulty.EASY,
                data_source=DataSource.GENERATED,
                datasheet_name="manual-a",
                document_page_count=1,
                document_id="legacy:manual-a",
                split=EvaluationSplit.TEST,
                category=QuestionCategory.PARAMETER_LOOKUP,
                runnable=True,
                question="first?",
                gold_answer="yes",
                expected_response=ExpectedResponse.ANSWER,
                evidence=[
                    GoldenEvidence(evidence_id="ev-a", type="paragraph", section="A", quote="yes")
                ],
                source_review=SourceReview(status=ReviewStatus.HUMAN_VERIFIED, notes="checked"),
            ),
            GoldenCase(
                id=2,
                difficulty=Difficulty.EASY,
                data_source=DataSource.TRAJECTORY,
                datasheet_name="manual-b",
                document_page_count=1,
                document_id="legacy:manual-b",
                split=EvaluationSplit.TEST,
                category=QuestionCategory.REFUSAL,
                runnable=True,
                question="second?",
                gold_answer="no",
                expected_response=ExpectedResponse.REFUSE,
                evidence=[
                    GoldenEvidence(evidence_id="ev-b", type="paragraph", section="B", quote="no")
                ],
                source_review=SourceReview(status=ReviewStatus.HUMAN_VERIFIED, notes="checked"),
            ),
        ],
    )


def _map() -> EvidenceMap:
    return EvidenceMap.model_validate(
        {
            "schema_version": "1.0",
            "evidence": [
                {"evidence_id": "ev-a", "document_id": "legacy:manual-a", "chunk_ids": ["chunk-a"]},
                {"evidence_id": "ev-b", "document_id": "legacy:manual-b", "chunk_ids": ["chunk-b"]},
            ],
        }
    )


def test_evidence_map_accepts_document_fingerprints_and_keyed_evidence() -> None:
    evidence_map = EvidenceMap.model_validate(
        {
            "schema_version": "1.0",
            "documents": {"legacy:manual-a": {"chunks_sha256": "abc"}},
            "evidence": {
                "ev-a": {
                    "document_id": "legacy:manual-a",
                    "chunk_ids": ["chunk-a"],
                    "status": "human_verified",
                }
            },
        }
    )

    assert evidence_map.documents["legacy:manual-a"]["chunks_sha256"] == "abc"
    assert evidence_map.evidence[0].evidence_id == "ev-a"


class FakeGateway:
    async def retrieve(self, *, document_id: str, question: str, mode: RetrievalMode, limit: int):
        del question, limit
        chunk = "chunk-a" if document_id.endswith("manual-a") else "chunk-b"
        return [EvaluationCandidate(chunk_id=chunk, document_id=document_id, score=0.5)]

    async def rerank(
        self, *, document_id: str, question: str, mode: RetrievalMode, candidates, limit: int
    ):
        del document_id, question, mode, limit
        return list(reversed(candidates))

    async def answer(self, *, document_id: str, question: str):
        del question
        return AnswerPrediction(
            id=1 if document_id.endswith("manual-a") else 2,
            response=(
                ExpectedResponse.ANSWER
                if document_id.endswith("manual-a")
                else ExpectedResponse.REFUSE
            ),
        )


class FailingGateway(FakeGateway):
    async def retrieve(self, *, document_id: str, question: str, mode: RetrievalMode, limit: int):
        if document_id.endswith("manual-b"):
            raise RuntimeError("offline")
        return await super().retrieve(
            document_id=document_id, question=question, mode=mode, limit=limit
        )


class FakeJudge:
    model = "fake-judge"
    rubric_version = "test-rubric-v1"

    async def evaluate(self, case: GoldenCase, answer: object) -> JudgeResult:
        del answer
        full = JudgeDimension(score=4, reason="Correct and supported.")
        return JudgeResult(
            case_id=case.id,
            verdict="pass",
            response_correct=True,
            semantic_correctness=full,
            citation_groundedness=full,
            rationale="The candidate matches the reference.",
            confidence=1,
            judge_model=self.model,
            rubric_version=self.rubric_version,
        )


async def test_online_runner_records_every_stage_and_writes_reports(tmp_path: Path) -> None:
    report = await run_online_evaluation(
        _dataset(),
        _map(),
        FakeGateway(),
        OnlineRunConfig(modes=[RetrievalMode.BM25, RetrievalMode.HYBRID], rerank=True),
        EvaluationSplit.TEST,
    )

    assert [item.mode for item in report.mode_metrics] == ["bm25+rerank", "hybrid+rerank"]
    assert all(item.retrieval.recall_at_10 == 1.0 for item in report.mode_metrics)
    assert all(item.retrieval.evidence_hit_at_10 == 1.0 for item in report.mode_metrics)
    assert [stage.stage for stage in report.cases[0].stages] == [
        "bm25",
        "bm25+rerank",
        "hybrid",
        "hybrid+rerank",
    ]
    assert report.latency_ms["hybrid+rerank"]["count"] == 2

    json_path = tmp_path / "report.json"
    markdown_path = tmp_path / "report.md"
    write_online_report(report, json_path, markdown_path)
    assert '"mode": "hybrid+rerank"' in json_path.read_text(encoding="utf-8")
    assert "Evidence hit@10" in markdown_path.read_text(encoding="utf-8")


async def test_online_runner_preserves_failure_stage_input_candidates_and_error() -> None:
    report = await run_online_evaluation(
        _dataset(), _map(), FailingGateway(), OnlineRunConfig(modes=[RetrievalMode.BM25])
    )

    failure = report.cases[1].failure
    assert failure is not None
    assert failure.stage == "bm25"
    assert failure.input["document_id"] == "legacy:manual-b"
    assert failure.candidates == []
    assert failure.error == "RuntimeError: offline"
    assert report.mode_metrics[0].retrieval.evaluated_cases == 2
    assert report.mode_metrics[0].retrieval.recall_at_10 == 0.5


async def test_online_runner_optionally_evaluates_answers() -> None:
    report = await run_online_evaluation(
        _dataset(),
        _map(),
        FakeGateway(),
        OnlineRunConfig(modes=[RetrievalMode.HYBRID], include_answers=True),
        judge=FakeJudge(),
    )

    assert report.answers is not None
    assert report.judge == {"model": "fake-judge", "rubric_version": "test-rubric-v1"}
    assert report.answers["pass_rate"] == 1.0
    assert report.answers["response_accuracy"] == 1.0
    assert [stage.stage for stage in report.cases[0].stages] == [
        "hybrid",
        "answer",
        "judge",
    ]
    assert report.cases[0].judge_result is not None


async def test_atomic_online_runner_only_uses_retrieval_and_keeps_query_id() -> None:
    atomic = AtomicRetrievalDataset(
        schema_version="1.1",
        source_golden_sha256="a" * 64,
        cases=[
            AtomicRetrievalCase(
                id="1:one",
                case_id=1,
                requirement_id="one",
                document_id="legacy:manual-a",
                split=EvaluationSplit.TEST,
                category=QuestionCategory.PARAMETER_LOOKUP,
                scope="local",
                evidence_format="text",
                query="atomic first?",
                required_evidence_ids=["ev-a"],
            )
        ],
    )
    report = await run_atomic_online_evaluation(
        atomic,
        _map(),
        FakeGateway(),
        OnlineRunConfig(modes=[RetrievalMode.HYBRID]),
        EvaluationSplit.TEST,
    )

    assert report.mode_metrics[0].overall.evidence_hit_at_10 == 1.0
    assert report.cases[0].id == "1:one"
    assert report.cases[0].query == "atomic first?"


async def test_atomic_online_runner_records_raw_and_rerank_stages_per_mode() -> None:
    atomic = AtomicRetrievalDataset(
        schema_version="1.1",
        source_golden_sha256="a" * 64,
        cases=[
            AtomicRetrievalCase(
                id="1:one",
                case_id=1,
                requirement_id="one",
                document_id="legacy:manual-a",
                split=EvaluationSplit.TEST,
                category=QuestionCategory.PARAMETER_LOOKUP,
                scope="local",
                evidence_format="text",
                query="atomic first?",
                required_evidence_ids=["ev-a"],
            ),
            AtomicRetrievalCase(
                id="2:two",
                case_id=2,
                requirement_id="two",
                document_id="legacy:manual-b",
                split=EvaluationSplit.TEST,
                category=QuestionCategory.REFUSAL,
                scope="local",
                evidence_format="text",
                query="atomic second?",
                required_evidence_ids=["ev-b"],
            ),
        ],
    )
    report = await run_atomic_online_evaluation(
        atomic,
        _map(),
        FakeGateway(),
        OnlineRunConfig(modes=[RetrievalMode.HYBRID], rerank=True),
        EvaluationSplit.TEST,
    )

    # Raw + rerank stages recorded in a single run, in mode-then-rerank order.
    assert [item.stage for item in report.mode_metrics] == ["hybrid", "hybrid+rerank"]
    assert report.cases[0].ranked_candidates.keys() == {"hybrid", "hybrid+rerank"}
    assert report.cases[1].ranked_candidates.keys() == {"hybrid", "hybrid+rerank"}
    # Both stages see the rerank-delegated gateway output (it reverses raw).
    raw_hits = report.mode_metrics[0].overall.evidence_hit_at_10
    rerank_hits = report.mode_metrics[1].overall.evidence_hit_at_10
    assert raw_hits == 1.0
    assert rerank_hits == 1.0


async def test_atomic_online_runner_attributes_raw_failure_to_raw_stage() -> None:
    atomic = AtomicRetrievalDataset(
        schema_version="1.1",
        source_golden_sha256="a" * 64,
        cases=[
            AtomicRetrievalCase(
                id="1:one",
                case_id=1,
                requirement_id="one",
                document_id="legacy:manual-a",
                split=EvaluationSplit.TEST,
                category=QuestionCategory.PARAMETER_LOOKUP,
                scope="local",
                evidence_format="text",
                query="atomic first?",
                required_evidence_ids=["ev-a"],
            ),
            AtomicRetrievalCase(
                id="2:two",
                case_id=2,
                requirement_id="two",
                document_id="legacy:manual-b",
                split=EvaluationSplit.TEST,
                category=QuestionCategory.REFUSAL,
                scope="local",
                evidence_format="text",
                query="atomic second?",
                required_evidence_ids=["ev-b"],
            ),
        ],
    )
    report = await run_atomic_online_evaluation(
        atomic,
        _map(),
        FailingGateway(),
        OnlineRunConfig(modes=[RetrievalMode.HYBRID], rerank=True),
        EvaluationSplit.TEST,
    )

    failure = report.cases[1].failure
    assert failure is not None
    # The failing sample never reached rerank; raw stage must own the failure.
    assert failure.stage == "hybrid"
    assert "offline" in failure.error
    # Raw candidates were never stored for the failed sample.
    assert "hybrid" not in report.cases[1].ranked_candidates
    assert "hybrid+rerank" not in report.cases[1].ranked_candidates


def test_chunk_metrics_ignore_unmapped_and_cross_document_evidence() -> None:
    evidence_map = EvidenceMap.model_validate(
        {
            "schema_version": "1.0",
            "evidence": [
                {"evidence_id": "ev-a", "document_id": "legacy:wrong", "chunk_ids": ["wrong"]},
                {"evidence_id": "ev-b", "document_id": "legacy:manual-b", "chunk_ids": ["chunk-b"]},
            ],
        }
    )
    from datasheet_agent.evaluation.models import ChunkRetrievalPrediction

    metrics = evaluate_chunk_retrieval(
        _dataset(),
        evidence_map,
        [
            ChunkRetrievalPrediction(id=1, ranked_chunk_ids=["wrong"]),
            ChunkRetrievalPrediction(id=2, ranked_chunk_ids=["chunk-b"]),
        ],
    )

    assert metrics.evaluated_cases == 1
    assert metrics.recall_at_10 == 1.0


def _atomic_dataset_two_cases() -> AtomicRetrievalDataset:
    """Two cases that straddle splits, categories and evidence formats."""
    return AtomicRetrievalDataset(
        schema_version="1.1",
        source_golden_sha256="a" * 64,
        cases=[
            AtomicRetrievalCase(
                id="1:one",
                case_id=1,
                requirement_id="one",
                document_id="legacy:manual-a",
                split=EvaluationSplit.TEST,
                category=QuestionCategory.PARAMETER_LOOKUP,
                scope=RetrievalScope.LOCAL,
                evidence_format=EvidenceFormat.TEXT,
                query="atomic first?",
                required_evidence_ids=["ev-a"],
            ),
            AtomicRetrievalCase(
                id="2:two",
                case_id=2,
                requirement_id="two",
                document_id="legacy:manual-b",
                split=EvaluationSplit.TUNING,
                category=QuestionCategory.REFUSAL,
                scope=RetrievalScope.EXHAUSTIVE,
                evidence_format=EvidenceFormat.TABLE,
                query="atomic second?",
                required_evidence_ids=["ev-b"],
            ),
        ],
    )


async def test_atomic_online_report_writes_full_json_and_markdown(tmp_path: Path) -> None:
    report = await run_atomic_online_evaluation(
        _atomic_dataset_two_cases(),
        _map(),
        FakeGateway(),
        OnlineRunConfig(modes=[RetrievalMode.HYBRID]),
    )

    json_path = tmp_path / "atomic.json"
    markdown_path = tmp_path / "atomic.md"
    write_atomic_online_report(report, json_path, markdown_path)

    payload = json.loads(json_path.read_text(encoding="utf-8"))
    assert payload == report.model_dump(mode="json")
    assert payload["config"]["candidate_limit"] == report.config.candidate_limit

    markdown = markdown_path.read_text(encoding="utf-8")
    assert "Generated:" in markdown
    assert f"Candidate limit: {report.config.candidate_limit}" in markdown
    # Default index_version is recorded as the literal "unspecified".
    assert "Index version: unspecified" in markdown
    assert "Failures: 0" in markdown
    assert "### hybrid — overall" in markdown
    for column in (
        "Evidence hit@5",
        "Evidence hit@10",
        "Evidence hit@20",
        "Requirement success@5",
        "Requirement success@10",
        "Requirement success@20",
        "Chunk recall@5",
        "Chunk recall@10",
        "Chunk recall@20",
        "MRR",
        "nDCG@10",
    ):
        assert column in markdown


async def test_atomic_online_markdown_includes_raw_and_rerank_stages(tmp_path: Path) -> None:
    report = await run_atomic_online_evaluation(
        _atomic_dataset_two_cases(),
        _map(),
        FakeGateway(),
        OnlineRunConfig(modes=[RetrievalMode.HYBRID], rerank=True),
    )
    write_atomic_online_report(report, tmp_path / "atomic.json", tmp_path / "atomic.md")

    markdown = (tmp_path / "atomic.md").read_text(encoding="utf-8")
    # Both stages appear in stage order: raw then rerank.
    raw_index = markdown.index("### hybrid — overall")
    rerank_index = markdown.index("### hybrid+rerank — overall")
    assert raw_index < rerank_index


async def test_atomic_online_markdown_lists_format_and_split_groups(tmp_path: Path) -> None:
    report = await run_atomic_online_evaluation(
        _atomic_dataset_two_cases(),
        _map(),
        FakeGateway(),
        OnlineRunConfig(modes=[RetrievalMode.HYBRID]),
    )
    write_atomic_online_report(report, tmp_path / "atomic.json", tmp_path / "atomic.md")

    markdown = (tmp_path / "atomic.md").read_text(encoding="utf-8")
    # Both EvaluationSplit partitions are visible so callers can compare
    # them even when the run was filtered to a single split.
    assert "| split:test |" in markdown
    assert "| split:tuning |" in markdown
    assert "| format:text |" in markdown
    assert "| format:table |" in markdown
    # Category partitions are emitted too.
    assert "category:parameter_lookup" in markdown
    assert "category:refusal" in markdown


async def test_atomic_online_markdown_reports_failure_count(tmp_path: Path) -> None:
    report = await run_atomic_online_evaluation(
        _atomic_dataset_two_cases(),
        _map(),
        FailingGateway(),
        OnlineRunConfig(modes=[RetrievalMode.HYBRID]),
    )
    write_atomic_online_report(report, tmp_path / "atomic.json", tmp_path / "atomic.md")

    markdown = (tmp_path / "atomic.md").read_text(encoding="utf-8")
    assert "Failures: 1" in markdown
    assert "## Failures" in markdown
    assert "RuntimeError: offline" in markdown


async def test_atomic_online_source_versions_default_index_to_unspecified() -> None:
    report = await run_atomic_online_evaluation(
        _atomic_dataset_two_cases(),
        _map(),
        FakeGateway(),
        OnlineRunConfig(modes=[RetrievalMode.HYBRID]),
    )

    # The key is always present; the literal "unspecified" means the operator
    # did not pass --index-version and the report MUST NOT pretend otherwise.
    assert report.source_versions["index_version"] == "unspecified"


async def test_atomic_online_source_versions_record_explicit_index_verbatim() -> None:
    explicit = "es-prod-2026.09.16-rev42"
    report = await run_atomic_online_evaluation(
        _atomic_dataset_two_cases(),
        _map(),
        FakeGateway(),
        OnlineRunConfig(modes=[RetrievalMode.HYBRID], index_version=explicit),
    )

    assert report.source_versions["index_version"] == explicit


# ---------------------------------------------------------------------------
# Per-case outcome and rerank-comparison wiring.  These tests focus on the
# derived AtomicCaseOutcome/AtomicRerankComparison surfaces, which exist so a
# reader can audit rerank gains or regressions without averaging away detail.
# ---------------------------------------------------------------------------


def _atomic_with_multi_evidence() -> AtomicRetrievalDataset:
    """Two atomic samples on the same document, both requiring multiple evidence."""
    return AtomicRetrievalDataset(
        schema_version="1.1",
        source_golden_sha256="a" * 64,
        cases=[
            AtomicRetrievalCase(
                id="1:dual",
                case_id=1,
                requirement_id="dual",
                document_id="legacy:manual-a",
                split=EvaluationSplit.TEST,
                category=QuestionCategory.PARAMETER_LOOKUP,
                scope=RetrievalScope.LOCAL,
                evidence_format=EvidenceFormat.MIXED,
                query="atomic dual?",
                required_evidence_ids=["ev-a", "ev-a2"],
            ),
        ],
    )


def _multi_evidence_map() -> EvidenceMap:
    return EvidenceMap.model_validate(
        {
            "schema_version": "1.0",
            "evidence": [
                {
                    "evidence_id": "ev-a",
                    "document_id": "legacy:manual-a",
                    "chunk_ids": ["chunk-a"],
                },
                {
                    "evidence_id": "ev-a2",
                    "document_id": "legacy:manual-a",
                    "chunk_ids": ["chunk-a2"],
                },
            ],
        }
    )


def _atomic_sample(*, evidence_ids: list[str]) -> AtomicRetrievalCase:
    return AtomicRetrievalCase(
        id="1:req",
        case_id=1,
        requirement_id="req",
        document_id="legacy:manual-a",
        split=EvaluationSplit.TEST,
        category=QuestionCategory.PARAMETER_LOOKUP,
        scope=RetrievalScope.LOCAL,
        evidence_format=EvidenceFormat.TEXT,
        query="q?",
        required_evidence_ids=evidence_ids,
    )


def _case_result(
    stage_chunks: dict[str, list[str]],
) -> AtomicOnlineCaseResult:
    return AtomicOnlineCaseResult(
        id="1:req",
        document_id="legacy:manual-a",
        query="q?",
        ranked_candidates={
            stage: [
                EvaluationCandidate(chunk_id=cid, document_id="legacy:manual-a", score=0.5)
                for cid in chunks
            ]
            for stage, chunks in stage_chunks.items()
        },
    )


def _outcome_for(
    sample: AtomicRetrievalCase,
    evidence_map: EvidenceMap,
    chunks: list[str],
    *,
    stage: str = "hybrid",
) -> AtomicCaseOutcome:
    """Convenience helper that runs the public outcome helper for one stage."""
    return _compute_atomic_case_outcome(sample, evidence_map, _case_result({stage: chunks}), stage)


def test_relevant_chunks_by_evidence_drops_unmapped_and_cross_document() -> None:
    """Unmapped evidence and other-document mappings must not contribute."""
    evidence_map = EvidenceMap.model_validate(
        {
            "schema_version": "1.0",
            "evidence": [
                {"evidence_id": "ev-a", "document_id": "legacy:manual-a", "chunk_ids": ["a"]},
                {"evidence_id": "ev-x", "document_id": "legacy:other", "chunk_ids": ["x"]},
            ],
        }
    )
    sample = _atomic_sample(evidence_ids=["ev-a", "ev-x", "ev-missing"])
    relevant = _relevant_chunks_by_evidence(sample, evidence_map)

    assert relevant == {"ev-a": {"a"}}


def test_compute_atomic_case_outcome_reports_hit_success_and_rank() -> None:
    sample = _atomic_sample(evidence_ids=["ev-a"])
    evidence_map = EvidenceMap.model_validate(
        {
            "schema_version": "1.0",
            "evidence": [
                {"evidence_id": "ev-a", "document_id": "legacy:manual-a", "chunk_ids": ["chunk-a"]}
            ],
        }
    )
    outcome = _outcome_for(
        sample,
        evidence_map,
        ["noise", "chunk-a", "other"],
        stage="hybrid",
    )

    assert outcome.stage == "hybrid"
    assert outcome.evidence_hit_at_10 == 1.0
    assert outcome.requirement_success_at_10 == 1.0
    assert outcome.first_relevant_rank == 2
    assert outcome.empty is False


def test_compute_atomic_case_outcome_dedupes_chunks_and_handles_unhit() -> None:
    """Duplicate chunks must not double-count and an empty result is reported empty."""
    sample = _atomic_sample(evidence_ids=["ev-a"])
    evidence_map = EvidenceMap.model_validate(
        {
            "schema_version": "1.0",
            "evidence": [
                {"evidence_id": "ev-a", "document_id": "legacy:manual-a", "chunk_ids": ["chunk-a"]}
            ],
        }
    )
    duplicated = _outcome_for(
        sample,
        evidence_map,
        ["chunk-a", "chunk-a", "noise"],
        stage="hybrid",
    )
    # The duplicate collapses to a single chunk_id before ranking; the rank
    # stays at 1 and hit/success stay 1.0 because the unique entry matches.
    assert duplicated.evidence_hit_at_10 == 1.0
    assert duplicated.requirement_success_at_10 == 1.0
    assert duplicated.first_relevant_rank == 1

    missing = _outcome_for(sample, evidence_map, ["noise", "more-noise"], stage="hybrid")
    assert missing.evidence_hit_at_10 == 0.0
    assert missing.requirement_success_at_10 == 0.0
    assert missing.first_relevant_rank is None

    empty = _outcome_for(sample, evidence_map, [], stage="hybrid")
    assert empty.empty is True
    assert empty.first_relevant_rank is None
    assert empty.evidence_hit_at_10 == 0.0


def test_compute_atomic_case_outcome_measures_partial_evidence_hit() -> None:
    """A multi-evidence requirement covers hit/success independently."""
    sample = _atomic_sample(evidence_ids=["ev-a", "ev-a2"])
    evidence_map = _multi_evidence_map()
    outcome = _outcome_for(
        sample,
        evidence_map,
        ["chunk-a", "noise"],
        stage="hybrid",
    )

    assert outcome.evidence_hit_at_10 == pytest.approx(0.5)
    # Neither evidence is fully covered, so the requirement is not satisfied.
    assert outcome.requirement_success_at_10 == 0.0
    assert outcome.first_relevant_rank == 1


def test_classify_rerank_change_follows_priority_order() -> None:
    """success → hit → first rank, each with up/down, then unchanged."""
    base = AtomicCaseOutcome(
        case_id="1:req",
        stage="raw",
        evidence_hit_at_10=0.5,
        requirement_success_at_10=0.0,
        first_relevant_rank=5,
    )

    success_up = base.model_copy(update={"requirement_success_at_10": 1.0})
    assert _classify_rerank_change(base, success_up) == "improved"

    # Strict-correct down pair: flip a positive success value down to zero.
    raw_full = base.model_copy(update={"requirement_success_at_10": 1.0})
    down = base.model_copy()
    assert _classify_rerank_change(raw_full, down) == "regressed"

    hit_up = base.model_copy(update={"evidence_hit_at_10": 1.0})
    assert _classify_rerank_change(base, hit_up) == "improved"

    hit_down = AtomicCaseOutcome(
        case_id="1:req",
        stage="raw",
        evidence_hit_at_10=0.5,
        requirement_success_at_10=0.0,
        first_relevant_rank=5,
    )
    down_to = AtomicCaseOutcome(
        case_id="1:req",
        stage="rerank",
        evidence_hit_at_10=0.0,
        requirement_success_at_10=0.0,
        first_relevant_rank=5,
    )
    assert _classify_rerank_change(hit_down, down_to) == "regressed"

    rank_up = base.model_copy(update={"first_relevant_rank": 2})
    assert _classify_rerank_change(base, rank_up) == "improved"

    rank_down = base.model_copy(update={"first_relevant_rank": 8})
    assert _classify_rerank_change(base, rank_down) == "regressed"

    assert _classify_rerank_change(base, base) == "unchanged"


def _atomic_three_cases() -> AtomicRetrievalDataset:
    """Three atomic samples, each pinned to the same evidence mapping."""
    return AtomicRetrievalDataset(
        schema_version="1.1",
        source_golden_sha256="a" * 64,
        cases=[
            AtomicRetrievalCase(
                id="1:improved",
                case_id=1,
                requirement_id="improved",
                document_id="legacy:manual-a",
                split=EvaluationSplit.TEST,
                category=QuestionCategory.PARAMETER_LOOKUP,
                scope=RetrievalScope.LOCAL,
                evidence_format=EvidenceFormat.TEXT,
                query="improved?",
                required_evidence_ids=["ev-a"],
            ),
            AtomicRetrievalCase(
                id="2:regressed",
                case_id=2,
                requirement_id="regressed",
                document_id="legacy:manual-a",
                split=EvaluationSplit.TEST,
                category=QuestionCategory.PARAMETER_LOOKUP,
                scope=RetrievalScope.LOCAL,
                evidence_format=EvidenceFormat.TEXT,
                query="regressed?",
                required_evidence_ids=["ev-a"],
            ),
            AtomicRetrievalCase(
                id="3:unchanged",
                case_id=3,
                requirement_id="unchanged",
                document_id="legacy:manual-a",
                split=EvaluationSplit.TEST,
                category=QuestionCategory.PARAMETER_LOOKUP,
                scope=RetrievalScope.LOCAL,
                evidence_format=EvidenceFormat.TEXT,
                query="unchanged?",
                required_evidence_ids=["ev-a"],
            ),
        ],
    )


async def test_atomic_online_runner_classifies_improved_regressed_unchanged() -> None:
    """Three cases → improved/regressed/unchanged in one rerank run."""

    async def scripted_rerank(*, document_id, question, mode, candidates, limit):
        # ``document_id``, ``mode`` and ``candidates`` are required by the
        # gateway protocol; ``limit`` is unused but kept explicit for clarity.
        del document_id, mode, candidates, limit
        # ``question`` carries the case id from the script so each atomic case
        # can branch without depending on a parallel mapping structure.
        if "improved" in question:
            # Raw has chunk-other at rank 1; rerank lifts chunk-a to rank 1.
            return [
                EvaluationCandidate(chunk_id="chunk-a", document_id="legacy:manual-a", score=0.9),
                EvaluationCandidate(
                    chunk_id="chunk-other", document_id="legacy:manual-a", score=0.1
                ),
            ]
        if "regressed" in question:
            # Raw has chunk-a at rank 1; rerank pushes it to rank 2.
            return [
                EvaluationCandidate(
                    chunk_id="chunk-other", document_id="legacy:manual-a", score=0.9
                ),
                EvaluationCandidate(chunk_id="chunk-a", document_id="legacy:manual-a", score=0.1),
            ]
        # unchanged: rerank preserves order
        return [
            EvaluationCandidate(chunk_id="chunk-a", document_id="legacy:manual-a", score=0.9),
            EvaluationCandidate(chunk_id="chunk-other", document_id="legacy:manual-a", score=0.1),
        ]

    class ScriptedGateway(FakeGateway):
        async def retrieve(self, *, document_id, question, mode, limit):
            # ``document_id`` and ``limit`` come from the gateway protocol;
            # ``mode`` isn't relevant to this scripted fixture.
            del document_id, mode, limit
            # Raw returns chunk-other first for ``improved`` and chunk-a first
            # for the other two; the rerank script above restores or flips.
            if "improved" in question:
                return [
                    EvaluationCandidate(
                        chunk_id="chunk-other", document_id="legacy:manual-a", score=0.5
                    ),
                    EvaluationCandidate(
                        chunk_id="chunk-a", document_id="legacy:manual-a", score=0.4
                    ),
                ]
            return [
                EvaluationCandidate(chunk_id="chunk-a", document_id="legacy:manual-a", score=0.5),
                EvaluationCandidate(
                    chunk_id="chunk-other", document_id="legacy:manual-a", score=0.4
                ),
            ]

        async def rerank(self, *, document_id, question, mode, candidates, limit):
            return await scripted_rerank(
                document_id=document_id,
                question=question,
                mode=mode,
                candidates=candidates,
                limit=limit,
            )

    report = await run_atomic_online_evaluation(
        _atomic_three_cases(),
        _map(),
        ScriptedGateway(),
        OnlineRunConfig(modes=[RetrievalMode.HYBRID], rerank=True),
        EvaluationSplit.TEST,
    )

    by_case = {item.case_id: item for item in report.comparisons}
    assert by_case["1:improved"].classification == "improved"
    assert by_case["1:improved"].raw.first_relevant_rank == 2
    assert by_case["1:improved"].rerank.first_relevant_rank == 1

    assert by_case["2:regressed"].classification == "regressed"
    assert by_case["2:regressed"].raw.first_relevant_rank == 1
    assert by_case["2:regressed"].rerank.first_relevant_rank == 2

    assert by_case["3:unchanged"].classification == "unchanged"

    # Every (case, stage) emits exactly one outcome — two per case here.
    assert sorted(outcome.stage for outcome in report.outcomes) == [
        "hybrid",
        "hybrid",
        "hybrid",
        "hybrid+rerank",
        "hybrid+rerank",
        "hybrid+rerank",
    ]
    assert {outcome.case_id for outcome in report.outcomes} == {
        "1:improved",
        "2:regressed",
        "3:unchanged",
    }


async def test_atomic_online_runner_records_failed_stage_as_empty_outcome() -> None:
    """When the raw stage raises, its outcome is empty and rerank is skipped."""

    class AlwaysFailingGateway(FakeGateway):
        async def retrieve(self, *, document_id, question, mode, limit):
            raise RuntimeError("offline")

    atomic = AtomicRetrievalDataset(
        schema_version="1.1",
        source_golden_sha256="a" * 64,
        cases=[
            AtomicRetrievalCase(
                id="1:one",
                case_id=1,
                requirement_id="one",
                document_id="legacy:manual-a",
                split=EvaluationSplit.TEST,
                category=QuestionCategory.PARAMETER_LOOKUP,
                scope=RetrievalScope.LOCAL,
                evidence_format=EvidenceFormat.TEXT,
                query="atomic first?",
                required_evidence_ids=["ev-a"],
            ),
        ],
    )
    report = await run_atomic_online_evaluation(
        atomic,
        _map(),
        AlwaysFailingGateway(),
        OnlineRunConfig(modes=[RetrievalMode.HYBRID], rerank=True),
        EvaluationSplit.TEST,
    )

    # Outcomes must surface the failure as an empty raw outcome so the
    # comparison (which is omitted when rerank never ran) stays attributable.
    raw_outcomes = [outcome for outcome in report.outcomes if outcome.stage == "hybrid"]
    assert len(raw_outcomes) == 1
    assert raw_outcomes[0].empty is True
    assert raw_outcomes[0].first_relevant_rank is None
    # The rerank stage never ran, but the audit still records an empty row
    # alongside the failed raw outcome so a reader can see the failure was
    # honored (and so rerank vs raw stays a like-for-like comparison).
    assert report.cases[0].failure is not None
    assert report.cases[0].failure.stage == "hybrid"
    assert len(report.comparisons) == 1
    comparison = report.comparisons[0]
    assert comparison.raw.empty is True
    assert comparison.rerank.empty is True
    # Two empty sides remain "unchanged" so the per-case row stays
    # greppable; the failure itself is the actionable signal.
    assert comparison.classification == "unchanged"


async def test_atomic_online_markdown_includes_per_case_rerank_changes(tmp_path: Path) -> None:
    report = await run_atomic_online_evaluation(
        _atomic_three_cases(),
        _map(),
        FakeGateway(),
        OnlineRunConfig(modes=[RetrievalMode.HYBRID], rerank=True),
        EvaluationSplit.TEST,
    )
    write_atomic_online_report(report, tmp_path / "atomic.json", tmp_path / "atomic.md")

    markdown = (tmp_path / "atomic.md").read_text(encoding="utf-8")
    assert "## Per-case rerank changes" in markdown
    # Header columns are explicit so callers can grep per metric.
    assert "Raw first rank" in markdown
    assert "Rerank first rank" in markdown
    # Every case appears, even ``unchanged`` ones.
    for case_id in ("1:improved", "2:regressed", "3:unchanged"):
        assert f"`{case_id}`" in markdown
    # The total/tally footer reports the bucket counts.
    assert "Total comparisons: 3" in markdown
    assert "improved=" in markdown
    assert "regressed=" in markdown
    assert "unchanged=" in markdown

    # JSON contains the new fields verbatim so downstream tools can consume them.
    payload = json.loads((tmp_path / "atomic.json").read_text(encoding="utf-8"))
    assert "outcomes" in payload
    assert "comparisons" in payload
    assert payload["schema_version"] == "1.2"
    assert {item["classification"] for item in payload["comparisons"]} == {"unchanged"}


async def test_atomic_online_markdown_lists_no_rerank_when_disabled(tmp_path: Path) -> None:
    report = await run_atomic_online_evaluation(
        _atomic_with_multi_evidence(),
        _multi_evidence_map(),
        FakeGateway(),
        OnlineRunConfig(modes=[RetrievalMode.HYBRID]),
    )
    write_atomic_online_report(report, tmp_path / "atomic.json", tmp_path / "atomic.md")

    markdown = (tmp_path / "atomic.md").read_text(encoding="utf-8")
    # Without rerank the per-case section stays in the report but says so
    # explicitly so audit consumers don't mistake absence for an empty run.
    assert "## Per-case rerank changes" in markdown
    assert "No rerank comparisons" in markdown


def _experiment_config() -> RetrievalExperimentConfig:
    return RetrievalExperimentConfig(
        label="hybrid-70-30",
        modes=[RetrievalMode.HYBRID],
        weights_status="applied",
        requested_bm25_rrf_weight=7.0,
        requested_vector_rrf_weight=3.0,
        effective_bm25_rrf_weight=1.4,
        effective_vector_rrf_weight=0.6,
        bm25_top_k=50,
        vector_top_k=50,
        num_candidates=300,
        rrf_window=60,
        rrf_rank_constant=60,
        rerank_top_n=50,
        rerank_raw_rank_weight=0.40,
        elasticsearch_index_name="datasheet-agent-chunks-test",
        elasticsearch_index_alias="datasheet-agent-chunks-test-current",
    )


def test_experiment_config_requires_elasticsearch_index_fields() -> None:
    """An experiment snapshot without the physical index identity is invalid."""

    blank_name = _experiment_config().model_dump()
    blank_name["elasticsearch_index_name"] = ""
    with pytest.raises(ValidationError):
        RetrievalExperimentConfig.model_validate(blank_name)

    missing_alias = _experiment_config().model_dump()
    del missing_alias["elasticsearch_index_alias"]
    with pytest.raises(ValidationError):
        RetrievalExperimentConfig.model_validate(missing_alias)


async def test_atomic_report_records_experiment_config(tmp_path: Path) -> None:
    """The experiment snapshot travels inside OnlineRunConfig into the report."""

    report = await run_atomic_online_evaluation(
        _atomic_dataset_two_cases(),
        _map(),
        FakeGateway(),
        OnlineRunConfig(modes=[RetrievalMode.HYBRID], experiment=_experiment_config()),
    )

    assert report.config.experiment is not None
    assert report.config.experiment.label == "hybrid-70-30"
    assert report.config.experiment.weights_status == "applied"
    assert report.config.experiment.effective_bm25_rrf_weight == pytest.approx(1.4)
    assert report.config.experiment.elasticsearch_index_name == "datasheet-agent-chunks-test"
    assert (
        report.config.experiment.elasticsearch_index_alias == "datasheet-agent-chunks-test-current"
    )

    write_atomic_online_report(report, tmp_path / "a.json", tmp_path / "a.md")
    payload = json.loads((tmp_path / "a.json").read_text(encoding="utf-8"))
    assert payload["config"]["experiment"]["label"] == "hybrid-70-30"
    assert payload["config"]["experiment"]["rerank_raw_rank_weight"] == pytest.approx(0.40)
    assert payload["config"]["experiment"]["elasticsearch_index_name"] == (
        "datasheet-agent-chunks-test"
    )
    assert payload["config"]["experiment"]["elasticsearch_index_alias"] == (
        "datasheet-agent-chunks-test-current"
    )

    markdown = (tmp_path / "a.md").read_text(encoding="utf-8")
    assert "## Experiment" in markdown
    assert "Label: hybrid-70-30" in markdown
    assert "requested bm25=7.0 / vector=3.0" in markdown
    assert "effective bm25=1.4 / vector=0.6" in markdown
    assert "Rerank raw-rank weight: 0.4" in markdown
    assert "Elasticsearch index: datasheet-agent-chunks-test" in markdown
    assert "Elasticsearch index alias: datasheet-agent-chunks-test-current" in markdown


async def test_atomic_report_marks_weights_ignored_for_single_channel(
    tmp_path: Path,
) -> None:
    experiment = _experiment_config().model_copy(
        update={
            "label": "bm25-only",
            "modes": [RetrievalMode.BM25],
            "weights_status": "ignored_single_channel",
            "effective_bm25_rrf_weight": None,
            "effective_vector_rrf_weight": None,
        }
    )
    report = await run_atomic_online_evaluation(
        _atomic_dataset_two_cases(),
        _map(),
        FakeGateway(),
        OnlineRunConfig(modes=[RetrievalMode.BM25], experiment=experiment),
    )

    write_atomic_online_report(report, tmp_path / "b.json", tmp_path / "b.md")
    markdown = (tmp_path / "b.md").read_text(encoding="utf-8")
    assert "N/A — ignored for a single-channel run" in markdown
    # Single-channel runs record the index/alias audit block just like hybrid
    # runs — the corpus identity does not depend on the retrieval mode.
    assert "Elasticsearch index: datasheet-agent-chunks-test" in markdown
    assert "Elasticsearch index alias: datasheet-agent-chunks-test-current" in markdown


async def test_atomic_report_without_experiment_has_no_experiment_section(
    tmp_path: Path,
) -> None:
    report = await run_atomic_online_evaluation(
        _atomic_dataset_two_cases(),
        _map(),
        FakeGateway(),
        OnlineRunConfig(modes=[RetrievalMode.HYBRID]),
    )

    write_atomic_online_report(report, tmp_path / "c.json", tmp_path / "c.md")
    assert "## Experiment" not in (tmp_path / "c.md").read_text(encoding="utf-8")


async def test_http_gateway_reads_agent_answer_contract() -> None:
    import httpx

    from datasheet_agent.evaluation.runner import HttpEvaluationGateway

    gateway = HttpEvaluationGateway("http://service.test")
    await gateway._client.aclose()

    def handler(request):
        assert request.url.path == "/v1/ask"
        assert json.loads(request.content) == {"document_id": "doc-1", "question": "Voltage?"}
        return httpx.Response(
            200, json={"document_id": "doc-1", "answer": "最大电压32 V（第1页）。"}
        )

    gateway._client = httpx.AsyncClient(
        base_url="http://service.test", transport=httpx.MockTransport(handler)
    )
    try:
        answer = await gateway.answer(document_id="doc-1", question="Voltage?")
        assert answer.conclusion == "最大电压32 V（第1页）。"
        assert answer.parameter_values == []
    finally:
        await gateway.aclose()
