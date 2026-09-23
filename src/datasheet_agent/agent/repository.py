"""SQLite persistence for agent runs and sanitized run events.

The run/event store lives in its own database file
(``settings.agent_database_path``) next to the LangGraph checkpointer tables:
both share the file, while document metadata keeps using
``settings.database_path``. Only data the API may safely return is persisted
here — delegated SRM tokens never reach this module's callers because the
manager sanitizes every event payload before ``append_event``.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import uuid
from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any

import aiosqlite

from .models import AgentRequest

_SCHEMA = """
CREATE TABLE IF NOT EXISTS agent_runs (
    run_id TEXT PRIMARY KEY,
    client_request_id TEXT,
    request_hash TEXT,
    request_json TEXT NOT NULL,
    status TEXT NOT NULL,
    current_node TEXT,
    waiting_reason TEXT,
    interrupt_json TEXT,
    answer_json TEXT,
    document_json TEXT,
    tool_calls INTEGER NOT NULL DEFAULT 0,
    warnings_json TEXT NOT NULL DEFAULT '[]',
    error_json TEXT,
    next_poll_at TEXT,
    ingestion_deadline_at TEXT,
    cancel_requested INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_agent_runs_client_request
    ON agent_runs(client_request_id) WHERE client_request_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_agent_runs_status ON agent_runs(status);

CREATE TABLE IF NOT EXISTS agent_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL REFERENCES agent_runs(run_id) ON DELETE CASCADE,
    type TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_agent_events_run_id_id ON agent_events(run_id, id);
"""

_COLUMNS = (
    "run_id",
    "client_request_id",
    "request_hash",
    "request_json",
    "status",
    "current_node",
    "waiting_reason",
    "interrupt_json",
    "answer_json",
    "document_json",
    "tool_calls",
    "warnings_json",
    "error_json",
    "next_poll_at",
    "ingestion_deadline_at",
    "cancel_requested",
    "created_at",
    "updated_at",
)

_JSON_COLUMNS = {
    "interrupt": "interrupt_json",
    "answer": "answer_json",
    "document": "document_json",
    "error": "error_json",
    "warnings": "warnings_json",
}

# Semantic field names update_run accepts, mapped onto table columns; run
# identity fields are set at creation time only.
_UPDATABLE_FIELDS = frozenset(
    {
        "status",
        "current_node",
        "waiting_reason",
        "interrupt",
        "answer",
        "document",
        "tool_calls",
        "warnings",
        "error",
        "next_poll_at",
        "ingestion_deadline_at",
        "cancel_requested",
    }
)


class RunStatus(str, Enum):
    """Lifecycle of one agent run as persisted in ``agent_runs.status``."""

    QUEUED = "queued"
    RUNNING = "running"
    WAITING_USER = "waiting_user"
    WAITING_INGESTION = "waiting_ingestion"
    COMPLETED = "completed"
    PARTIAL = "partial"
    FAILED = "failed"
    CANCELLED = "cancelled"


TERMINAL_RUN_STATUSES = frozenset(
    {
        RunStatus.COMPLETED,
        RunStatus.PARTIAL,
        RunStatus.FAILED,
        RunStatus.CANCELLED,
    }
)


class RunConflictError(Exception):
    """A ``client_request_id`` was reused with a different payload."""


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def new_run_id() -> str:
    return f"run-{uuid.uuid4().hex}"


def compute_request_hash(request: AgentRequest) -> str:
    """Stable hash of the run payload used for idempotency comparisons."""

    canonical = json.dumps(
        request.model_dump(), sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _encode_time(value: datetime | None) -> str | None:
    return value.astimezone(timezone.utc).isoformat() if value is not None else None


def _decode_time(value: str | None) -> datetime | None:
    if value is None:
        return None
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


@dataclass(frozen=True)
class AgentRunRecord:
    run_id: str
    client_request_id: str | None
    request_hash: str | None
    request: AgentRequest
    status: RunStatus
    current_node: str | None
    waiting_reason: str | None
    interrupt: dict[str, Any] | None
    answer: dict[str, Any] | None
    document: dict[str, Any] | None
    tool_calls: int
    warnings: list[str]
    error: dict[str, Any] | None
    next_poll_at: datetime | None
    ingestion_deadline_at: datetime | None
    cancel_requested: bool
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class AgentRunEvent:
    id: int
    run_id: str
    type: str
    payload: dict[str, Any]
    created_at: datetime


class AgentRunRepository:
    """Async SQLite store for runs and events; one shared aiosqlite connection.

    The manager passes its own connection (shared with the LangGraph
    checkpointer, autocommit mode) via ``initialize(conn=...)`` so run/event
    writes and checkpoint writes never contend across two connections; an
    injected connection stays owned by its creator and is not closed here.
    """

    def __init__(self, database_path: Path) -> None:
        self._database_path = Path(database_path)
        self._conn: aiosqlite.Connection | None = None
        self._owns_connection = True
        self._write_lock = asyncio.Lock()

    async def initialize(self, *, conn: aiosqlite.Connection | None = None) -> None:
        if self._conn is not None:
            return
        if conn is not None:
            self._conn = conn
            self._owns_connection = False
        else:
            self._database_path.parent.mkdir(parents=True, exist_ok=True)
            self._conn = await aiosqlite.connect(self._database_path)
            self._owns_connection = True
        conn = self._conn
        try:
            await conn.execute("PRAGMA journal_mode=WAL")
            await conn.execute("PRAGMA busy_timeout=5000")
            await conn.execute("PRAGMA foreign_keys=ON")
            await conn.executescript(_SCHEMA)
            await conn.commit()
        except BaseException:
            self._conn = None
            if self._owns_connection:
                await conn.close()
            raise
        conn.row_factory = aiosqlite.Row

    async def close(self) -> None:
        conn, self._conn = self._conn, None
        if conn is not None and self._owns_connection:
            await conn.close()

    @property
    def conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("AgentRunRepository is not initialized; call initialize() first")
        return self._conn

    # Runs -----------------------------------------------------------------

    async def create_run(
        self,
        request: AgentRequest,
        *,
        client_request_id: str | None = None,
    ) -> tuple[AgentRunRecord, bool]:
        """Insert a queued run; idempotent per ``client_request_id``.

        Returns ``(record, created)``. Re-submitting the same
        ``client_request_id`` with an identical payload returns the existing
        run; a different payload raises :class:`RunConflictError`.
        """

        request_hash = compute_request_hash(request)
        run_id = new_run_id()
        now = _encode_time(utc_now())
        async with self._write_lock:
            if client_request_id is not None:
                existing = await self._get_run_by_client_request(client_request_id)
                if existing is not None:
                    self._ensure_same_payload(existing, request_hash)
                    return existing, False
            try:
                await self.conn.execute(
                    """
                    INSERT INTO agent_runs (
                        run_id, client_request_id, request_hash, request_json,
                        status, current_node, waiting_reason, interrupt_json,
                        answer_json, document_json, tool_calls, warnings_json,
                        error_json, next_poll_at, ingestion_deadline_at,
                        cancel_requested, created_at, updated_at
                    ) VALUES (
                        ?, ?, ?, ?, ?, NULL, NULL, NULL, NULL, NULL, 0, '[]',
                        NULL, NULL, NULL, 0, ?, ?
                    )
                    """,
                    (
                        run_id,
                        client_request_id,
                        request_hash,
                        request.model_dump_json(),
                        RunStatus.QUEUED.value,
                        now,
                        now,
                    ),
                )
                await self.conn.commit()
            except aiosqlite.IntegrityError:
                # Lost a concurrent insert race on client_request_id.
                if client_request_id is None:
                    raise
                existing = await self._get_run_by_client_request(client_request_id)
                if existing is None:
                    raise
                self._ensure_same_payload(existing, request_hash)
                return existing, False
        record = await self.get_run(run_id)
        assert record is not None, f"agent run {run_id} disappeared right after creation"
        return record, True

    def _ensure_same_payload(self, existing: AgentRunRecord, request_hash: str) -> None:
        if existing.request_hash != request_hash:
            raise RunConflictError(
                f"client_request_id {existing.client_request_id!r} already used "
                f"with a different request payload (run {existing.run_id})"
            )

    async def get_run(self, run_id: str) -> AgentRunRecord | None:
        async with self.conn.execute(
            f"SELECT {', '.join(_COLUMNS)} FROM agent_runs WHERE run_id = ?", (run_id,)
        ) as cursor:
            row = await cursor.fetchone()
        return self._record(row) if row is not None else None

    async def update_run(self, run_id: str, **fields: Any) -> AgentRunRecord | None:
        """Persist a partial run update and return the refreshed record."""

        columns: list[str] = []
        values: list[Any] = []
        for name, value in fields.items():
            if name not in _UPDATABLE_FIELDS:
                raise ValueError(f"agent run field {name!r} is not updatable")
            column = _JSON_COLUMNS.get(name, name)
            columns.append(f"{column} = ?")
            values.append(self._encode_field(name, value))
        if not columns:
            return await self.get_run(run_id)
        columns.append("updated_at = ?")
        values.append(_encode_time(utc_now()))
        values.append(run_id)
        async with self._write_lock:
            await self.conn.execute(
                f"UPDATE agent_runs SET {', '.join(columns)} WHERE run_id = ?", values
            )
            await self.conn.commit()
        return await self.get_run(run_id)

    async def list_runs(self, statuses: Collection[RunStatus]) -> list[AgentRunRecord]:
        if not statuses:
            return []
        placeholders = ", ".join("?" for _ in statuses)
        async with self.conn.execute(
            f"SELECT {', '.join(_COLUMNS)} FROM agent_runs "
            f"WHERE status IN ({placeholders}) ORDER BY created_at, run_id",
            tuple(status.value for status in statuses),
        ) as cursor:
            rows = await cursor.fetchall()
        return [self._record(row) for row in rows]

    # Events ----------------------------------------------------------------

    async def append_event(
        self, run_id: str, type_: str, payload: dict[str, Any]
    ) -> AgentRunEvent:
        async with self._write_lock:
            cursor = await self.conn.execute(
                """
                INSERT INTO agent_events (run_id, type, payload_json, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (run_id, type_, _dump_json(payload), _encode_time(utc_now())),
            )
            await self.conn.commit()
            event_id = int(cursor.lastrowid or 0)
        async with self.conn.execute(
            "SELECT id, run_id, type, payload_json, created_at FROM agent_events "
            "WHERE id = ?",
            (event_id,),
        ) as cursor:
            row = await cursor.fetchone()
        assert row is not None
        return self._event(row)

    async def list_events(
        self, run_id: str, *, after_id: int = 0, limit: int = 100
    ) -> tuple[list[AgentRunEvent], int | None]:
        """Strictly ascending event page keyed by the autoincrement ``id``."""

        async with self.conn.execute(
            "SELECT id, run_id, type, payload_json, created_at FROM agent_events "
            "WHERE run_id = ? AND id > ? ORDER BY id ASC LIMIT ?",
            (run_id, after_id, limit + 1),
        ) as cursor:
            rows = list(await cursor.fetchall())
        page = [self._event(row) for row in rows[:limit]]
        next_cursor = page[-1].id if len(rows) > limit and page else None
        return page, next_cursor

    # Mapping -----------------------------------------------------------------

    async def _get_run_by_client_request(self, client_request_id: str) -> AgentRunRecord | None:
        async with self.conn.execute(
            f"SELECT {', '.join(_COLUMNS)} FROM agent_runs WHERE client_request_id = ?",
            (client_request_id,),
        ) as cursor:
            row = await cursor.fetchone()
        return self._record(row) if row is not None else None

    def _record(self, row: aiosqlite.Row) -> AgentRunRecord:
        return AgentRunRecord(
            run_id=row["run_id"],
            client_request_id=row["client_request_id"],
            request_hash=row["request_hash"],
            request=AgentRequest.model_validate(json.loads(row["request_json"])),
            status=RunStatus(row["status"]),
            current_node=row["current_node"],
            waiting_reason=row["waiting_reason"],
            interrupt=_load_json(row["interrupt_json"]),
            answer=_load_json(row["answer_json"]),
            document=_load_json(row["document_json"]),
            tool_calls=int(row["tool_calls"]),
            warnings=list(json.loads(row["warnings_json"])),
            error=_load_json(row["error_json"]),
            next_poll_at=_decode_time(row["next_poll_at"]),
            ingestion_deadline_at=_decode_time(row["ingestion_deadline_at"]),
            cancel_requested=bool(row["cancel_requested"]),
            created_at=_decode_time(row["created_at"]) or utc_now(),
            updated_at=_decode_time(row["updated_at"]) or utc_now(),
        )

    def _event(self, row: aiosqlite.Row) -> AgentRunEvent:
        payload = json.loads(row["payload_json"])
        assert isinstance(payload, dict)
        return AgentRunEvent(
            id=int(row["id"]),
            run_id=row["run_id"],
            type=row["type"],
            payload=payload,
            created_at=_decode_time(row["created_at"]) or utc_now(),
        )

    def _encode_field(self, name: str, value: Any) -> Any:
        if name in _JSON_COLUMNS:
            return None if value is None else _dump_json(value)
        if name == "warnings":
            return _dump_json(list(value))
        if name == "status":
            return value.value if isinstance(value, RunStatus) else str(value)
        if name == "cancel_requested":
            return 1 if value else 0
        if name in ("next_poll_at", "ingestion_deadline_at"):
            return _encode_time(value)
        return value


def _dump_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def _load_json(value: str | None) -> dict[str, Any] | None:
    if value is None:
        return None
    payload = json.loads(value)
    return payload if isinstance(payload, dict) else None


__all__ = [
    "AgentRunEvent",
    "AgentRunRecord",
    "AgentRunRepository",
    "RunConflictError",
    "RunStatus",
    "TERMINAL_RUN_STATUSES",
    "compute_request_hash",
    "new_run_id",
    "utc_now",
]
