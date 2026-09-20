import math
import re
import unicodedata
from collections.abc import Iterable
from decimal import Decimal, InvalidOperation

from datasheet_agent.evaluation.models import (
    AnswerMetrics,
    AnswerPrediction,
    EvaluationSplit,
    ExpectedResponse,
    GoldenCase,
    GoldenDataset,
    GoldenScalarValue,
    GoldenValueGroup,
    RetrievalMetrics,
    RetrievalPrediction,
)


def _selected_cases(dataset: GoldenDataset, split: EvaluationSplit | None) -> list[GoldenCase]:
    return [
        case for case in dataset.cases if case.runnable and (split is None or case.split is split)
    ]


def _mean(values: Iterable[float]) -> float:
    items = list(values)
    return sum(items) / len(items) if items else 0.0


def _deduplicate(items: list[str]) -> list[str]:
    return list(dict.fromkeys(items))


def evaluate_retrieval(
    dataset: GoldenDataset,
    predictions: list[RetrievalPrediction],
    split: EvaluationSplit | None = None,
) -> RetrievalMetrics:
    prediction_by_id = {prediction.id: prediction for prediction in predictions}
    cases = [case for case in _selected_cases(dataset, split) if case.evidence]
    recalls: dict[int, list[float]] = {5: [], 10: [], 20: []}
    reciprocal_ranks: list[float] = []
    ndcgs: list[float] = []

    for case in cases:
        relevant = {evidence.evidence_id for evidence in case.evidence}
        ranked = _deduplicate(
            prediction_by_id.get(case.id, RetrievalPrediction(id=case.id)).ranked_evidence_ids
        )
        for cutoff in recalls:
            recalls[cutoff].append(len(relevant.intersection(ranked[:cutoff])) / len(relevant))

        first_rank = next((rank for rank, item in enumerate(ranked, 1) if item in relevant), None)
        reciprocal_ranks.append(0.0 if first_rank is None else 1.0 / first_rank)

        dcg = sum(
            1.0 / math.log2(rank + 1)
            for rank, item in enumerate(ranked[:10], 1)
            if item in relevant
        )
        ideal_hits = min(len(relevant), 10)
        ideal_dcg = sum(1.0 / math.log2(rank + 1) for rank in range(1, ideal_hits + 1))
        ndcgs.append(dcg / ideal_dcg)

    return RetrievalMetrics(
        evaluated_cases=len(cases),
        recall_at_5=_mean(recalls[5]),
        recall_at_10=_mean(recalls[10]),
        recall_at_20=_mean(recalls[20]),
        mrr=_mean(reciprocal_ranks),
        ndcg_at_10=_mean(ndcgs),
    )


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).lower().replace("µ", "μ")
    return re.sub(r"\s+", "", text)


def _number(value: str) -> Decimal | None:
    match = re.fullmatch(r"\s*[≈~<>≤≥]?\s*(-?\d+(?:\.\d+)?)\s*", value)
    if not match:
        return None
    try:
        return Decimal(match.group(1))
    except InvalidOperation:
        return None


def _value_matches(expected: str, actual: str, relative_tolerance: Decimal) -> bool:
    expected_number = _number(expected)
    actual_number = _number(actual)
    if expected_number is None or actual_number is None:
        return _normalize(expected) == _normalize(actual)
    tolerance = max(Decimal("1e-12"), abs(expected_number) * relative_tolerance)
    return abs(expected_number - actual_number) <= tolerance


def _group_by_name(groups: list[GoldenValueGroup]) -> dict[str, GoldenValueGroup]:
    return {_normalize(group.name): group for group in groups}


def _scalar_by_qualifier(group: GoldenValueGroup) -> dict[str, GoldenScalarValue]:
    return {_normalize(value.qualifier): value for value in group.values}


def evaluate_answers(
    dataset: GoldenDataset,
    predictions: list[AnswerPrediction],
    split: EvaluationSplit | None = None,
    relative_tolerance: Decimal = Decimal("0.001"),
) -> AnswerMetrics:
    prediction_by_id = {prediction.id: prediction for prediction in predictions}
    cases = _selected_cases(dataset, split)
    response_scores: list[float] = []
    numeric_scores: list[float] = []
    unit_scores: list[float] = []
    qualifier_scores: list[float] = []
    condition_scores: list[float] = []
    citation_scores: list[float] = []
    expected_answer_cases = 0

    for case in cases:
        prediction = prediction_by_id.get(case.id)
        response_scores.append(
            float(prediction is not None and prediction.response is case.expected_response)
        )
        if case.expected_response is ExpectedResponse.REFUSE:
            continue

        expected_answer_cases += 1
        predicted_groups = _group_by_name(prediction.answer_values) if prediction else {}
        for expected_group in case.answer_values:
            predicted_group = predicted_groups.get(_normalize(expected_group.name))
            predicted_scalars = (
                _scalar_by_qualifier(predicted_group) if predicted_group is not None else {}
            )
            if expected_group.conditions:
                condition_scores.append(
                    float(
                        predicted_group is not None
                        and _normalize(expected_group.conditions)
                        == _normalize(predicted_group.conditions)
                    )
                )
            for expected_scalar in expected_group.values:
                actual = predicted_scalars.get(_normalize(expected_scalar.qualifier))
                qualifier_scores.append(float(actual is not None))
                if _number(expected_scalar.value) is not None:
                    numeric_scores.append(
                        float(
                            actual is not None
                            and _value_matches(
                                expected_scalar.value, actual.value, relative_tolerance
                            )
                        )
                    )
                if expected_scalar.unit:
                    unit_scores.append(
                        float(
                            actual is not None
                            and _normalize(actual.unit) == _normalize(expected_scalar.unit)
                        )
                    )

        relevant = {evidence.evidence_id for evidence in case.evidence}
        cited = _deduplicate(prediction.cited_evidence_ids) if prediction else []
        citation_scores.append(len(relevant.intersection(cited)) / len(cited) if cited else 0.0)

    return AnswerMetrics(
        evaluated_cases=len(cases),
        expected_answer_cases=expected_answer_cases,
        response_accuracy=_mean(response_scores),
        numeric_accuracy=_mean(numeric_scores),
        unit_accuracy=_mean(unit_scores),
        qualifier_accuracy=_mean(qualifier_scores),
        condition_completeness=_mean(condition_scores),
        citation_precision=_mean(citation_scores),
    )
