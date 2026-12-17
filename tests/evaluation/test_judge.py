import json

import httpx
import pytest
from pydantic import ValidationError

from datasheet_agent.domain import Evidence
from datasheet_agent.evaluation.judge import (
    OpenAICompatibleJudge,
    _last_json_object,
    aggregate_judgments,
    judge_evidence_window,
)
from datasheet_agent.evaluation.models import (
    AnswerPrediction,
    DataSource,
    Difficulty,
    EvaluationSplit,
    ExpectedResponse,
    GoldenCase,
    GoldenEvidence,
    JudgeDimension,
    JudgeResult,
    QuestionCategory,
    ReviewStatus,
    SourceReview,
)


def test_evidence_window_keeps_each_manual_visible_when_truncating(monkeypatch):
    monkeypatch.setenv("DATASHEET_JUDGE_EVIDENCE_LIMIT", "4")
    first = [Evidence(chunk_id=f"a{i}", document_id="a", text="source") for i in range(8)]
    last = Evidence(chunk_id="b1", document_id="b", text="source")
    assert judge_evidence_window([*first, last]) == [first[0], last, first[1], first[2]]
    assert judge_evidence_window(first) == first[:4]
    assert judge_evidence_window([*first[:2], last]) == [*first[:2], last]


def _result(case_id: int, verdict: str, score: int, *, numeric: bool = True) -> JudgeResult:
    dimension = JudgeDimension(score=score, reason="brief reason")
    return JudgeResult.model_validate(
        {
            "case_id": case_id,
            "verdict": verdict,
            "response_correct": verdict != "fail",
            "semantic_correctness": dimension,
            "numeric_correctness": dimension if numeric else None,
            "unit_correctness": dimension if numeric else None,
            "qualifier_correctness": dimension if numeric else None,
            "condition_completeness": dimension,
            "citation_groundedness": dimension,
            "rationale": "concise result",
            "confidence": 0.9,
            "judge_model": "judge",
            "rubric_version": "test-rubric-v1",
        }
    )


def test_aggregate_judgments_normalizes_dimension_scores_and_failures() -> None:
    metrics = aggregate_judgments(
        [_result(1, "pass", 4), _result(2, "partial", 2, numeric=False)],
        attempted_cases=3,
    )

    assert metrics.evaluated_cases == 2
    assert metrics.judge_attempted_cases == 3
    assert metrics.judge_failed_cases == 1
    assert metrics.completion_rate == 2 / 3
    assert metrics.pass_rate == 0.5
    assert metrics.semantic_correctness == 0.75
    assert metrics.numeric_correctness == 1.0


def test_json_parser_uses_last_complete_object_after_reasoning_text() -> None:
    parsed = _last_json_object('<think>{"draft": true}</think>\n{"verdict":"pass"}')

    assert parsed == {"verdict": "pass"}


def test_pass_verdict_rejects_a_failing_dimension() -> None:
    with pytest.raises(ValidationError, match="every applicable dimension"):
        _result(1, "pass", 2)


def test_judge_result_accepts_scored_response_correctness() -> None:
    raw = _result(1, "fail", 0).model_dump()
    raw["response_correct"] = {"score": 0, "reason": "wrong response behavior"}

    assert JudgeResult.model_validate(raw).response_correct is False


async def test_openai_judge_retries_rate_limit_and_validates_json() -> None:
    requests = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal requests
        requests += 1
        assert request.url.path == "/v1/chat/completions"
        if requests == 1:
            return httpx.Response(429, json={"error": {"code": 1310}})
        if requests == 2:
            inconsistent = json.dumps(
                {
                    "case_id": 1,
                    "verdict": "pass",
                    "response_correct": False,
                    "semantic_correctness": {"score": 0, "reason": "incorrect"},
                    "citation_groundedness": {"score": 0, "reason": "unsupported"},
                    "rationale": "The answer is incorrect.",
                    "confidence": 0.95,
                }
            )
            return httpx.Response(200, json={"choices": [{"message": {"content": inconsistent}}]})
        content = json.dumps(
            {
                "case_id": 1,
                "verdict": "pass",
                "response_correct": True,
                "semantic_correctness": {"score": 4, "reason": "correct"},
                "citation_groundedness": {"score": 4, "reason": "supported"},
                "rationale": "The answer is correct and supported.",
                "confidence": 0.95,
            }
        )
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

    case = GoldenCase(
        id=1,
        difficulty=Difficulty.EASY,
        data_source=DataSource.GENERATED,
        datasheet_name="manual",
        document_page_count=1,
        document_id="legacy:manual",
        split=EvaluationSplit.TEST,
        category=QuestionCategory.PARAMETER_LOOKUP,
        runnable=True,
        question="What is the value?",
        gold_answer="10 mA",
        expected_response=ExpectedResponse.ANSWER,
        evidence=[
            GoldenEvidence(evidence_id="ev-1", type="table_row", section="EC", quote="10 mA")
        ],
        source_review=SourceReview(status=ReviewStatus.HUMAN_VERIFIED, notes="checked"),
    )
    judge = OpenAICompatibleJudge(
        base_url="https://judge.example/v1",
        api_key="test",
        model="judge-model",
        max_retries=2,
        retry_base_seconds=0,
        transport=httpx.MockTransport(handler),
    )
    try:
        result = await judge.evaluate(
            case,
            AnswerPrediction(id=1, response=ExpectedResponse.ANSWER),
        )
    finally:
        await judge.aclose()

    assert requests == 3
    assert result.verdict == "pass"
    assert result.judge_model == "judge-model"
    assert result.rubric_version == "datasheet-answer-judge-v1"


@pytest.mark.parametrize("status,attempts", [(400, 1), (401, 1), (429, 3)])
async def test_judge_http_failure_preserves_status_actual_attempts_and_redacts_key(
    status, attempts
):
    calls = 0
    key = "private-test-credential"

    def handler(request):
        nonlocal calls
        calls += 1
        return httpx.Response(
            status, json={"error": {"message": "Unsupported parameter: temperature; " + key}}
        )

    case = GoldenCase.model_validate(
        {
            "id": 1,
            "difficulty": "easy",
            "data_source": "Generated",
            "datasheet_name": "manual",
            "document_page_count": 1,
            "document_id": "legacy:manual",
            "split": "test",
            "category": "parameter_lookup",
            "runnable": True,
            "question": "Value?",
            "gold_answer": "1 V",
            "expected_response": "answer",
            "evidence": [{"evidence_id": "ev", "type": "text", "section": "EC", "quote": "1 V"}],
            "source_review": {"status": "ai_verified", "notes": "controlled fixture"},
        }
    )
    judge = OpenAICompatibleJudge(
        base_url="https://judge.example/v1",
        api_key=key,
        model="judge",
        max_retries=2,
        retry_base_seconds=0,
        transport=httpx.MockTransport(handler),
    )
    try:
        with pytest.raises(RuntimeError) as failure:
            await judge.evaluate(case, AnswerPrediction(id=1, response=ExpectedResponse.ANSWER))
    finally:
        await judge.aclose()
    message = str(failure.value)
    assert calls == attempts
    assert f"after {attempts} attempt(s)" in message and f"http_status={status}" in message
    assert "http_error" in message and "json_error" not in message
    assert "temperature" in message and "[redacted]" in message and key not in message


async def test_judge_schema_retry_identifies_confidence_type_without_coercing_labels():
    requests = []

    def handler(request):
        requests.append(json.loads(request.content))
        raw = _result(1, "pass", 4).model_dump(mode="json")
        raw["confidence"] = "high" if len(requests) == 1 else 0.9
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(raw)}}]})

    case = GoldenCase.model_validate(
        {
            "id": 1,
            "difficulty": "easy",
            "data_source": "Generated",
            "datasheet_name": "manual",
            "document_page_count": 1,
            "document_id": "legacy:manual",
            "split": "test",
            "category": "parameter_lookup",
            "runnable": True,
            "question": "Value?",
            "gold_answer": "1 V",
            "expected_response": "answer",
            "evidence": [{"evidence_id": "ev", "type": "text", "section": "EC", "quote": "1 V"}],
            "source_review": {"status": "ai_verified", "notes": "controlled fixture"},
        }
    )
    judge = OpenAICompatibleJudge(
        base_url="https://judge.example/v1",
        api_key="test",
        model="judge",
        max_retries=1,
        retry_base_seconds=0,
        transport=httpx.MockTransport(handler),
    )
    try:
        result = await judge.evaluate(
            case, AnswerPrediction(id=1, response=ExpectedResponse.ANSWER)
        )
    finally:
        await judge.aclose()
    assert len(requests) == 2 and result.confidence == 0.9
    feedback = requests[1]["messages"][-1]["content"]
    assert "Validation details:" in feedback and '"confidence"' in feedback
    assert "float_parsing" in feedback and '"input"' not in feedback
    assert "JSON number" in requests[0]["messages"][0]["content"]
