"""PostgreSQL persistence for versioned extracted parameter facts and jobs."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timezone
from typing import Any

from psycopg.types.json import Jsonb

from datasheet_agent.database import Database
from datasheet_agent.extraction.models import (
    DocumentExtractionResult,
    ExtractedParameterFact,
    ExtractionJobRecord,
    ExtractionStatus,
    JobStatus,
    SectionDomain,
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class ExtractionRepository:
    """Version-isolated PostgreSQL storage for parameter extraction jobs and facts."""

    def __init__(self, database: Database) -> None:
        self.database = database

    def initialize(self) -> None:
        with self.database.connection() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS parameter_extraction_jobs (
                    job_id TEXT PRIMARY KEY,
                    request_fingerprint TEXT NOT NULL,
                    document_ids JSONB NOT NULL,
                    profile_id TEXT,
                    parameter_keys JSONB NOT NULL,
                    target_mpn TEXT,
                    status TEXT NOT NULL,
                    results JSONB NOT NULL DEFAULT '[]'::jsonb,
                    warnings JSONB NOT NULL DEFAULT '[]'::jsonb,
                    error TEXT,
                    schema_version TEXT NOT NULL,
                    extractor_version TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS extracted_parameter_facts (
                    fact_id TEXT PRIMARY KEY,
                    document_id TEXT NOT NULL
                        REFERENCES documents(document_id) ON DELETE CASCADE,
                    artifact_version TEXT NOT NULL,
                    schema_version TEXT NOT NULL,
                    extractor_version TEXT NOT NULL,
                    parameter_key TEXT NOT NULL,
                    section_domain TEXT NOT NULL,
                    status TEXT NOT NULL,
                    applicable_mpn JSONB NOT NULL DEFAULT '[]'::jsonb,
                    fact_payload JSONB NOT NULL,
                    is_stale BOOLEAN NOT NULL DEFAULT FALSE,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_param_facts_lookup
                    ON extracted_parameter_facts (
                        document_id, artifact_version, parameter_key, is_stale
                    );
                CREATE INDEX IF NOT EXISTS idx_param_facts_key
                    ON extracted_parameter_facts (parameter_key);
                CREATE INDEX IF NOT EXISTS idx_param_jobs_status
                    ON parameter_extraction_jobs (status);
                """
            )

    def save_job(self, job: ExtractionJobRecord) -> None:
        with self.database.connection() as connection:
            connection.execute(
                """
                INSERT INTO parameter_extraction_jobs (
                    job_id, request_fingerprint, document_ids, profile_id, parameter_keys,
                    target_mpn, status, results, warnings, error,
                    schema_version, extractor_version, created_at, updated_at
                ) VALUES (
                    %(job_id)s, %(request_fingerprint)s, %(document_ids)s, %(profile_id)s,
                    %(parameter_keys)s, %(target_mpn)s, %(status)s, %(results)s, %(warnings)s,
                    %(error)s, %(schema_version)s, %(extractor_version)s,
                    %(created_at)s, %(updated_at)s
                )
                ON CONFLICT (job_id) DO UPDATE SET
                    status = excluded.status,
                    results = excluded.results,
                    warnings = excluded.warnings,
                    error = excluded.error,
                    updated_at = excluded.updated_at
                """,
                {
                    "job_id": job.job_id,
                    "request_fingerprint": job.request_fingerprint,
                    "document_ids": Jsonb(job.document_ids),
                    "profile_id": job.profile_id,
                    "parameter_keys": Jsonb(job.parameter_keys),
                    "target_mpn": job.target_mpn,
                    "status": job.status.value,
                    "results": Jsonb([res.model_dump(mode="json") for res in job.results]),
                    "warnings": Jsonb(job.warnings),
                    "error": job.error,
                    "schema_version": job.schema_version,
                    "extractor_version": job.extractor_version,
                    "created_at": job.created_at.isoformat(),
                    "updated_at": job.updated_at.isoformat(),
                },
            )

    def get_job(self, job_id: str) -> ExtractionJobRecord | None:
        with self.database.connection() as connection:
            row = connection.execute(
                "SELECT * FROM parameter_extraction_jobs WHERE job_id = %s",
                (job_id,),
            ).fetchone()
        if row is None:
            return None
        return self._row_to_job(row)

    def replace_facts(
        self,
        *,
        document_id: str,
        artifact_version: str,
        schema_version: str,
        extractor_version: str,
        parameter_keys: Sequence[str],
        facts: Sequence[ExtractedParameterFact],
    ) -> None:
        """Atomically replace facts for the given document/version/parameters and stale old ones."""
        if not parameter_keys:
            return
        keys = list(dict.fromkeys(parameter_keys))
        now_iso = _utc_now_iso()
        with self.database.connection() as connection:
            # Mark prior versions for these parameter keys as stale (keep for audit).
            connection.execute(
                """
                UPDATE extracted_parameter_facts
                SET is_stale = TRUE, updated_at = %s
                WHERE document_id = %s
                  AND parameter_key = ANY(%s)
                  AND is_stale = FALSE
                  AND (
                      artifact_version <> %s
                      OR schema_version <> %s
                      OR extractor_version <> %s
                  )
                """,
                (now_iso, document_id, keys, artifact_version, schema_version, extractor_version),
            )
            # Remove existing rows of the exact same version tuple before inserting fresh ones.
            connection.execute(
                """
                DELETE FROM extracted_parameter_facts
                WHERE document_id = %s
                  AND artifact_version = %s
                  AND schema_version = %s
                  AND extractor_version = %s
                  AND parameter_key = ANY(%s)
                """,
                (document_id, artifact_version, schema_version, extractor_version, keys),
            )
            for fact in facts:
                connection.execute(
                    """
                    INSERT INTO extracted_parameter_facts (
                        fact_id, document_id, artifact_version, schema_version, extractor_version,
                        parameter_key, section_domain, status, applicable_mpn, fact_payload,
                        is_stale, created_at, updated_at
                    ) VALUES (
                        %(fact_id)s, %(document_id)s, %(artifact_version)s, %(schema_version)s,
                        %(extractor_version)s, %(parameter_key)s, %(section_domain)s, %(status)s,
                        %(applicable_mpn)s, %(fact_payload)s, FALSE, %(created_at)s, %(updated_at)s
                    )
                    ON CONFLICT (fact_id) DO UPDATE SET
                        fact_payload = excluded.fact_payload,
                        section_domain = excluded.section_domain,
                        status = excluded.status,
                        applicable_mpn = excluded.applicable_mpn,
                        is_stale = FALSE,
                        updated_at = excluded.updated_at
                    """,
                    {
                        "fact_id": fact.fact_id,
                        "document_id": document_id,
                        "artifact_version": artifact_version,
                        "schema_version": schema_version,
                        "extractor_version": extractor_version,
                        "parameter_key": fact.parameter_key,
                        "section_domain": fact.section_domain.value,
                        "status": fact.status.value,
                        "applicable_mpn": Jsonb(fact.applicable_mpn),
                        "fact_payload": Jsonb(fact.model_dump(mode="json")),
                        "created_at": fact.created_at.isoformat(),
                        "updated_at": fact.updated_at.isoformat(),
                    },
                )

    def list_facts(
        self,
        document_id: str,
        *,
        artifact_version: str,
        schema_version: str,
        extractor_version: str,
        parameter_keys: Sequence[str] | None = None,
        section_domain: SectionDomain | None = None,
        include_not_found: bool = True,
    ) -> list[ExtractedParameterFact]:
        clauses = [
            "document_id = %s",
            "artifact_version = %s",
            "schema_version = %s",
            "extractor_version = %s",
            "is_stale = FALSE",
        ]
        params: list[Any] = [document_id, artifact_version, schema_version, extractor_version]
        if parameter_keys:
            clauses.append("parameter_key = ANY(%s)")
            params.append(list(parameter_keys))
        if section_domain is not None:
            clauses.append("section_domain = %s")
            params.append(section_domain.value)
        if not include_not_found:
            clauses.append("status <> %s")
            params.append(ExtractionStatus.NOT_FOUND.value)
        sql = (
            "SELECT fact_payload FROM extracted_parameter_facts "
            f"WHERE {' AND '.join(clauses)} "
            "ORDER BY parameter_key ASC, fact_id ASC"
        )
        with self.database.connection() as connection:
            rows = connection.execute(sql, tuple(params)).fetchall()
        return [ExtractedParameterFact.model_validate(row["fact_payload"]) for row in rows]

    def list_covered_parameter_keys(
        self,
        document_id: str,
        *,
        artifact_version: str,
        schema_version: str,
        extractor_version: str,
    ) -> list[str]:
        with self.database.connection() as connection:
            rows = connection.execute(
                """
                SELECT DISTINCT parameter_key
                FROM extracted_parameter_facts
                WHERE document_id = %s
                  AND artifact_version = %s
                  AND schema_version = %s
                  AND extractor_version = %s
                  AND is_stale = FALSE
                ORDER BY parameter_key ASC
                """,
                (document_id, artifact_version, schema_version, extractor_version),
            ).fetchall()
        return [str(row["parameter_key"]) for row in rows]

    @staticmethod
    def _row_to_job(row: dict[str, Any]) -> ExtractionJobRecord:
        return ExtractionJobRecord(
            job_id=row["job_id"],
            request_fingerprint=row["request_fingerprint"],
            document_ids=list(row["document_ids"]),
            profile_id=row["profile_id"],
            parameter_keys=list(row["parameter_keys"]),
            target_mpn=row["target_mpn"],
            status=JobStatus(row["status"]),
            results=[DocumentExtractionResult.model_validate(item) for item in row["results"]],
            warnings=list(row["warnings"]),
            error=row["error"],
            schema_version=row["schema_version"],
            extractor_version=row["extractor_version"],
            created_at=datetime.fromisoformat(row["created_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
        )
