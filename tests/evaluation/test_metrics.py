from decimal import Decimal

from datasheet_agent.evaluation.metrics import evaluate_answers, evaluate_retrieval
from datasheet_agent.evaluation.models import (
    AnswerPrediction,
    DataSource,
    Difficulty,
    EvaluationSplit,
    ExpectedResponse,
    GoldenCase,
    GoldenDataset,
    GoldenEvidence,
    GoldenScalarValue,
    GoldenValueGroup,
    QuestionCategory,
    RetrievalPrediction,
    ReviewStatus,
    SourceReview,
)


def _dataset() -> GoldenDataset:
    answer_case = GoldenCase(
        id=1,
        difficulty=Difficulty.EASY,
        data_source=DataSource.GENERATED,
        datasheet_name="manual-a",
        document_page_count=10,
        document_id="legacy:manual-a",
        split=EvaluationSplit.TEST,
        category=QuestionCategory.CONDITION_LOOKUP,
        runnable=True,
        question="value?",
        gold_answer="10 mA typ",
        expected_response=ExpectedResponse.ANSWER,
        answer_values=[
            GoldenValueGroup(
                name="current",
                conditions="VCC=5V",
                values=[GoldenScalarValue(qualifier="typ", value="10", unit="mA")],
            )
        ],
        evidence=[
            GoldenEvidence(
                evidence_id="ev-1", type="table_row", section="Electrical", quote="10 mA"
            ),
            GoldenEvidence(
                evidence_id="ev-2", type="footnote", section="Electrical", quote="VCC=5V"
            ),
        ],
        source_review=SourceReview(status=ReviewStatus.AI_VERIFIED, notes="checked"),
    )
    refusal_case = GoldenCase(
        id=2,
        difficulty=Difficulty.EASY,
        data_source=DataSource.TRAJECTORY,
        datasheet_name="manual-b",
        document_page_count=20,
        document_id="legacy:manual-b",
        split=EvaluationSplit.TEST,
        category=QuestionCategory.REFUSAL,
        runnable=True,
        question="unsupported?",
        gold_answer="insufficient evidence",
        expected_response=ExpectedResponse.REFUSE,
        evidence=[
            GoldenEvidence(
                evidence_id="ev-3", type="paragraph", section="Scope", quote="other model"
            )
        ],
        source_review=SourceReview(status=ReviewStatus.AI_VERIFIED, notes="checked"),
    )
    return GoldenDataset(schema_version="1.3", metadata={}, cases=[answer_case, refusal_case])


def test_retrieval_metrics_use_binary_relevance_and_rank() -> None:
    metrics = evaluate_retrieval(
        _dataset(),
        [
            RetrievalPrediction(id=1, ranked_evidence_ids=["wrong", "ev-2", "ev-1"]),
            RetrievalPrediction(id=2, ranked_evidence_ids=["ev-3"]),
        ],
        EvaluationSplit.TEST,
    )

    assert metrics.recall_at_5 == 1.0
    assert metrics.mrr == 0.75
    assert metrics.ndcg_at_10 < 1.0


def test_answer_metrics_score_values_conditions_citations_and_refusal() -> None:
    metrics = evaluate_answers(
        _dataset(),
        [
            AnswerPrediction(
                id=1,
                response=ExpectedResponse.ANSWER,
                answer_values=[
                    GoldenValueGroup(
                        name="current",
                        conditions="VCC=5V",
                        values=[GoldenScalarValue(qualifier="typ", value="10.005", unit="mA")],
                    )
                ],
                cited_evidence_ids=["ev-1", "wrong"],
            ),
            AnswerPrediction(id=2, response=ExpectedResponse.REFUSE),
        ],
        relative_tolerance=Decimal("0.001"),
    )

    assert metrics.response_accuracy == 1.0
    assert metrics.numeric_accuracy == 1.0
    assert metrics.unit_accuracy == 1.0
    assert metrics.qualifier_accuracy == 1.0
    assert metrics.condition_completeness == 1.0
    assert metrics.citation_precision == 0.5


def test_missing_refusal_prediction_is_not_counted_as_correct() -> None:
    metrics = evaluate_answers(_dataset(), [])

    assert metrics.response_accuracy == 0.0
