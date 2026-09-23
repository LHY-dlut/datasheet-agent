"""Persistence tests for the agent run/event SQLite repository."""

from __future__ import annotations

from pathlib import Path

import pytest

from datasheet_agent.agent.models import AgentRequest
from datasheet_agent.agent.repository import (
    AgentRunRepository,
    RunConflictError,
    RunStatus,
    compute_request_hash,
)


def document_request(question: str = "VIH 最小值是多少？") -> AgentRequest:
    return AgentRequest(question=question, document_id="doc-1")


def component_request(question: str = "引脚功能？") -> AgentRequest:
    return AgentRequest(question=question, component_code="123456789012")


async def test_initialize_creates_tables_in_wal_mode(tmp_path: Path) -> None:
    repository = AgentRunRepository(tmp_path / "agent.sqlite3")
    await repository.initialize()
    try:
        async with repository.conn.execute("PRAGMA journal_mode") as cursor:
            mode = (await cursor.fetchone())[0]
        assert mode.lower() == "wal"
        async with repository.conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name IN "
            "('agent_runs', 'agent_events') ORDER BY name"
        ) as cursor:
            tables = {row["name"] for row in await cursor.fetchall()}
        assert tables == {"agent_runs", "agent_events"}
    finally:
        await repository.close()


async def test_create_run_is_idempotent_for_same_client_request(tmp_path: Path) -> None:
    repository = AgentRunRepository(tmp_path / "agent.sqlite3")
    await repository.initialize()
    try:
        request = document_request()
        first, created_first = await repository.create_run(
            request, client_request_id="client-1"
        )
        assert created_first is True
        assert first.status is RunStatus.QUEUED
        second, created_second = await repository.create_run(
            document_request(), client_request_id="client-1"
        )
        assert created_second is False
        assert second.run_id == first.run_id
        assert second.request == request
    finally:
        await repository.close()


async def test_create_run_conflicts_on_same_id_with_different_payload(
    tmp_path: Path,
) -> None:
    repository = AgentRunRepository(tmp_path / "agent.sqlite3")
    await repository.initialize()
    try:
        await repository.create_run(document_request(), client_request_id="client-1")
        with pytest.raises(RunConflictError):
            await repository.create_run(
                document_request(question="另一个问题"), client_request_id="client-1"
            )
    finally:
        await repository.close()


async def test_request_hash_is_stable_and_payload_sensitive() -> None:
    first = compute_request_hash(document_request())
    assert first == compute_request_hash(document_request())
    assert first != compute_request_hash(document_request(question="different"))
    assert first != compute_request_hash(component_request())


async def test_update_run_persists_partial_fields(tmp_path: Path) -> None:
    repository = AgentRunRepository(tmp_path / "agent.sqlite3")
    await repository.initialize()
    try:
        record, _ = await repository.create_run(document_request())
        updated = await repository.update_run(
            record.run_id,
            status=RunStatus.RUNNING,
            current_node="ensure_ready",
            warnings=["note"],
            interrupt={"type": "ingestion_wait", "document_id": "doc-1"},
            cancel_requested=True,
        )
        assert updated is not None
        assert updated.status is RunStatus.RUNNING
        assert updated.current_node == "ensure_ready"
        assert updated.warnings == ["note"]
        assert updated.interrupt == {
            "type": "ingestion_wait",
            "document_id": "doc-1",
        }
        assert updated.cancel_requested is True
        assert updated.updated_at >= record.created_at
        with pytest.raises(ValueError):
            await repository.update_run(record.run_id, request_hash="other")
    finally:
        await repository.close()


async def test_list_runs_filters_by_status(tmp_path: Path) -> None:
    repository = AgentRunRepository(tmp_path / "agent.sqlite3")
    await repository.initialize()
    try:
        queued, _ = await repository.create_run(document_request())
        running, _ = await repository.create_run(component_request())
        await repository.update_run(running.run_id, status=RunStatus.RUNNING)
        records = await repository.list_runs({RunStatus.RUNNING})
        assert [record.run_id for record in records] == [running.run_id]
        assert await repository.list_runs({RunStatus.COMPLETED}) == []
        assert queued.run_id != running.run_id
    finally:
        await repository.close()


async def test_events_page_ascending_by_id_cursor(tmp_path: Path) -> None:
    repository = AgentRunRepository(tmp_path / "agent.sqlite3")
    await repository.initialize()
    try:
        record, _ = await repository.create_run(document_request())
        for index in range(5):
            await repository.append_event(record.run_id, "tick", {"index": index})

        page, next_cursor = await repository.list_events(record.run_id, limit=2)
        assert [event.id for event in page] == [1, 2]
        assert next_cursor == 2

        page, next_cursor = await repository.list_events(
            record.run_id, after_id=next_cursor, limit=2
        )
        assert [event.id for event in page] == [3, 4]
        assert next_cursor == 4

        page, next_cursor = await repository.list_events(
            record.run_id, after_id=next_cursor, limit=2
        )
        assert [event.id for event in page] == [5]
        assert next_cursor is None

        all_events, _ = await repository.list_events(record.run_id, limit=100)
        assert [event.payload["index"] for event in all_events] == [0, 1, 2, 3, 4]
        assert all_events == sorted(all_events, key=lambda event: event.id)
    finally:
        await repository.close()


async def test_events_are_isolated_per_run(tmp_path: Path) -> None:
    repository = AgentRunRepository(tmp_path / "agent.sqlite3")
    await repository.initialize()
    try:
        first, _ = await repository.create_run(document_request())
        second, _ = await repository.create_run(component_request())
        await repository.append_event(first.run_id, "for_first", {})
        await repository.append_event(second.run_id, "for_second", {})
        events, _ = await repository.list_events(first.run_id)
        assert [event.type for event in events] == ["for_first"]
    finally:
        await repository.close()
