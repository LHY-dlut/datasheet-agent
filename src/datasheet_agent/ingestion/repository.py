import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from datasheet_agent.domain import Document, DocumentStatus


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class IngestionJob:
    document_id: str
    task_id: str | None
    remote_status: str | None
    attempts: int
    error: str | None
    created_at: datetime
    updated_at: datetime


class DocumentRepository:
    """Small SQLite repository with one connection per operation."""

    def __init__(self, database_path: Path) -> None:
        self.database_path = database_path

    def initialize(self) -> None:
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS documents (
                    document_id TEXT PRIMARY KEY,
                    sha256 TEXT NOT NULL UNIQUE,
                    source_name TEXT NOT NULL,
                    source_path TEXT NOT NULL,
                    source_type TEXT NOT NULL,
                    page_count INTEGER,
                    status TEXT NOT NULL,
                    manufacturer TEXT,
                    mpn_json TEXT NOT NULL DEFAULT '[]',
                    document_type TEXT,
                    revision TEXT,
                    markdown_path TEXT,
                    artifact_path TEXT,
                    middle_json_path TEXT,
                    structured_content_path TEXT,
                    images_path TEXT,
                    chunks_path TEXT,
                    chunk_count INTEGER,
                    is_legacy INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    error TEXT
                );

                CREATE TABLE IF NOT EXISTS ingestion_jobs (
                    document_id TEXT PRIMARY KEY
                        REFERENCES documents(document_id) ON DELETE CASCADE,
                    task_id TEXT,
                    remote_status TEXT,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    error TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS document_aliases (
                    alias_id TEXT PRIMARY KEY,
                    document_id TEXT NOT NULL
                        REFERENCES documents(document_id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_documents_status ON documents(status);
                CREATE INDEX IF NOT EXISTS idx_ingestion_jobs_task_id ON ingestion_jobs(task_id);
                """
            )
            columns = {
                row["name"] for row in connection.execute("PRAGMA table_info(documents)").fetchall()
            }
            if "chunks_path" not in columns:
                connection.execute("ALTER TABLE documents ADD COLUMN chunks_path TEXT")
            if "chunk_count" not in columns:
                connection.execute("ALTER TABLE documents ADD COLUMN chunk_count INTEGER")

    def create_document(self, document: Document) -> tuple[Document, bool]:
        values = self._document_values(document)
        with self._connect() as connection:
            try:
                connection.execute(
                    """
                    INSERT INTO documents (
                        document_id, sha256, source_name, source_path, source_type,
                        page_count, status, manufacturer, mpn_json, document_type,
                        revision, markdown_path, artifact_path, middle_json_path,
                        structured_content_path, images_path, chunks_path, chunk_count,
                        is_legacy, created_at,
                        updated_at, error
                    ) VALUES (
                        :document_id, :sha256, :source_name, :source_path, :source_type,
                        :page_count, :status, :manufacturer, :mpn_json, :document_type,
                        :revision, :markdown_path, :artifact_path, :middle_json_path,
                        :structured_content_path, :images_path, :chunks_path, :chunk_count,
                        :is_legacy, :created_at,
                        :updated_at, :error
                    )
                    """,
                    values,
                )
            except sqlite3.IntegrityError:
                existing = self.get_by_sha256(document.sha256)
                if existing is None:
                    raise
                return existing, False
        return document, True

    def get_document(self, document_id: str) -> Document | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM documents WHERE document_id = ?", (document_id,)
            ).fetchone()
            if row is None:
                row = connection.execute(
                    """
                    SELECT documents.* FROM documents
                    JOIN document_aliases
                      ON document_aliases.document_id = documents.document_id
                    WHERE document_aliases.alias_id = ?
                    """,
                    (document_id,),
                ).fetchone()
        if row is None:
            return None
        document = self._row_to_document(row)
        if document.document_id != document_id:
            document = document.model_copy(update={"document_id": document_id})
        return document

    def get_by_sha256(self, sha256: str) -> Document | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM documents WHERE sha256 = ?", (sha256,)
            ).fetchone()
        return self._row_to_document(row) if row else None

    def create_alias(self, alias_id: str, document_id: str) -> bool:
        with self._connect() as connection:
            cursor = connection.execute(
                "INSERT OR IGNORE INTO document_aliases (alias_id, document_id) VALUES (?, ?)",
                (alias_id, document_id),
            )
        return cursor.rowcount == 1

    def list_recoverable(self) -> list[Document]:
        statuses = (DocumentStatus.UPLOADED.value, DocumentStatus.PARSING.value)
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM documents WHERE status IN (?, ?) AND is_legacy = 0",
                statuses,
            ).fetchall()
        return [self._row_to_document(row) for row in rows]

    def list_by_status(self, *statuses: DocumentStatus) -> list[Document]:
        if not statuses:
            return []
        placeholders = ", ".join("?" for _ in statuses)
        with self._connect() as connection:
            rows = connection.execute(
                f"SELECT * FROM documents WHERE status IN ({placeholders})",
                tuple(status.value for status in statuses),
            ).fetchall()
        return [self._row_to_document(row) for row in rows]

    def update_document(self, document_id: str, **changes: Any) -> Document:
        allowed = {
            "status",
            "source_name",
            "source_path",
            "source_type",
            "page_count",
            "markdown_path",
            "artifact_path",
            "middle_json_path",
            "structured_content_path",
            "images_path",
            "chunks_path",
            "chunk_count",
            "is_legacy",
            "error",
        }
        unknown = set(changes) - allowed
        if unknown:
            raise ValueError(f"unsupported document fields: {sorted(unknown)}")
        values: dict[str, Any] = {}
        for key, value in changes.items():
            if isinstance(value, DocumentStatus):
                values[key] = value.value
            elif isinstance(value, Path):
                values[key] = str(value)
            elif isinstance(value, bool):
                values[key] = int(value)
            else:
                values[key] = value
        values["updated_at"] = utc_now().isoformat()
        values["document_id"] = document_id
        assignments = ", ".join(f"{key} = :{key}" for key in values if key != "document_id")
        with self._connect() as connection:
            cursor = connection.execute(
                f"UPDATE documents SET {assignments} WHERE document_id = :document_id", values
            )
            if cursor.rowcount != 1:
                raise KeyError(document_id)
        updated = self.get_document(document_id)
        if updated is None:
            raise KeyError(document_id)
        return updated

    def get_job(self, document_id: str) -> IngestionJob | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM ingestion_jobs WHERE document_id = ?", (document_id,)
            ).fetchone()
        if row is None:
            return None
        return IngestionJob(
            document_id=row["document_id"],
            task_id=row["task_id"],
            remote_status=row["remote_status"],
            attempts=row["attempts"],
            error=row["error"],
            created_at=datetime.fromisoformat(row["created_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
        )

    def save_job(
        self,
        document_id: str,
        *,
        task_id: str | None,
        remote_status: str | None,
        attempts: int,
        error: str | None = None,
    ) -> IngestionJob:
        now = utc_now().isoformat()
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO ingestion_jobs (
                    document_id, task_id, remote_status, attempts, error, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(document_id) DO UPDATE SET
                    task_id = excluded.task_id,
                    remote_status = excluded.remote_status,
                    attempts = excluded.attempts,
                    error = excluded.error,
                    updated_at = excluded.updated_at
                """,
                (document_id, task_id, remote_status, attempts, error, now, now),
            )
        job = self.get_job(document_id)
        if job is None:
            raise RuntimeError(f"failed to persist ingestion job for {document_id}")
        return job

    def delete_job(self, document_id: str) -> None:
        with self._connect() as connection:
            connection.execute("DELETE FROM ingestion_jobs WHERE document_id = ?", (document_id,))

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database_path, timeout=30)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA journal_mode = WAL")
        return connection

    @staticmethod
    def _document_values(document: Document) -> dict[str, Any]:
        return {
            "document_id": document.document_id,
            "sha256": document.sha256,
            "source_name": document.source_name,
            "source_path": str(document.source_path),
            "source_type": document.source_type,
            "page_count": document.page_count,
            "status": document.status.value,
            "manufacturer": document.manufacturer,
            "mpn_json": json.dumps(document.mpn, ensure_ascii=False),
            "document_type": document.document_type,
            "revision": document.revision,
            "markdown_path": str(document.markdown_path) if document.markdown_path else None,
            "artifact_path": str(document.artifact_path) if document.artifact_path else None,
            "middle_json_path": (
                str(document.middle_json_path) if document.middle_json_path else None
            ),
            "structured_content_path": (
                str(document.structured_content_path) if document.structured_content_path else None
            ),
            "images_path": str(document.images_path) if document.images_path else None,
            "chunks_path": str(document.chunks_path) if document.chunks_path else None,
            "chunk_count": document.chunk_count,
            "is_legacy": int(document.is_legacy),
            "created_at": document.created_at.isoformat(),
            "updated_at": document.updated_at.isoformat(),
            "error": document.error,
        }

    @staticmethod
    def _row_to_document(row: sqlite3.Row) -> Document:
        return Document(
            document_id=row["document_id"],
            sha256=row["sha256"],
            source_name=row["source_name"],
            source_path=Path(row["source_path"]),
            source_type=row["source_type"],
            page_count=row["page_count"],
            status=DocumentStatus(row["status"]),
            manufacturer=row["manufacturer"],
            mpn=json.loads(row["mpn_json"]),
            document_type=row["document_type"],
            revision=row["revision"],
            markdown_path=Path(row["markdown_path"]) if row["markdown_path"] else None,
            artifact_path=Path(row["artifact_path"]) if row["artifact_path"] else None,
            middle_json_path=(Path(row["middle_json_path"]) if row["middle_json_path"] else None),
            structured_content_path=(
                Path(row["structured_content_path"]) if row["structured_content_path"] else None
            ),
            images_path=Path(row["images_path"]) if row["images_path"] else None,
            chunks_path=Path(row["chunks_path"]) if row["chunks_path"] else None,
            chunk_count=row["chunk_count"],
            is_legacy=bool(row["is_legacy"]),
            created_at=datetime.fromisoformat(row["created_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
            error=row["error"],
        )
