from datetime import datetime, timezone

from datasheet_agent.domain import Document, DocumentStatus
from datasheet_agent.ingestion.repository import DocumentRepository


def test_repository_persists_documents_jobs_and_recovery(tmp_path) -> None:
    repository = DocumentRepository(tmp_path / "metadata.sqlite3")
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
