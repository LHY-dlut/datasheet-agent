import json

import httpx
import pytest
from pydantic import ValidationError

from datasheet_agent.config import Settings
from datasheet_agent.evaluation.judge import (
    OpenAICompatibleJudge,
    _last_json_object,
    aggregate_judgments,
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


@pytest.mark.parametrize("extra_body", [{}, {"thinking": {"type": "disabled"}}])
@pytest.mark.parametrize("modern_parameters", [False, True])
async def test_openai_judge_retries_rate_limit_and_validates_json(
    extra_body, modern_parameters, monkeypatch
) -> None:
    requests = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal requests
        requests += 1
        assert request.url.path == "/v1/chat/completions"
        body = json.loads(request.content)
        assert body["model"] == "judge-model"
        assert body["response_format"] == {"type": "json_object"}
        if modern_parameters:
            assert body["max_completion_tokens"] == 2048
            assert "max_tokens" not in body and "temperature" not in body
        else:
            assert body["max_tokens"] == 2048 and body["temperature"] == 0
            assert "max_completion_tokens" not in body
        for key, value in extra_body.items():
            assert body[key] == value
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
    client_type = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kwargs: client_type(**{**kwargs, "transport": httpx.MockTransport(handler)}),
    )
    judge = OpenAICompatibleJudge.from_settings(
        Settings(
            _env_file=None,
            llm_url="https://judge.example/v1",
            llm_api_key="test",
            judge_llm_model="judge-model",
            judge_llm_extra_body=extra_body,
            judge_llm_send_temperature=not modern_parameters,
            judge_llm_max_tokens_parameter=(
                "max_completion_tokens" if modern_parameters else "max_tokens"
            ),
        )
    )
    judge._retry_base_seconds = 0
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
