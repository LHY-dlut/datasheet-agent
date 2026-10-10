from datetime import datetime, timezone

import pytest
from psycopg.errors import ForeignKeyViolation, UniqueViolation

from datasheet_agent.domain import Document, DocumentStatus
from datasheet_agent.ingestion.repository import DocumentRepository


def test_repository_persists_documents_jobs_and_recovery(tmp_path, database) -> None:
    repository = DocumentRepository(database)
    repository.initialize()
    now = datetime.now(timezone.utc)
    document = Document(
        document_id="doc-a",
        sha256="a" * 64,
        source_name="manual.pdf",
        source_path=tmp_path / "manual.pdf",
        source_type="application/pdf",
        page_count=2,
        created_at=now,
        updated_at=now,
    )

    created, is_new = repository.create_document(document)
    duplicate, duplicate_is_new = repository.create_document(document)
    repository.update_document("doc-a", status=DocumentStatus.PARSING)
    repository.save_job("doc-a", task_id="task-a", remote_status="processing", attempts=1)

    assert is_new is True
    assert duplicate_is_new is False
    assert created == duplicate
    assert repository.get_job("doc-a").task_id == "task-a"  # type: ignore[union-attr]
    assert [item.document_id for item in repository.list_recoverable()] == ["doc-a"]

    assert repository.create_alias("legacy:manual-a", "doc-a") is True
    alias = repository.get_document("legacy:manual-a")
    assert alias is not None and alias.document_id == "legacy:manual-a"
    assert alias.sha256 == document.sha256


def test_concurrent_uploads_create_one_document(tmp_path, database) -> None:
    from concurrent.futures import ThreadPoolExecutor

    repository = DocumentRepository(database)
    repository.initialize()
    now = datetime.now(timezone.utc)
    document = Document(
        document_id="doc-1",
        sha256="a" * 64,
        source_name="manual.pdf",
        source_path=tmp_path / "manual.pdf",
        source_type="application/pdf",
        created_at=now,
        updated_at=now,
    )
    with ThreadPoolExecutor(max_workers=8) as executor:
        results = list(executor.map(repository.create_document, [document] * 8))
    assert sum(created for _, created in results) == 1
    assert all(value.document_id == "doc-1" for value, _ in results)
    with pytest.raises(UniqueViolation):
        repository.create_document(document.model_copy(update={"sha256": "b" * 64}))
    assert repository.get_by_sha256("b" * 64) is None


def test_constraint_failure_rolls_back_and_connection_remains_usable(database) -> None:
    repository = DocumentRepository(database)
    repository.initialize()
    with pytest.raises(ForeignKeyViolation):
        repository.save_job("missing", task_id=None, remote_status=None, attempts=1)
    assert repository.get_job("missing") is None
    with pytest.raises(ForeignKeyViolation):
        repository.create_alias("alias", "missing")
    assert repository.get_document("alias") is None
