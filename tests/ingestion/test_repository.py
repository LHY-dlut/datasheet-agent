from datetime import datetime, timedelta, timezone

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


def test_component_code_migration_and_idempotent_binding(tmp_path, database) -> None:
    from datasheet_agent.errors import AppError, ErrorCode

    repository = DocumentRepository(database)
    repository.initialize()
    now = datetime.now(timezone.utc)
    document = Document(
        document_id="doc-owner",
        sha256="c" * 64,
        source_name="manual.pdf",
        source_path=tmp_path / "manual.pdf",
        source_type="application/pdf",
        created_at=now,
        updated_at=now,
    )
    repository.create_document(document)
    # Recreate the pre-feature schema while retaining a historical document.
    with database.connection() as connection:
        connection.execute("ALTER TABLE documents DROP COLUMN component_code")
    repository.initialize()
    repository.initialize()
    assert repository.get_document(document.document_id).component_code is None
    bound = repository.bind_component_code(document.document_id, "002010300023")
    assert bound.component_code == "002010300023"
    assert repository.bind_component_code(document.document_id, "002010300023") == bound
    with pytest.raises(AppError) as caught:
        repository.bind_component_code(document.document_id, "002010300024")
    assert caught.value.code is ErrorCode.DOCUMENT_COMPONENT_CONFLICT
    assert caught.value.status_code == 409
    assert caught.value.details == {
        "document_id": document.document_id,
        "existing_component_code": "002010300023",
        "requested_component_code": "002010300024",
    }
    assert repository.get_by_sha256(document.sha256) == bound
    # Multiple documents may share the same company component code.
    other, _ = repository.create_document(
        document.model_copy(
            update={
                "document_id": "doc-other",
                "sha256": "d" * 64,
                "component_code": bound.component_code,
            }
        )
    )
    assert repository.get_document(other.document_id).component_code == bound.component_code


@pytest.mark.parametrize("different_codes", [False, True])
def test_concurrent_component_bindings_cannot_overwrite(tmp_path, database, different_codes):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from datasheet_agent.errors import AppError

    repository = DocumentRepository(database)
    repository.initialize()
    now = datetime.now(timezone.utc)
    repository.create_document(
        Document(
            document_id="doc-owner",
            sha256="c" * 64,
            source_name="manual.pdf",
            source_path=tmp_path / "manual.pdf",
            source_type="application/pdf",
            created_at=now,
            updated_at=now,
        )
    )
    barrier = Barrier(2)

    def bind(code):
        barrier.wait(timeout=5)
        try:
            return repository.bind_component_code("doc-owner", code)
        except AppError as exc:
            return exc

    codes = ["002010300023", "002010300024" if different_codes else "002010300023"]
    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(bind, codes))
    errors = [result for result in results if isinstance(result, AppError)]
    assert len(errors) == int(different_codes)
    winners = [result for result in results if isinstance(result, Document)]
    stored = repository.get_document("doc-owner")
    assert all(result.component_code == stored.component_code for result in winners)
    if errors:
        assert errors[0].details["existing_component_code"] == stored.component_code


def test_srm_sources_migration_defaults_existing_documents_to_empty_list(tmp_path, database):
    repository = DocumentRepository(database)
    repository.initialize()
    now = datetime.now(timezone.utc)
    document = Document(
        document_id="doc-old",
        sha256="e" * 64,
        source_name="manual.pdf",
        source_path=tmp_path / "manual.pdf",
        source_type="application/pdf",
        created_at=now,
        updated_at=now,
    )
    repository.create_document(document)
    with database.connection() as connection:
        connection.execute("ALTER TABLE documents DROP COLUMN srm_sources")
    repository.initialize()
    repository.initialize()
    assert repository.get_document(document.document_id).srm_sources == []
    with database.connection() as connection:
        row = connection.execute(
            "SELECT pg_typeof(srm_sources)::text AS storage_type FROM documents"
        ).fetchone()
    assert row["storage_type"] == "jsonb"


def test_srm_sources_merge_concurrently_and_refresh_without_duplicates(
    tmp_path, database, srm_source
):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    repository = DocumentRepository(database)
    repository.initialize()
    now = datetime.now(timezone.utc)
    document = Document(
        document_id="doc-sources",
        sha256="f" * 64,
        component_code=srm_source.item_no,
        source_name="manual.pdf",
        source_path=tmp_path / "manual.pdf",
        source_type="application/pdf",
        srm_sources=[srm_source],
        created_at=now,
        updated_at=now,
    )
    repository.create_document(document)
    assert repository.get_document(document.document_id).srm_sources == [srm_source]
    barrier = Barrier(4)

    def merge(index):
        source = srm_source.model_copy(update={"supplier_record_id": f"supplier-{index}"})
        barrier.wait(timeout=5)
        repository.bind_component_code(
            document.document_id, srm_source.item_no, srm_sources=[source]
        )

    with ThreadPoolExecutor(max_workers=4) as executor:
        list(executor.map(merge, range(4)))
    sources = repository.get_document(document.document_id).srm_sources
    assert {source.supplier_record_id for source in sources} == {
        srm_source.supplier_record_id,
        "supplier-0",
        "supplier-1",
        "supplier-2",
        "supplier-3",
    }

    fresh = srm_source.model_copy(
        update={"material_status": "QX", "fetched_at": srm_source.fetched_at + timedelta(seconds=1)}
    )
    repository.bind_component_code(document.document_id, srm_source.item_no, srm_sources=[fresh])
    # A delayed old query and a repeated upload must not overwrite the newer snapshot.
    repository.bind_component_code(
        document.document_id, srm_source.item_no, srm_sources=[srm_source, fresh]
    )
    stored = DocumentRepository(database).get_document(document.document_id)
    assert len(stored.srm_sources) == 5
    assert stored.srm_sources[0] == fresh
