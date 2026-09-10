from datetime import datetime, timezone
from pathlib import Path

import pytest

from datasheet_agent.domain import Chunk, Document, DocumentStatus, ElementType
from datasheet_agent.evaluation.mapping import build_reviewed_evidence_map
from datasheet_agent.evaluation.models import (
    DataSource,
    Difficulty,
    EvaluationSplit,
    ExpectedResponse,
    GoldenCase,
    GoldenDataset,
    GoldenEvidence,
    QuestionCategory,
    ReviewStatus,
    SourceReview,
)
from datasheet_agent.ingestion.repository import DocumentRepository


def _fixture(tmp_path: Path) -> tuple[GoldenDataset, DocumentRepository]:
    chunks_path = tmp_path / "chunks.jsonl"
    chunk = Chunk(
        chunk_id="chunk-a",
        document_id="legacy:manual",
        element_type=ElementType.PARAGRAPH,
        text="value",
        retrieval_text="value",
    )
    chunks_path.write_text(chunk.model_dump_json() + "\n", encoding="utf-8")
    now = datetime.now(timezone.utc)
    repository = DocumentRepository(tmp_path / "metadata.sqlite3")
    repository.initialize()
    repository.create_document(
        Document(
            document_id="legacy:manual",
            sha256="a" * 64,
            source_name="manual.pdf",
            source_path=tmp_path / "manual.pdf",
            source_type="pdf",
            status=DocumentStatus.READY,
            chunks_path=chunks_path,
            chunk_count=1,
            is_legacy=True,
            created_at=now,
            updated_at=now,
        )
    )
    dataset = GoldenDataset(
        schema_version="1.2",
        metadata={},
        cases=[
            GoldenCase(
                id=1,
                difficulty=Difficulty.EASY,
                data_source=DataSource.GENERATED,
                datasheet_name="manual",
                document_page_count=1,
                document_id="legacy:manual",
                split=EvaluationSplit.TEST,
                category=QuestionCategory.PARAMETER_LOOKUP,
                runnable=True,
                question="value?",
                gold_answer="value",
                expected_response=ExpectedResponse.ANSWER,
                evidence=[
                    GoldenEvidence(
                        evidence_id="ev-a", type="paragraph", section="A", quote="value"
                    )
                ],
                source_review=SourceReview(status=ReviewStatus.AI_VERIFIED, notes="checked"),
            )
        ],
    )
    return dataset, repository


def test_reviewed_map_is_bound_to_current_chunks(tmp_path: Path) -> None:
    dataset, repository = _fixture(tmp_path)
    result = build_reviewed_evidence_map(
        dataset,
        repository,
        {"reviewer": "test", "status": "ai_verified", "decisions": {"ev-a": ["chunk-a"]}},
    )

    assert result.evidence[0].chunk_ids == ["chunk-a"]
    assert result.documents["legacy:manual"]["chunk_count"] == 1


def test_reviewed_map_rejects_unknown_chunks(tmp_path: Path) -> None:
    dataset, repository = _fixture(tmp_path)
    with pytest.raises(ValueError, match="unknown chunks"):
        build_reviewed_evidence_map(
            dataset,
            repository,
            {"decisions": {"ev-a": ["chunk-missing"]}},
        )
