from enum import Enum
from typing import Any, Literal

from pydantic import Field, field_validator, model_validator

from datasheet_agent.domain.models import StrictModel


class EvaluationSplit(str, Enum):
    TUNING = "tuning"
    TEST = "test"


class QuestionCategory(str, Enum):
    PARAMETER_LOOKUP = "parameter_lookup"
    CONDITION_LOOKUP = "condition_lookup"
    PINOUT = "pinout"
    DEVICE_TYPE = "device_type"
    CALCULATION = "calculation"
    REFUSAL = "refusal"


class Difficulty(str, Enum):
    EASY = "easy"
    MEDIUM = "medium"
    HARD = "hard"


class DataSource(str, Enum):
    GENERATED = "Generated"
    TRAJECTORY = "Trajectory"


class ExpectedResponse(str, Enum):
    ANSWER = "answer"
    REFUSE = "refuse"


class ReviewStatus(str, Enum):
    AI_VERIFIED = "ai_verified"
    HUMAN_VERIFIED = "human_verified"
    BLOCKED = "blocked"


class GoldenScalarValue(StrictModel):
    qualifier: str = Field(min_length=1)
    value: str = Field(min_length=1)
    unit: str = ""


class GoldenValueGroup(StrictModel):
    name: str = Field(min_length=1)
    conditions: str = ""
    values: list[GoldenScalarValue] = Field(default_factory=list)


class DerivationInput(StrictModel):
    name: str = Field(min_length=1)
    value: str = Field(min_length=1)
    unit: str = ""


class Derivation(StrictModel):
    formula: str = Field(min_length=1)
    inputs: list[DerivationInput] = Field(default_factory=list)
    result: str = Field(min_length=1)


class GoldenEvidence(StrictModel):
    evidence_id: str = Field(min_length=1)
    page: int | None = Field(default=None, ge=1)
    type: str = Field(min_length=1)
    section: str = Field(min_length=1)
    quote: str = Field(min_length=1)


class SourceReview(StrictModel):
    status: ReviewStatus
    notes: str = Field(min_length=1)


class GoldenCase(StrictModel):
    id: int = Field(ge=1)
    difficulty: Difficulty
    data_source: DataSource
    datasheet_name: str = Field(min_length=1)
    document_page_count: int | None = Field(ge=1)
    document_id: str = Field(min_length=1)
    split: EvaluationSplit
    category: QuestionCategory
    runnable: bool
    question: str = Field(min_length=1)
    gold_answer: str = Field(min_length=1)
    expected_response: ExpectedResponse
    answer_values: list[GoldenValueGroup] = Field(default_factory=list)
    derivation: Derivation | None = None
    evidence: list[GoldenEvidence] = Field(default_factory=list)
    source_review: SourceReview

    @model_validator(mode="after")
    def validate_review_state(self) -> "GoldenCase":
        if self.document_id != f"legacy:{self.datasheet_name}":
            raise ValueError("legacy document_id must be derived from datasheet_name")
        if self.runnable and self.source_review.status is ReviewStatus.BLOCKED:
            raise ValueError("runnable cases must be verified")
        if self.runnable and not self.evidence:
            raise ValueError("runnable cases require evidence")
        if self.source_review.status is ReviewStatus.BLOCKED and self.runnable:
            raise ValueError("blocked cases cannot be runnable")
        if self.category is QuestionCategory.CALCULATION and self.runnable and not self.derivation:
            raise ValueError("runnable calculation cases require derivation")
        return self


class GoldenDataset(StrictModel):
    schema_version: Literal["1.2"]
    metadata: dict[str, Any]
    cases: list[GoldenCase] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_dataset(self) -> "GoldenDataset":
        ids = [case.id for case in self.cases]
        if len(ids) != len(set(ids)):
            raise ValueError("golden case IDs must be unique")
        document_splits: dict[str, set[EvaluationSplit]] = {}
        for case in self.cases:
            document_splits.setdefault(case.document_id, set()).add(case.split)
        if any(len(splits) > 1 for splits in document_splits.values()):
            raise ValueError("one document cannot appear in multiple splits")
        return self


class RetrievalPrediction(StrictModel):
    id: int = Field(ge=1)
    ranked_evidence_ids: list[str] = Field(default_factory=list)


class ChunkRetrievalPrediction(StrictModel):
    """A retrieval prediction expressed in the stable, indexed chunk namespace."""

    id: int = Field(ge=1)
    ranked_chunk_ids: list[str] = Field(default_factory=list)


class EvidenceMapping(StrictModel):
    """Maps one human-authored evidence anchor to one or more normalized chunks."""

    evidence_id: str = Field(min_length=1)
    document_id: str = Field(min_length=1)
    chunk_ids: list[str] = Field(min_length=1)
    status: Literal["ai_verified", "human_verified"] = "ai_verified"
    method: str = "manual"
    score: float | None = Field(default=None, ge=0, le=1)
    candidate_chunk_ids: list[str] = Field(default_factory=list)
    quote_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    reviewer: str | None = None
    notes: str | None = None


class EvidenceMap(StrictModel):
    """Versioned sidecar that leaves the human-reviewed golden YAML immutable."""

    schema_version: Literal["1.0"]
    documents: dict[str, dict[str, Any]] = Field(default_factory=dict)
    evidence: list[EvidenceMapping] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def coerce_keyed_evidence(cls, value: Any) -> Any:
        """Accept either a list or an evidence_id-keyed YAML mapping."""
        if not isinstance(value, dict) or not isinstance(value.get("evidence"), dict):
            return value
        entries: list[dict[str, Any]] = []
        for evidence_id, entry in value["evidence"].items():
            if not isinstance(entry, dict):
                continue
            entries.append({"evidence_id": evidence_id, **entry})
        return {**value, "evidence": entries}

    @model_validator(mode="after")
    def validate_unique_evidence(self) -> "EvidenceMap":
        evidence_ids = [item.evidence_id for item in self.evidence]
        if len(evidence_ids) != len(set(evidence_ids)):
            raise ValueError("evidence mapping IDs must be unique")
        return self


class AnswerPrediction(StrictModel):
    id: int = Field(ge=1)
    response: ExpectedResponse
    answer_values: list[GoldenValueGroup] = Field(default_factory=list)
    cited_evidence_ids: list[str] = Field(default_factory=list)


class RetrievalMetrics(StrictModel):
    evaluated_cases: int = Field(ge=0)
    evidence_hit_at_5: float = Field(default=0, ge=0, le=1)
    evidence_hit_at_10: float = Field(default=0, ge=0, le=1)
    evidence_hit_at_50: float = Field(default=0, ge=0, le=1)
    recall_at_5: float = Field(ge=0, le=1)
    recall_at_10: float = Field(ge=0, le=1)
    recall_at_50: float = Field(ge=0, le=1)
    mrr: float = Field(ge=0, le=1)
    ndcg_at_10: float = Field(ge=0, le=1)


class AnswerMetrics(StrictModel):
    evaluated_cases: int = Field(ge=0)
    expected_answer_cases: int = Field(ge=0)
    response_accuracy: float = Field(ge=0, le=1)
    numeric_accuracy: float = Field(ge=0, le=1)
    unit_accuracy: float = Field(ge=0, le=1)
    qualifier_accuracy: float = Field(ge=0, le=1)
    condition_completeness: float = Field(ge=0, le=1)
    citation_precision: float = Field(ge=0, le=1)


class JudgeDimension(StrictModel):
    """One auditable LLM-judge dimension on a 0-4 ordinal scale."""

    score: int = Field(ge=0, le=4)
    reason: str = Field(min_length=1, max_length=500)


class JudgeResult(StrictModel):
    case_id: int = Field(ge=1)
    verdict: Literal["pass", "partial", "fail"]
    response_correct: bool
    semantic_correctness: JudgeDimension
    numeric_correctness: JudgeDimension | None = None
    unit_correctness: JudgeDimension | None = None
    qualifier_correctness: JudgeDimension | None = None
    condition_completeness: JudgeDimension | None = None
    citation_groundedness: JudgeDimension
    errors: list[str] = Field(default_factory=list)
    rationale: str = Field(min_length=1, max_length=1000)
    confidence: float = Field(ge=0, le=1)
    judge_model: str = Field(min_length=1)
    rubric_version: str = Field(min_length=1)

    @field_validator("response_correct", mode="before")
    @classmethod
    def coerce_scored_response_correctness(cls, value: Any) -> Any:
        if isinstance(value, dict) and isinstance(value.get("score"), (int, float)):
            return value["score"] >= 3
        return value

    @model_validator(mode="after")
    def validate_verdict_consistency(self) -> "JudgeResult":
        applicable = [
            self.semantic_correctness,
            self.numeric_correctness,
            self.unit_correctness,
            self.qualifier_correctness,
            self.condition_completeness,
            self.citation_groundedness,
        ]
        if not self.response_correct and self.verdict != "fail":
            raise ValueError("an incorrect response behavior requires a fail verdict")
        if self.verdict == "pass" and any(
            dimension.score < 3 for dimension in applicable if dimension is not None
        ):
            raise ValueError("a pass verdict requires every applicable dimension to score >= 3")
        return self


class JudgeMetrics(StrictModel):
    judge_attempted_cases: int = Field(ge=0)
    evaluated_cases: int = Field(ge=0)
    judge_failed_cases: int = Field(ge=0)
    passed_cases: int = Field(ge=0)
    partial_cases: int = Field(ge=0)
    failed_cases: int = Field(ge=0)
    completion_rate: float = Field(ge=0, le=1)
    pass_rate: float = Field(ge=0, le=1)
    response_accuracy: float = Field(ge=0, le=1)
    semantic_correctness: float = Field(ge=0, le=1)
    numeric_correctness: float | None = Field(default=None, ge=0, le=1)
    unit_correctness: float | None = Field(default=None, ge=0, le=1)
    qualifier_correctness: float | None = Field(default=None, ge=0, le=1)
    condition_completeness: float | None = Field(default=None, ge=0, le=1)
    citation_groundedness: float = Field(ge=0, le=1)
