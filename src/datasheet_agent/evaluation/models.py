from enum import Enum
from typing import Any, Literal

from pydantic import Field, field_validator, model_validator

from datasheet_agent.domain.models import StrictModel
from datasheet_agent.retrieval import RetrievalMode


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


class RetrievalScope(str, Enum):
    """How broadly a future agent must inspect the source after retrieval."""

    LOCAL = "local"
    EXHAUSTIVE = "exhaustive"


class EvidenceFormat(str, Enum):
    """Deterministic view over the golden evidence types of one requirement.

    ``table``/``text`` mean every referenced evidence anchor is that shape;
    ``mixed`` means the requirement spans both.  Derived from evidence ``type``
    values, never guessed from the query text.
    """

    TABLE = "table"
    TEXT = "text"
    MIXED = "mixed"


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


class RetrievalRequirement(StrictModel):
    """One human-authored, atomic evidence need derived from a golden case."""

    requirement_id: str = Field(min_length=1, pattern=r"^[a-z][a-z0-9_]*$")
    query: str = Field(min_length=1)
    required_evidence_ids: list[str] = Field(min_length=1)
    scope: RetrievalScope = RetrievalScope.LOCAL
    review_status: ReviewStatus

    @field_validator("required_evidence_ids")
    @classmethod
    def reject_duplicate_evidence_ids(cls, value: list[str]) -> list[str]:
        if len(value) != len(set(value)):
            raise ValueError("required_evidence_ids must be unique")
        return value


class GoldenCase(StrictModel):
    id: int = Field(ge=1)
    difficulty: Difficulty
    data_source: DataSource
    datasheet_name: str = Field(min_length=1)
    material_code: str | None = Field(
        default=None,
        description="SRM 物料代码；来自评测导出表，无法对应时为空",
    )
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
    retrieval_requirements: list[RetrievalRequirement] = Field(default_factory=list)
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
        evidence_ids = {item.evidence_id for item in self.evidence}
        requirement_ids = [item.requirement_id for item in self.retrieval_requirements]
        if len(requirement_ids) != len(set(requirement_ids)):
            raise ValueError("retrieval requirement IDs must be unique within a case")
        for requirement in self.retrieval_requirements:
            unknown = set(requirement.required_evidence_ids).difference(evidence_ids)
            if unknown:
                raise ValueError(
                    "retrieval requirement references unknown evidence: "
                    + ", ".join(sorted(unknown))
                )
        return self


class GoldenDataset(StrictModel):
    schema_version: Literal["1.3"]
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

    id: int | str
    ranked_chunk_ids: list[str] = Field(default_factory=list)


class AtomicRetrievalCase(StrictModel):
    """Deterministically derived unit used to tune retrieval, not answer generation."""

    id: str = Field(min_length=3)
    case_id: int = Field(ge=1)
    requirement_id: str = Field(min_length=1)
    document_id: str = Field(min_length=1)
    split: EvaluationSplit
    category: QuestionCategory
    scope: RetrievalScope
    evidence_format: EvidenceFormat
    query: str = Field(min_length=1)
    required_evidence_ids: list[str] = Field(min_length=1)


class AtomicRetrievalDataset(StrictModel):
    schema_version: Literal["1.1"]
    source_golden_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    cases: list[AtomicRetrievalCase] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_atomic_ids(self) -> "AtomicRetrievalDataset":
        ids = [item.id for item in self.cases]
        if len(ids) != len(set(ids)):
            raise ValueError("atomic retrieval sample IDs must be unique")
        for item in self.cases:
            if item.id != f"{item.case_id}:{item.requirement_id}":
                raise ValueError("atomic sample ID must be <case_id>:<requirement_id>")
        return self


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
    evidence_hit_at_20: float = Field(default=0, ge=0, le=1)
    recall_at_5: float = Field(ge=0, le=1)
    recall_at_10: float = Field(ge=0, le=1)
    recall_at_20: float = Field(ge=0, le=1)
    mrr: float = Field(ge=0, le=1)
    ndcg_at_10: float = Field(ge=0, le=1)


class AtomicRetrievalMetrics(StrictModel):
    evaluated_requirements: int = Field(ge=0)
    evidence_hit_at_5: float = Field(default=0, ge=0, le=1)
    evidence_hit_at_10: float = Field(default=0, ge=0, le=1)
    evidence_hit_at_20: float = Field(default=0, ge=0, le=1)
    requirement_success_at_5: float = Field(default=0, ge=0, le=1)
    requirement_success_at_10: float = Field(default=0, ge=0, le=1)
    requirement_success_at_20: float = Field(default=0, ge=0, le=1)
    chunk_recall_at_5: float = Field(default=0, ge=0, le=1)
    chunk_recall_at_10: float = Field(default=0, ge=0, le=1)
    chunk_recall_at_20: float = Field(default=0, ge=0, le=1)
    mrr: float = Field(default=0, ge=0, le=1)
    ndcg_at_10: float = Field(default=0, ge=0, le=1)


class AtomicCaseOutcome(StrictModel):
    """One case × stage outcome derived from the actual ranked candidates.

    The view is intentionally narrow — three signals operators need to audit
    a rerank change without re-deriving anything from raw candidates:

    * ``evidence_hit_at_10`` — fraction of required evidence mappings whose
      chunks appear in the (deduplicated) top-10.
    * ``requirement_success_at_10`` — whether *every* required evidence
      mapping is covered by the top-10.
    * ``first_relevant_rank`` — 1-based rank of the first relevant chunk,
      or ``None`` when the top-10 misses every mapping. The field stays a
      rank, not a boolean, so it composes with MRR/nDCG and makes rank
      changes greppable in the per-case table.
    """

    case_id: str = Field(min_length=3)
    stage: str = Field(min_length=1)
    evidence_hit_at_10: float = Field(ge=0, le=1)
    requirement_success_at_10: float = Field(ge=0, le=1)
    first_relevant_rank: int | None = Field(default=None, ge=1)
    # When a stage never produced candidates (raw retrieval raised or rerank
    # was skipped after a raw failure) the boolean reflects the real result
    # and the rank stays ``None`` so it sorts to the bottom of any audit.
    empty: bool = False


class AtomicRerankComparison(StrictModel):
    """Per-case raw → rerank delta; ``unchanged`` covers both equal metrics
    and cases where both stages failed and stayed on the same empty footing.

    Classification rules (in order, first match wins):

    1. ``requirement_success@10`` flipped up → ``improved``;
    2. ``requirement_success@10`` flipped down → ``regressed``;
    3. ``evidence_hit@10`` flipped up → ``improved``;
    4. ``evidence_hit@10`` flipped down → ``regressed``;
    5. ``first_relevant_rank`` shrank → ``improved``;
    6. ``first_relevant_rank`` grew → ``regressed``;
    7. otherwise → ``unchanged``.
    """

    case_id: str = Field(min_length=3)
    mode: str = Field(min_length=1)
    classification: Literal["improved", "regressed", "unchanged"]
    raw: AtomicCaseOutcome
    rerank: AtomicCaseOutcome


class RetrievalExperimentConfig(StrictModel):
    """Auditable snapshot of the retrieval configuration an online run used.

    Values MUST be read back from the evaluated service's resolved settings (or
    an operator-pinned run block) — never inferred from the experiment label.
    Single-channel runs keep the requested weights for the record but mark them
    as ignored because weighted RRF only applies to hybrid fusion.  Secrets are
    never part of this structure.  ``elasticsearch_index_name``/``alias`` pin
    the physical corpus every mode of the run queried, so results stay
    attributable even when the operator never passes ``--index-version``.
    """

    label: str = Field(min_length=1)
    modes: list[RetrievalMode] = Field(min_length=1)
    weights_status: Literal["applied", "ignored_single_channel"]
    requested_bm25_rrf_weight: float | None = Field(default=None, gt=0)
    requested_vector_rrf_weight: float | None = Field(default=None, gt=0)
    effective_bm25_rrf_weight: float | None = Field(default=None, gt=0)
    effective_vector_rrf_weight: float | None = Field(default=None, gt=0)
    bm25_top_k: int = Field(ge=1)
    vector_top_k: int = Field(ge=1)
    num_candidates: int = Field(ge=1)
    rrf_window: int = Field(ge=1)
    rrf_rank_constant: int = Field(ge=1)
    rerank_top_n: int = Field(ge=1)
    rerank_raw_rank_weight: float = Field(ge=0, le=1)
    elasticsearch_index_name: str = Field(min_length=1)
    elasticsearch_index_alias: str = Field(min_length=1)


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
