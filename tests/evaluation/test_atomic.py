from pathlib import Path

import pytest

from datasheet_agent.evaluation.atomic import (
    atomic_groups,
    derive_atomic_dataset,
    evaluate_atomic_retrieval,
    evidence_format,
    golden_sha256,
    load_atomic_dataset,
    validate_atomic_artifacts,
    validate_atomic_dataset,
    write_atomic_dataset,
)
from datasheet_agent.evaluation.models import (
    AtomicRetrievalDataset,
    ChunkRetrievalPrediction,
    DataSource,
    Difficulty,
    EvaluationSplit,
    EvidenceFormat,
    EvidenceMap,
    ExpectedResponse,
    GoldenCase,
    GoldenDataset,
    GoldenEvidence,
    QuestionCategory,
    RetrievalRequirement,
    RetrievalScope,
    ReviewStatus,
    SourceReview,
)


def _case(
    *,
    case_id: int,
    split: EvaluationSplit,
    evidence: list[GoldenEvidence],
    requirements: list[RetrievalRequirement],
    document_id: str,
    category: QuestionCategory = QuestionCategory.PARAMETER_LOOKUP,
) -> GoldenCase:
    """Build a GoldenCase that exercises evidence_format derivation."""
    return GoldenCase(
        id=case_id,
        difficulty=Difficulty.EASY,
        data_source=DataSource.GENERATED,
        datasheet_name=document_id.removeprefix("legacy:"),
        document_page_count=1,
        document_id=document_id,
        split=split,
        category=category,
        runnable=True,
        question=f"question {case_id}",
        gold_answer="yes",
        expected_response=ExpectedResponse.ANSWER,
        evidence=evidence,
        retrieval_requirements=requirements,
        source_review=SourceReview(status=ReviewStatus.HUMAN_VERIFIED, notes="checked"),
    )


def _requirement(
    requirement_id: str,
    evidence_ids: list[str],
    *,
    scope: RetrievalScope = RetrievalScope.LOCAL,
) -> RetrievalRequirement:
    return RetrievalRequirement(
        requirement_id=requirement_id,
        query=f"query {requirement_id}",
        required_evidence_ids=evidence_ids,
        scope=scope,
        review_status=ReviewStatus.HUMAN_VERIFIED,
    )


def _dataset(cases: list[GoldenCase] | None = None) -> GoldenDataset:
    return GoldenDataset(
        schema_version="1.3",
        metadata={},
        cases=cases
        or [
            _case(
                case_id=1,
                split=EvaluationSplit.TEST,
                document_id="legacy:manual",
                evidence=[
                    GoldenEvidence(evidence_id="ev-a", type="row", section="A", quote="a"),
                    GoldenEvidence(evidence_id="ev-b", type="row", section="B", quote="b"),
                ],
                requirements=[
                    _requirement("both", ["ev-a", "ev-b"], scope=RetrievalScope.EXHAUSTIVE),
                ],
            )
        ],
    )


def _map() -> EvidenceMap:
    return EvidenceMap.model_validate(
        {
            "schema_version": "1.0",
            "evidence": [
                {
                    "evidence_id": "ev-a",
                    "document_id": "legacy:manual",
                    "chunk_ids": ["chunk-a", "chunk-a2"],
                },
                {"evidence_id": "ev-b", "document_id": "legacy:manual", "chunk_ids": ["chunk-b"]},
                {
                    "evidence_id": "ev-c",
                    "document_id": "legacy:other",
                    "chunk_ids": ["chunk-c"],
                },
                {
                    "evidence_id": "ev-d",
                    "document_id": "legacy:other",
                    "chunk_ids": ["chunk-d"],
                },
                {
                    "evidence_id": "ev-c-row",
                    "document_id": "legacy:other",
                    "chunk_ids": ["chunk-c2"],
                },
                {
                    "evidence_id": "ev-e",
                    "document_id": "legacy:mixed",
                    "chunk_ids": ["chunk-e"],
                },
                {
                    "evidence_id": "ev-f",
                    "document_id": "legacy:mixed",
                    "chunk_ids": ["chunk-f"],
                },
            ],
        }
    )


def test_evidence_format_classifies_table_text_and_mixed_types() -> None:
    # All four declared table shapes must map to TABLE; everything else is TEXT.
    table_shapes = ["row", "table", "cell", "table_row"]
    for shape in table_shapes:
        assert evidence_format([shape]) is EvidenceFormat.TABLE

    # Non-table shapes (including the historically used ``table_cell``) are TEXT.
    text_shapes = ["paragraph", "heading", "footnote", "feature_bullet", "table_cell"]
    for shape in text_shapes:
        assert evidence_format([shape]) is EvidenceFormat.TEXT

    # Mixing a table shape with a non-table shape yields MIXED.
    assert evidence_format(["row", "paragraph"]) is EvidenceFormat.MIXED
    assert evidence_format(["table", "table_cell"]) is EvidenceFormat.MIXED

    # Whitespace and casing are normalized so authoring drift never relabels.
    assert evidence_format([" Row "]) is EvidenceFormat.TABLE
    assert evidence_format(["Paragraph"]) is EvidenceFormat.TEXT

    with pytest.raises(ValueError, match="without evidence"):
        evidence_format([])


def test_atomic_metrics_distinguish_evidence_success_and_chunk_recall() -> None:
    atomic = derive_atomic_dataset(_dataset(), "a" * 64)
    metrics = evaluate_atomic_retrieval(
        atomic,
        _map(),
        [ChunkRetrievalPrediction(id="1:both", ranked_chunk_ids=["chunk-a", "wrong"])],
    )

    assert metrics.evidence_hit_at_5 == 0.5
    assert metrics.requirement_success_at_5 == 0.0
    assert metrics.chunk_recall_at_5 == pytest.approx(1 / 3)
    assert metrics.mrr == 1.0


def test_atomic_dataset_derives_evidence_format_per_requirement() -> None:
    dataset = _dataset(
        cases=[
            _case(
                case_id=1,
                split=EvaluationSplit.TEST,
                document_id="legacy:manual",
                evidence=[
                    GoldenEvidence(evidence_id="ev-a", type="row", section="A", quote="a"),
                    GoldenEvidence(evidence_id="ev-b", type="row", section="B", quote="b"),
                ],
                requirements=[_requirement("both_rows", ["ev-a", "ev-b"])],
            ),
            _case(
                case_id=2,
                split=EvaluationSplit.TEST,
                document_id="legacy:other",
                evidence=[
                    GoldenEvidence(evidence_id="ev-c", type="paragraph", section="C", quote="c"),
                    GoldenEvidence(evidence_id="ev-d", type="heading", section="D", quote="d"),
                    GoldenEvidence(evidence_id="ev-c-row", type="row", section="C2", quote="c2"),
                ],
                requirements=[
                    _requirement("all_text", ["ev-c", "ev-d"]),
                    _requirement("mixed_pair", ["ev-c", "ev-c-row"]),
                ],
            ),
            _case(
                case_id=3,
                split=EvaluationSplit.TUNING,
                document_id="legacy:mixed",
                evidence=[
                    GoldenEvidence(evidence_id="ev-e", type="row", section="E", quote="e"),
                    GoldenEvidence(evidence_id="ev-f", type="paragraph", section="F", quote="f"),
                ],
                requirements=[_requirement("mixed_split", ["ev-e", "ev-f"])],
            ),
        ]
    )

    atomic = derive_atomic_dataset(dataset, "a" * 64)
    by_id = {item.id: item for item in atomic.cases}
    assert by_id["1:both_rows"].evidence_format is EvidenceFormat.TABLE
    assert by_id["2:all_text"].evidence_format is EvidenceFormat.TEXT
    assert by_id["2:mixed_pair"].evidence_format is EvidenceFormat.MIXED
    assert by_id["3:mixed_split"].evidence_format is EvidenceFormat.MIXED
    assert atomic.schema_version == "1.1"


def test_derive_keeps_human_verified_requirements_of_non_runnable_cases() -> None:
    # A case disabled for end-to-end answering may still carry retrieval
    # requirements that were explicitly human-verified; those survive into the
    # atomic benchmark even though ``runnable`` is False.  Only requirement
    # review status and the evidence mapping rules decide what is derived.
    dataset = GoldenDataset(
        schema_version="1.3",
        metadata={},
        cases=[
            _case(
                case_id=16,
                split=EvaluationSplit.TUNING,
                document_id="legacy:manual",
                evidence=[
                    GoldenEvidence(evidence_id="ev-a", type="row", section="A", quote="a"),
                ],
                requirements=[
                    _requirement("read_current", ["ev-a"]),
                    _requirement("supply_voltage", ["ev-a"]),
                ],
            ).model_copy(update={"runnable": False}),
        ],
    )
    atomic = derive_atomic_dataset(dataset, "a" * 64)
    assert {item.id for item in atomic.cases} == {"16:read_current", "16:supply_voltage"}


def test_derive_skips_disabled_case_without_reviewed_requirements() -> None:
    # A disabled case that declares no retrieval requirements produces nothing;
    # ``runnable`` is not consulted, so the requirement list alone decides.
    dataset = GoldenDataset(
        schema_version="1.3",
        metadata={},
        cases=[
            _case(
                case_id=17,
                split=EvaluationSplit.TEST,
                document_id="legacy:manual",
                evidence=[GoldenEvidence(evidence_id="ev-a", type="row", section="A", quote="a")],
                requirements=[],
            ).model_copy(update={"runnable": False}),
        ],
    )
    atomic = derive_atomic_dataset(dataset, "a" * 64)
    assert atomic.cases == []


def test_atomic_groups_split_by_category_scope_format_and_split() -> None:
    dataset = _dataset(
        cases=[
            _case(
                case_id=1,
                split=EvaluationSplit.TUNING,
                document_id="legacy:manual",
                evidence=[
                    GoldenEvidence(evidence_id="ev-a", type="row", section="A", quote="a"),
                    GoldenEvidence(evidence_id="ev-b", type="row", section="B", quote="b"),
                ],
                requirements=[_requirement("both_rows", ["ev-a", "ev-b"])],
            ),
            _case(
                case_id=2,
                split=EvaluationSplit.TEST,
                document_id="legacy:other",
                evidence=[
                    GoldenEvidence(evidence_id="ev-c", type="paragraph", section="C", quote="c"),
                    GoldenEvidence(evidence_id="ev-d", type="heading", section="D", quote="d"),
                ],
                requirements=[_requirement("all_text", ["ev-c", "ev-d"])],
            ),
            _case(
                case_id=3,
                split=EvaluationSplit.TEST,
                document_id="legacy:mixed",
                evidence=[
                    GoldenEvidence(evidence_id="ev-e", type="row", section="E", quote="e"),
                    GoldenEvidence(evidence_id="ev-f", type="paragraph", section="F", quote="f"),
                ],
                requirements=[
                    _requirement("mixed_pair", ["ev-e", "ev-f"], scope=RetrievalScope.EXHAUSTIVE)
                ],
            ),
        ]
    )
    atomic = derive_atomic_dataset(dataset, "a" * 64)
    predictions = [
        ChunkRetrievalPrediction(id="1:both_rows", ranked_chunk_ids=["chunk-a", "chunk-b"]),
        ChunkRetrievalPrediction(id="2:all_text", ranked_chunk_ids=["chunk-c", "chunk-d"]),
        ChunkRetrievalPrediction(id="3:mixed_pair", ranked_chunk_ids=["chunk-e", "chunk-f"]),
    ]

    groups = atomic_groups(atomic, _map(), predictions, None)

    # Both split partitions exist even when callers filter down to a single one.
    assert set(groups) == {
        "all",
        "category:parameter_lookup",
        "scope:local",
        "scope:exhaustive",
        "format:table",
        "format:text",
        "format:mixed",
        "split:tuning",
        "split:test",
    }
    assert groups["split:tuning"].evaluated_requirements == 1
    assert groups["split:test"].evaluated_requirements == 2
    assert groups["format:table"].evidence_hit_at_10 == 1.0
    assert groups["format:mixed"].evidence_hit_at_10 == 1.0
    assert groups["format:text"].evidence_hit_at_10 == 1.0
    # Filtering by a single split still emits both split:* keys for comparability.
    filtered = atomic_groups(atomic, _map(), predictions, EvaluationSplit.TEST)
    assert filtered["split:tuning"].evaluated_requirements == 0
    assert filtered["split:test"].evaluated_requirements == 2


def test_atomic_generation_is_deterministic_and_detects_drift(tmp_path: Path) -> None:
    golden_path = tmp_path / "golden.yaml"
    golden_path.write_text("schema_version: '1.3'\nmetadata: {}\ncases: []\n", encoding="utf-8")
    # The source hash intentionally follows bytes; caller uses a validated source dataset.
    atomic_path = tmp_path / "atomic.yaml"
    dataset = _dataset()
    write_atomic_dataset(dataset, golden_path, atomic_path)
    atomic = load_atomic_dataset(atomic_path)
    assert atomic.source_golden_sha256 == golden_sha256(golden_path)
    golden_path.write_text("changed", encoding="utf-8")
    with pytest.raises(ValueError, match="drifted"):
        validate_atomic_dataset(dataset, _map(), atomic, golden_path)


# ---------------------------------------------------------------------------
# Physical chunks validation. These tests build small synthetic datasheet
# trees under ``tmp_path`` so the validator can be exercised without touching
# the real ``dataset/datasheets`` corpus.
# ---------------------------------------------------------------------------


def _write_chunks(path: Path, *chunk_ids: str) -> str:
    """Write a minimal ``chunks.jsonl`` whose bytes match the returned sha256."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        for cid in chunk_ids:
            fh.write(f'{{"chunk_id": "{cid}", "document_id": "legacy:ds"}}\n')
    return golden_sha256(path)


def _atomic(document_id: str, evidence_ids: list[str]) -> AtomicRetrievalDataset:
    """Return a minimal atomic dataset that cites a single requirement."""
    case_id = 1
    requirement_id = "req"
    dataset = GoldenDataset(
        schema_version="1.3",
        metadata={},
        cases=[
            _case(
                case_id=case_id,
                split=EvaluationSplit.TEST,
                document_id=document_id,
                evidence=[
                    GoldenEvidence(evidence_id=eid, type="row", section="A", quote="a")
                    for eid in evidence_ids
                ],
                requirements=[_requirement(requirement_id, evidence_ids)],
            )
        ],
    )
    return derive_atomic_dataset(dataset, "a" * 64)


def _atomic_map(document_id: str, mapping: dict[str, list[str]]) -> EvidenceMap:
    """Build an evidence map with one document and the requested chunks."""
    return EvidenceMap.model_validate(
        {
            "schema_version": "1.0",
            "documents": {document_id: {"chunks_sha256": "placeholder"}},
            "evidence": [
                {"evidence_id": eid, "document_id": document_id, "chunk_ids": chunk_ids}
                for eid, chunk_ids in sorted(mapping.items())
            ],
        }
    )


def _stamp_hash(mapping: EvidenceMap, document_id: str, sha256: str) -> EvidenceMap:
    """Replace ``chunks_sha256`` on a single document so the helper accepts it."""
    documents = {key: dict(value) for key, value in mapping.documents.items()}
    documents[document_id]["chunks_sha256"] = sha256
    return mapping.model_copy(update={"documents": documents})


def _stamp_count(mapping: EvidenceMap, document_id: str, count: int) -> EvidenceMap:
    """Set ``chunk_count`` on a single document so the helper accepts it."""
    documents = {key: dict(value) for key, value in mapping.documents.items()}
    documents[document_id]["chunk_count"] = count
    return mapping.model_copy(update={"documents": documents})


def test_validate_atomic_artifacts_passes_on_matching_chunks_and_hash(tmp_path: Path) -> None:
    document_id = "legacy:ds"
    chunks_path = tmp_path / "ds" / "parse" / "chunks.jsonl"
    actual_hash = _write_chunks(chunks_path, "chunk-1", "chunk-2")
    atomic = _atomic(document_id, ["ev-a"])
    mapping = _stamp_hash(
        _atomic_map(document_id, {"ev-a": ["chunk-1", "chunk-2"]}),
        document_id,
        actual_hash,
    )
    mapping = _stamp_count(mapping, document_id, 2)
    validate_atomic_artifacts(atomic, mapping, tmp_path)


def test_validate_atomic_artifacts_fails_when_chunk_count_missing(tmp_path: Path) -> None:
    document_id = "legacy:ds"
    chunks_path = tmp_path / "ds" / "parse" / "chunks.jsonl"
    actual_hash = _write_chunks(chunks_path, "chunk-1")
    atomic = _atomic(document_id, ["ev-a"])
    # chunks_sha256 is present and correct but chunk_count is absent.
    mapping = _stamp_hash(_atomic_map(document_id, {"ev-a": ["chunk-1"]}), document_id, actual_hash)
    assert "chunk_count" not in mapping.documents[document_id]
    with pytest.raises(ValueError, match="missing chunk_count") as excinfo:
        validate_atomic_artifacts(atomic, mapping, tmp_path)
    assert document_id in str(excinfo.value)


def test_validate_atomic_artifacts_fails_when_chunk_count_drifts(tmp_path: Path) -> None:
    document_id = "legacy:ds"
    chunks_path = tmp_path / "ds" / "parse" / "chunks.jsonl"
    actual_hash = _write_chunks(chunks_path, "chunk-1", "chunk-2")
    atomic = _atomic(document_id, ["ev-a"])
    mapping = _stamp_count(
        _stamp_hash(
            _atomic_map(document_id, {"ev-a": ["chunk-1", "chunk-2"]}),
            document_id,
            actual_hash,
        ),
        document_id,
        5,
    )
    with pytest.raises(ValueError, match="chunk_count drifted") as excinfo:
        validate_atomic_artifacts(atomic, mapping, tmp_path)
    message = str(excinfo.value)
    assert document_id in message
    assert "recorded=5" in message
    assert "actual=2" in message


def test_validate_atomic_artifacts_fails_when_chunks_file_missing(tmp_path: Path) -> None:
    document_id = "legacy:missing"
    atomic = _atomic(document_id, ["ev-a"])
    mapping = _stamp_hash(
        _atomic_map(document_id, {"ev-a": ["chunk-1"]}),
        document_id,
        "a" * 64,
    )
    with pytest.raises(ValueError, match="no chunks.jsonl") as excinfo:
        validate_atomic_artifacts(atomic, mapping, tmp_path)
    assert document_id in str(excinfo.value)


def test_validate_atomic_artifacts_fails_when_required_chunk_missing(tmp_path: Path) -> None:
    document_id = "legacy:ds"
    chunks_path = tmp_path / "ds" / "parse" / "chunks.jsonl"
    actual_hash = _write_chunks(chunks_path, "chunk-1")
    atomic = _atomic(document_id, ["ev-a"])
    mapping = _stamp_hash(
        _atomic_map(document_id, {"ev-a": ["chunk-1", "chunk-missing"]}),
        document_id,
        actual_hash,
    )
    mapping = _stamp_count(mapping, document_id, 1)
    with pytest.raises(ValueError) as excinfo:
        validate_atomic_artifacts(atomic, mapping, tmp_path)
    message = str(excinfo.value)
    assert "ev-a" in message
    assert document_id in message
    assert "chunk-missing" in message


def test_validate_atomic_artifacts_fails_when_chunks_sha256_missing(tmp_path: Path) -> None:
    document_id = "legacy:ds"
    chunks_path = tmp_path / "ds" / "parse" / "chunks.jsonl"
    _write_chunks(chunks_path, "chunk-1")
    atomic = _atomic(document_id, ["ev-a"])
    mapping = _atomic_map(document_id, {"ev-a": ["chunk-1"]})
    documents = {
        key: {k: v for k, v in value.items() if k != "chunks_sha256"}
        for key, value in mapping.documents.items()
    }
    mapping = mapping.model_copy(update={"documents": documents})
    assert "chunks_sha256" not in mapping.documents[document_id]
    with pytest.raises(ValueError, match="missing chunks_sha256"):
        validate_atomic_artifacts(atomic, mapping, tmp_path)


def test_validate_atomic_artifacts_fails_when_hash_drifts(tmp_path: Path) -> None:
    document_id = "legacy:ds"
    chunks_path = tmp_path / "ds" / "parse" / "chunks.jsonl"
    actual_hash = _write_chunks(chunks_path, "chunk-1")
    atomic = _atomic(document_id, ["ev-a"])
    mapping = _stamp_hash(
        _atomic_map(document_id, {"ev-a": ["chunk-1"]}),
        document_id,
        "0" * 64,
    )
    with pytest.raises(ValueError, match="drifted") as excinfo:
        validate_atomic_artifacts(atomic, mapping, tmp_path)
    message = str(excinfo.value)
    assert actual_hash in message
    assert "0" * 64 in message


def test_validate_atomic_artifacts_ignores_unrelated_legacy_mappings(tmp_path: Path) -> None:
    """A stale mapping for a document no atomic sample references must not block the build."""
    referenced = "legacy:referenced"
    stale = "legacy:stale"
    chunks_path = tmp_path / "referenced" / "parse" / "chunks.jsonl"
    actual_hash = _write_chunks(chunks_path, "chunk-1")
    atomic = _atomic(referenced, ["ev-a"])
    base = _atomic_map(referenced, {"ev-a": ["chunk-1"]})
    documents = {key: dict(value) for key, value in base.documents.items()}
    documents[referenced]["chunks_sha256"] = actual_hash
    documents[referenced]["chunk_count"] = 1
    # The stale document has no chunks.jsonl on disk and no recorded hash; if
    # the helper walked it, it would raise. The legacy mapping references a
    # chunk id that the file does not contain, which would also raise.
    documents[stale] = {}
    mapping = base.model_copy(
        update={
            "documents": documents,
            "evidence": [
                *base.evidence,
                EvidenceMap.model_validate(
                    {
                        "schema_version": "1.0",
                        "evidence": [
                            {
                                "evidence_id": "ev-stale",
                                "document_id": stale,
                                "chunk_ids": ["chunk-ghost"],
                            }
                        ],
                    }
                ).evidence[0],
            ],
        }
    )
    validate_atomic_artifacts(atomic, mapping, tmp_path)


def test_validate_atomic_artifacts_ignores_unreferenced_historical_mapping_with_missing_chunks(
    tmp_path: Path,
) -> None:
    """Same atomic document with an unreferenced historical mapping pointing at ghost
    chunk ids must not block; a referenced mapping that is absent must still fail."""
    document_id = "legacy:ds"
    chunks_path = tmp_path / "ds" / "parse" / "chunks.jsonl"
    actual_hash = _write_chunks(chunks_path, "chunk-1")
    atomic = _atomic(document_id, ["ev-a"])
    base = _atomic_map(document_id, {"ev-a": ["chunk-1"]})
    documents = {key: dict(value) for key, value in base.documents.items()}
    documents[document_id]["chunks_sha256"] = actual_hash
    documents[document_id]["chunk_count"] = 1
    mapping_with_history = EvidenceMap.model_validate(
        {
            "schema_version": "1.0",
            "documents": documents,
            "evidence": [
                {
                    "evidence_id": "ev-a",
                    "document_id": document_id,
                    "chunk_ids": ["chunk-1"],
                },
                {
                    "evidence_id": "ev-legacy",
                    "document_id": document_id,
                    "chunk_ids": ["chunk-ghost"],
                },
            ],
        }
    )
    # ``ev-legacy`` is not in atomic.cases[*].required_evidence_ids, so the
    # ghost chunk id it points at must not be enforced.
    validate_atomic_artifacts(atomic, mapping_with_history, tmp_path)

    # Removing the referenced ``ev-a`` mapping should re-introduce a failure:
    # the atomic benchmark still requires ``ev-a`` and the validator must
    # catch the missing mapping.
    mapping_without_referenced = EvidenceMap.model_validate(
        {
            "schema_version": "1.0",
            "documents": documents,
            "evidence": [
                {
                    "evidence_id": "ev-legacy",
                    "document_id": document_id,
                    "chunk_ids": ["chunk-ghost"],
                },
            ],
        }
    )
    with pytest.raises(ValueError, match="missing_mapping") as excinfo:
        validate_atomic_artifacts(atomic, mapping_without_referenced, tmp_path)
    message = str(excinfo.value)
    assert "ev-a" in message
    assert document_id in message
