from pathlib import Path

from datasheet_agent.evaluation.models import (
    AnswerPrediction,
    DataSource,
    Difficulty,
    EvaluationSplit,
    EvidenceMap,
    ExpectedResponse,
    GoldenCase,
    GoldenDataset,
    GoldenEvidence,
    JudgeDimension,
    JudgeResult,
    QuestionCategory,
    ReviewStatus,
    SourceReview,
)
from datasheet_agent.evaluation.runner import (
    EvaluationCandidate,
    OnlineRunConfig,
    evaluate_chunk_retrieval,
    run_online_evaluation,
    write_online_report,
)
from datasheet_agent.retrieval import RetrievalMode


def _dataset() -> GoldenDataset:
    return GoldenDataset(
        schema_version="1.2",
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
