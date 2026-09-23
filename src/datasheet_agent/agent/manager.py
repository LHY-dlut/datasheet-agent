"""Background execution manager for persistent datasheet agent runs.

The manager owns one SQLite connection (autocommit, WAL) shared by the
run/event repository and the LangGraph :class:`AsyncSqliteSaver`
checkpointer, and executes each run as an in-process asyncio task bounded by
``agent_max_concurrency``. Every run streams through
``astream(stream_mode="updates")`` so node transitions become sanitized
events; interrupts are classified into ``waiting_user`` (document selection,
missing SRM credentials) and ``waiting_ingestion`` (scheduled automatic
re-poll), and a crashed process recovers its queued/running runs from the
checkpointer on ``start()``.

Delegated SRM tokens only ever live in memory: they ride the per-invocation
:class:`AgentRuntimeContext`, are masked in every event payload via
``sanitize_event_payload`` and never touch the repository or checkpoints.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import re
import time
from collections.abc import Awaitable, Callable, Mapping, Sequence
from datetime import timedelta
from pathlib import Path
from typing import Any, TypeVar, cast

import aiosqlite
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.types import Command

from ..config import Settings
from . import models as agent_models
from .graph import build_agent_graph
from .llm import AgentLLMError, AgentLLMPort, OpenAILikeAgentLLM
from .mcp_client import (
    KnowledgeBasePort,
    MCPAuthHeaders,
    MCPDomainError,
    MCPToolError,
    StreamableHTTPKnowledgeBaseClient,
)
from .models import (
    AgentRequest,
    AnswerType,
    DocumentSelection,
    ResolveDatasheetResult,
)
from .repository import (
    TERMINAL_RUN_STATUSES,
    AgentRunEvent,
    AgentRunRecord,
    AgentRunRepository,
    RunStatus,
    utc_now,
)
from .state import AgentRuntimeContext

logger = logging.getLogger(__name__)

T = TypeVar("T")

WAITING_REASON_DOCUMENT_SELECTION = "document_selection"
WAITING_REASON_CREDENTIALS_REQUIRED = "credentials_required"
WAITING_REASON_INGESTION = "ingestion_wait"

_SENSITIVE_KEY = re.compile(
    r"token|authorization|password|api[_-]?key|secret|credential", re.IGNORECASE
)
_MAX_TEXT_CHARS = 200


def _checkpoint_serde() -> JsonPlusSerializer:
    """Allow only model types owned by this Agent package during restore."""

    allowed = [
        (agent_models.__name__, name)
        for name, value in vars(agent_models).items()
        if isinstance(value, type) and value.__module__ == agent_models.__name__
    ]
    return JsonPlusSerializer(allowed_msgpack_modules=allowed)


class RunNotFoundError(Exception):
    """No run exists with the requested id."""


class RunStateError(Exception):
    """The run exists but is not in a state that accepts the operation."""


class CredentialsRequiredError(Exception):
    """The run still needs SRM steps and no delegated credentials were given."""


def _elapsed_ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)


def _token_values(auth: MCPAuthHeaders | None) -> tuple[str, ...]:
    if auth is None:
        return ()
    return (auth.coclaw_token.get_secret_value(),)


def _needs_srm_credentials(request: AgentRequest, state_values: Mapping[str, Any]) -> bool:
    """Whether the run still must call SRM-backed tools.

    Once a ``document_id`` is pinned in the checkpoint the remaining nodes
    only query the knowledge base, so no delegated credentials are needed.
    """

    if request.document_id is not None:
        return False
    return not state_values.get("document_id")


def _sanitize(value: Any, *, secrets: Sequence[str]) -> Any:
    if isinstance(value, Mapping):
        clean: dict[str, Any] = {}
        for key, item in value.items():
            if _SENSITIVE_KEY.search(str(key)):
                clean[str(key)] = "***"
            else:
                clean[str(key)] = _sanitize(item, secrets=secrets)
        return clean
    if isinstance(value, (list, tuple)):
        return [_sanitize(item, secrets=secrets) for item in value]
    if isinstance(value, str):
        text = value
        for secret in secrets:
            if secret and secret in text:
                text = text.replace(secret, "***")
        return text[:_MAX_TEXT_CHARS]
    if isinstance(value, bool | int | float):
        return value
    if value is None:
        return None
    return str(value)[:_MAX_TEXT_CHARS]


def sanitize_event_payload(
    value: Any, *, secrets: Sequence[str] = ()
) -> dict[str, Any]:
    """Recursively mask sensitive keys and raw token values, truncate text."""

    sanitized = _sanitize(value, secrets=tuple(secret for secret in secrets if secret))
    return sanitized if isinstance(sanitized, dict) else {"value": sanitized}


class RunEventRecorder:
    """Per-run event sink; payloads are sanitized before reaching SQLite."""

    def __init__(
        self,
        repository: AgentRunRepository,
        run_id: str,
        *,
        secrets: Sequence[str] = (),
    ) -> None:
        self._repository = repository
        self._run_id = run_id
        self._secrets = tuple(secret for secret in secrets if secret)

    async def emit(self, type_: str, payload: dict[str, Any]) -> None:
        await self._repository.append_event(
            self._run_id, type_, sanitize_event_payload(payload, secrets=self._secrets)
        )


class InstrumentedKnowledgeBasePort:
    """KnowledgeBasePort wrapper emitting one sanitized ``mcp_call`` event.

    The event carries the tool name, a sanitized input summary, duration,
    outcome and — when available — the result count, ``trace_id`` or domain
    error code. Delegated ``auth`` headers are never part of the summary and
    prompt-like payloads are truncated by the sanitizer.
    """

    def __init__(self, inner: KnowledgeBasePort, recorder: RunEventRecorder) -> None:
        self._inner = inner
        self._recorder = recorder

    async def _call(
        self,
        tool: str,
        arguments: dict[str, Any],
        invoke: Callable[[], Awaitable[T]],
        summarize: Callable[[T], dict[str, Any]],
    ) -> T:
        started = time.perf_counter()
        try:
            result = await invoke()
        except MCPDomainError as exc:
            await self._recorder.emit(
                "mcp_call",
                {
                    "tool": tool,
                    "duration_ms": _elapsed_ms(started),
                    "ok": False,
                    "error_code": exc.code.value,
                    "trace_id": exc.trace_id,
                    "input": arguments,
                },
            )
            raise
        except MCPToolError as exc:
            await self._recorder.emit(
                "mcp_call",
                {
                    "tool": tool,
                    "duration_ms": _elapsed_ms(started),
                    "ok": False,
                    "error": str(exc)[:_MAX_TEXT_CHARS],
                    "input": arguments,
                },
            )
            raise
        await self._recorder.emit(
            "mcp_call",
            {
                "tool": tool,
                "duration_ms": _elapsed_ms(started),
                "ok": True,
                "input": arguments,
                **summarize(result),
            },
        )
        return result

    async def resolve_datasheet(
        self,
        component_code: str,
        *,
        auth: MCPAuthHeaders | None = None,
        request_id: str | None = None,
    ) -> ResolveDatasheetResult:
        return await self._call(
            "resolve_datasheet",
            {"component_code": component_code},
            lambda: self._inner.resolve_datasheet(
                component_code, auth=auth, request_id=request_id
            ),
            lambda result: {
                "result_count": result.total_count,
                "trace_id": result.trace_id,
            },
        )

    async def ingest_datasheet(
        self,
        component_code: str,
        *,
        file_name: str | None = None,
        auth: MCPAuthHeaders | None = None,
        request_id: str | None = None,
    ) -> Any:
        return await self._call(
            "ingest_datasheet",
            {"component_code": component_code, "file_name": file_name},
            lambda: self._inner.ingest_datasheet(
                component_code, file_name=file_name, auth=auth, request_id=request_id
            ),
            lambda result: {
                "document_id": result.document_id,
                "status": result.status.value,
                "reused": result.reused,
                "trace_id": result.trace_id,
            },
        )

    async def get_ingestion_status(
        self,
        document_id: str,
        *,
        auth: MCPAuthHeaders | None = None,
        request_id: str | None = None,
    ) -> Any:
        return await self._call(
            "get_ingestion_status",
            {"document_id": document_id},
            lambda: self._inner.get_ingestion_status(
                document_id, auth=auth, request_id=request_id
            ),
            lambda result: {"status": result.status.value, "trace_id": result.trace_id},
        )

    async def search_evidence(
        self,
        document_id: str,
        queries: Sequence[Any],
        *,
        mode: Any = None,
        rerank: bool = True,
        auth: MCPAuthHeaders | None = None,
        request_id: str | None = None,
    ) -> Any:
        summary_queries = [
            {"query_id": query.query_id, "query": query.query, "limit": query.limit}
            for query in queries
        ]
        return await self._call(
            "search_evidence",
            {
                "document_id": document_id,
                "queries": summary_queries,
                "mode": getattr(mode, "value", str(mode)),
                "rerank": rerank,
            },
            lambda: self._inner.search_evidence(
                document_id, queries, mode=mode, rerank=rerank, auth=auth, request_id=request_id
            ),
            lambda result: {
                "result_count": sum(len(item.evidence) for item in result.results),
                "trace_id": result.trace_id,
            },
        )

    async def get_evidence(
        self,
        chunk_id: str,
        *,
        expected_document_id: str | None = None,
        auth: MCPAuthHeaders | None = None,
        request_id: str | None = None,
    ) -> Any:
        return await self._call(
            "get_evidence",
            {"chunk_id": chunk_id, "expected_document_id": expected_document_id},
            lambda: self._inner.get_evidence(
                chunk_id,
                expected_document_id=expected_document_id,
                auth=auth,
                request_id=request_id,
            ),
            lambda result: {"result_count": 1, "trace_id": result.trace_id},
        )

    async def get_document_outline(
        self,
        document_id: str,
        *,
        cursor: str | None = None,
        limit: int | None = None,
        auth: MCPAuthHeaders | None = None,
        request_id: str | None = None,
    ) -> Any:
        return await self._call(
            "get_document_outline",
            {"document_id": document_id, "cursor": cursor, "limit": limit},
            lambda: self._inner.get_document_outline(
                document_id, cursor=cursor, limit=limit, auth=auth, request_id=request_id
            ),
            lambda result: {
                "result_count": len(result.sections),
                "truncated": result.truncated,
                "trace_id": result.trace_id,
            },
        )

    async def read_document_sections(
        self,
        document_id: str,
        section_ids: Sequence[Any],
        *,
        element_types: Sequence[Any] | None = None,
        cursor: str | None = None,
        limit: int | None = None,
        auth: MCPAuthHeaders | None = None,
        request_id: str | None = None,
    ) -> Any:
        return await self._call(
            "read_document_sections",
            {
                "document_id": document_id,
                "section_ids": list(section_ids),
                "element_types": [str(item) for item in element_types or ()],
                "cursor": cursor,
                "limit": limit,
            },
            lambda: self._inner.read_document_sections(
                document_id,
                section_ids,
                element_types=element_types,
                cursor=cursor,
                limit=limit,
                auth=auth,
                request_id=request_id,
            ),
            lambda result: {
                "result_count": len(result.blocks),
                "truncated": result.truncated,
                "trace_id": result.trace_id,
            },
        )

    async def get_document_artifact(
        self,
        document_id: str,
        artifact_type: Any,
        *,
        auth: MCPAuthHeaders | None = None,
        request_id: str | None = None,
    ) -> Any:
        return await self._call(
            "get_document_artifact",
            {
                "document_id": document_id,
                "artifact_type": getattr(artifact_type, "value", str(artifact_type)),
            },
            lambda: self._inner.get_document_artifact(
                document_id, artifact_type, auth=auth, request_id=request_id
            ),
            # The resource URI may embed short-lived signatures; keep it out.
            lambda result: {
                "artifact_type": result.artifact_type.value,
                "mime_type": result.resource.mime_type,
                "trace_id": result.trace_id,
            },
        )

    async def validate_tools(
        self,
        *,
        auth: MCPAuthHeaders | None = None,
        request_id: str | None = None,
    ) -> list[str]:
        return await self._call(
            "validate_tools",
            {},
            lambda: self._inner.validate_tools(auth=auth, request_id=request_id),
            lambda names: {"result_count": len(names)},
        )


class InstrumentedAgentLLMPort:
    """AgentLLMPort wrapper emitting sanitized ``llm_call`` events.

    Events carry the target schema name, duration and success only — never
    the prompt, the completion or the validation error text, all of which
    may contain document or model output prose.
    """

    def __init__(self, inner: AgentLLMPort, recorder: RunEventRecorder) -> None:
        self._inner = inner
        self._recorder = recorder

    async def complete_structured(self, prompt: str, output_model: type[T]) -> T:
        started = time.perf_counter()
        try:
            # The port's TypeVar lives in another module; solve it explicitly
            # so mypy accepts forwarding this wrapper's own type variable.
            result = cast(
                T, await self._inner.complete_structured(prompt, output_model)
            )
        except AgentLLMError as exc:
            await self._recorder.emit(
                "llm_call",
                {
                    "schema": output_model.__name__,
                    "duration_ms": _elapsed_ms(started),
                    "ok": False,
                    "error": f"{type(exc).__name__}",
                },
            )
            raise
        await self._recorder.emit(
            "llm_call",
            {
                "schema": output_model.__name__,
                "duration_ms": _elapsed_ms(started),
                "ok": True,
            },
        )
        return result


class AgentRunManager:
    """Executes agent runs as asyncio tasks, persisting state and events."""

    def __init__(
        self,
        settings: Settings,
        *,
        kb: KnowledgeBasePort,
        llm: AgentLLMPort,
        repository: AgentRunRepository | None = None,
    ) -> None:
        self._settings = settings
        self._kb = kb
        self._llm = llm
        self._repository = repository or AgentRunRepository(settings.agent_database_path)
        self._conn: aiosqlite.Connection | None = None
        self._saver: AsyncSqliteSaver | None = None
        self._graph: Any | None = None
        self._semaphore = asyncio.Semaphore(settings.agent_max_concurrency)
        self._state_lock = asyncio.Lock()
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._started = False

    @classmethod
    def from_settings(cls, settings: Settings) -> AgentRunManager:
        kb = StreamableHTTPKnowledgeBaseClient.from_settings(settings)
        llm = OpenAILikeAgentLLM.from_settings(settings)
        return cls(settings, kb=kb, llm=llm)

    @property
    def repository(self) -> AgentRunRepository:
        return self._repository

    def _config(self, run_id: str) -> dict[str, Any]:
        return {"configurable": {"thread_id": run_id}}

    # Lifecycle ----------------------------------------------------------------

    async def start(self) -> None:
        """Open the shared connection, compile the graph and recover pending runs."""

        if self._started:
            return
        database_path = Path(self._settings.agent_database_path)
        database_path.parent.mkdir(parents=True, exist_ok=True)
        # One autocommit connection is shared by the run/event repository and
        # the LangGraph checkpointer: run-persistence writes and checkpoint
        # writes serialize on the same connection instead of contending for
        # the SQLite write lock across two connections.
        conn = await aiosqlite.connect(database_path, isolation_level=None)
        try:
            await conn.execute("PRAGMA journal_mode=WAL")
            await conn.execute("PRAGMA busy_timeout=5000")
            await conn.execute("PRAGMA synchronous=NORMAL")
            await self._repository.initialize(conn=conn)
            saver = AsyncSqliteSaver(conn, serde=_checkpoint_serde())
            await saver.setup()
        except BaseException:
            await conn.close()
            raise
        self._conn = conn
        self._saver = saver
        self._graph = build_agent_graph(checkpointer=saver)
        self._started = True
        await self._recover_pending_runs()

    async def close(self) -> None:
        tasks = list(self._tasks.values())
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._tasks.clear()
        self._saver = None
        self._graph = None
        self._started = False
        # The manager owns the shared connection; the repository and the
        # checkpointer merely reference it and never close it themselves.
        conn, self._conn = self._conn, None
        if conn is not None:
            await conn.close()
        await self._repository.close()

    # Public operations ----------------------------------------------------------

    async def submit(
        self,
        request: AgentRequest,
        *,
        client_request_id: str | None = None,
        auth: MCPAuthHeaders | None = None,
    ) -> tuple[AgentRunRecord, bool]:
        """Persist a queued run and start executing it in the background."""

        record, created = await self._repository.create_run(
            request, client_request_id=client_request_id
        )
        if not created:
            return record, False
        await self._emit(
            record.run_id,
            "run_submitted",
            {
                "entry": "document_id" if request.document_id else "component_code",
                "question_length": len(request.question),
            },
        )
        self._spawn(
            record.run_id,
            self._run_to_completion(
                record.run_id,
                payload=request.model_dump(),
                resume=None,
                auth=auth,
                resumed=False,
            ),
        )
        return record, True

    async def get_run(self, run_id: str) -> AgentRunRecord:
        record = await self._repository.get_run(run_id)
        if record is None:
            raise RunNotFoundError(f"agent run {run_id!r} does not exist")
        return record

    async def list_events(
        self, run_id: str, *, after_id: int = 0, limit: int = 100
    ) -> tuple[list[AgentRunEvent], int | None]:
        await self.get_run(run_id)
        return await self._repository.list_events(run_id, after_id=after_id, limit=limit)

    async def resume_with_message(
        self,
        run_id: str,
        *,
        message: str | None = None,
        selected_file_name: str | None = None,
        auth: MCPAuthHeaders | None = None,
    ) -> AgentRunRecord:
        """Resume a ``waiting_user`` run with a selection or free-text message."""

        async with self._state_lock:
            record = await self.get_run(run_id)
            if record.status is not RunStatus.WAITING_USER:
                raise RunStateError(
                    f"run {run_id} is not waiting for user input (status={record.status.value})"
                )
            assert self._graph is not None
            snapshot = await self._graph.aget_state(self._config(run_id))
            state_values = snapshot.values or {}
            has_checkpoint = bool(snapshot.next) or bool(state_values)
            if _needs_srm_credentials(record.request, state_values) and auth is None:
                raise CredentialsRequiredError(
                    "该运行仍需 SRM 步骤，恢复时必须重传 coclaw-empno 与 coclaw-token 请求头。"
                )
            resume: Command[Any] | None = None
            payload: dict[str, Any] | None = None
            if record.waiting_reason == WAITING_REASON_DOCUMENT_SELECTION:
                file_name = selected_file_name or message
                if not file_name:
                    raise RunStateError(
                        "恢复 document_selection 中断需要 selected_file_name 或 message。"
                    )
                DocumentSelection(file_name=file_name)
                resume = Command(resume={"file_name": file_name})
            elif not has_checkpoint:
                payload = record.request.model_dump()
            await self._emit(
                run_id,
                "run_message_received",
                {"selected_file_name": selected_file_name, "has_message": bool(message)},
            )
            # The lock makes the waiting_user -> running transition atomic
            # relative to another resume or cancellation request.
            await self._repository.update_run(
                run_id,
                status=RunStatus.RUNNING,
                waiting_reason=None,
                interrupt=None,
                next_poll_at=None,
            )
            self._spawn(
                run_id,
                self._run_to_completion(
                    run_id, payload=payload, resume=resume, auth=auth, resumed=True
                ),
            )
            updated = await self._repository.get_run(run_id)
            assert updated is not None
            return updated

    async def cancel(self, run_id: str) -> AgentRunRecord:
        """Cooperatively cancel a run; the active task stops at the next await."""

        async with self._state_lock:
            record = await self.get_run(run_id)
            if record.status in TERMINAL_RUN_STATUSES:
                raise RunStateError(
                    f"run {run_id} already finished (status={record.status.value})"
                )
            await self._repository.update_run(
                run_id,
                cancel_requested=True,
                status=RunStatus.CANCELLED,
                waiting_reason=None,
                next_poll_at=None,
                current_node=None,
            )
            task = self._tasks.get(run_id)
            if task is not None and not task.done():
                task.cancel()
            await self._emit(run_id, "run_cancelled", {})
            updated = await self._repository.get_run(run_id)
            assert updated is not None
            return updated

    # Execution -------------------------------------------------------------------

    def _spawn(self, run_id: str, coro: Any) -> asyncio.Task[None]:
        task = asyncio.create_task(coro, name=f"agent-run-{run_id}")
        self._tasks[run_id] = task

        def _cleanup(finished: asyncio.Task[None], *, key: str = run_id) -> None:
            # Only clear the slot when a newer task for the run has not
            # already replaced us (execution -> poll -> execution chains).
            if self._tasks.get(key) is finished:
                del self._tasks[key]

        task.add_done_callback(_cleanup)
        return task

    async def _run_to_completion(
        self,
        run_id: str,
        *,
        payload: dict[str, Any] | None,
        resume: Command[Any] | None,
        auth: MCPAuthHeaders | None,
        resumed: bool,
    ) -> None:
        try:
            async with self._semaphore:
                await self._execute(
                    run_id, payload=payload, resume=resume, auth=auth, resumed=resumed
                )
        except asyncio.CancelledError:
            await self._handle_task_cancellation(run_id)
        except Exception as exc:
            safe_error = sanitize_event_payload(
                {"error": repr(exc)}, secrets=_token_values(auth)
            )["error"]
            logger.error(
                "agent run %s crashed with %s",
                run_id,
                type(exc).__name__,
                exc_info=auth is None,
            )
            await self._fail(run_id, "INTERNAL_ERROR", f"运行内部错误: {safe_error}")

    async def _handle_task_cancellation(self, run_id: str) -> None:
        record = await self._repository.get_run(run_id)
        if record is None or record.status in TERMINAL_RUN_STATUSES:
            return
        if record.cancel_requested:
            await self._repository.update_run(run_id, status=RunStatus.CANCELLED)
            await self._emit(run_id, "run_cancelled", {})
        elif record.status is RunStatus.WAITING_INGESTION:
            # Only the poll task died; the run itself keeps waiting for
            # ingestion and restart recovery reschedules the poll.
            return
        else:
            # Manager shutdown aborted the task; put it back in the queue so
            # the next process start resumes it from the checkpoint.
            await self._repository.update_run(run_id, status=RunStatus.QUEUED)
            await self._emit(
                run_id, "run_aborted", {"reason": "manager_shutdown", "status": "queued"}
            )

    async def _execute(
        self,
        run_id: str,
        *,
        payload: dict[str, Any] | None,
        resume: Command[Any] | None,
        auth: MCPAuthHeaders | None,
        resumed: bool,
    ) -> None:
        await self._repository.update_run(
            run_id,
            status=RunStatus.RUNNING,
            waiting_reason=None,
            interrupt=None,
            next_poll_at=None,
            current_node=None,
        )
        await self._emit(run_id, "run_resumed" if resumed else "run_started", {})
        recorder = RunEventRecorder(
            self._repository, run_id, secrets=_token_values(auth)
        )
        context = AgentRuntimeContext(
            kb=InstrumentedKnowledgeBasePort(self._kb, recorder),
            llm=InstrumentedAgentLLMPort(self._llm, recorder),
            settings=self._settings,
            auth=auth,
            request_id=run_id,
        )
        stream_input: Any = resume if resume is not None else payload
        try:
            await asyncio.wait_for(
                self._consume(run_id, stream_input, context),
                timeout=self._settings.agent_run_timeout_seconds,
            )
        except asyncio.TimeoutError:
            await self._fail(
                run_id,
                "RUN_TIMEOUT",
                f"运行总时长超过 {self._settings.agent_run_timeout_seconds} 秒，已终止。",
            )

    async def _consume(
        self, run_id: str, stream_input: Any, context: AgentRuntimeContext
    ) -> None:
        assert self._graph is not None
        config = self._config(run_id)
        snapshot = await self._graph.aget_state(config)
        announced = await self._announce_nodes(run_id, snapshot.next, ())
        async with contextlib.aclosing(
            self._graph.astream(
                stream_input, config=config, context=context, stream_mode="updates"
            )
        ) as stream:
            async for chunk in stream:
                if not isinstance(chunk, dict):
                    continue
                completed = [node for node in chunk if node != "__interrupt__"]
                for node in completed:
                    await self._emit(run_id, "node_completed", {"node": node})
                    await self._repository.update_run(run_id, current_node=node)
                if completed:
                    snapshot = await self._graph.aget_state(config)
                    announced = await self._announce_nodes(
                        run_id, snapshot.next, announced
                    )
        snapshot = await self._graph.aget_state(config)
        interrupts = [
            interrupt_ for task in snapshot.tasks for interrupt_ in task.interrupts
        ]
        if interrupts:
            current = snapshot.next[0] if snapshot.next else None
            await self._handle_interrupt(run_id, interrupts[0].value, current_node=current)
            return
        await self._finalize_success(run_id, snapshot.values)

    async def _announce_nodes(
        self,
        run_id: str,
        upcoming: Sequence[str],
        announced: tuple[str, ...],
    ) -> tuple[str, ...]:
        for node in upcoming:
            if node not in announced:
                await self._emit(run_id, "node_started", {"node": node})
        return tuple(upcoming)

    async def _handle_interrupt(
        self, run_id: str, value: Any, *, current_node: str | None
    ) -> None:
        kind = value.get("type") if isinstance(value, Mapping) else None
        if kind == "document_selection":
            await self._repository.update_run(
                run_id,
                status=RunStatus.WAITING_USER,
                waiting_reason=WAITING_REASON_DOCUMENT_SELECTION,
                interrupt=dict(value),
                current_node=current_node,
                next_poll_at=None,
            )
            await self._emit(
                run_id,
                "run_waiting",
                {"status": RunStatus.WAITING_USER.value, "waiting_reason": "document_selection"},
            )
            return
        if kind == "ingestion_wait":
            now = utc_now()
            record = await self._repository.get_run(run_id)
            deadline = (
                record.ingestion_deadline_at
                if record is not None and record.ingestion_deadline_at is not None
                else now
                + timedelta(seconds=self._settings.agent_ingestion_timeout_seconds)
            )
            next_poll = now + timedelta(
                seconds=self._settings.agent_ingestion_poll_interval_seconds
            )
            await self._repository.update_run(
                run_id,
                status=RunStatus.WAITING_INGESTION,
                waiting_reason=WAITING_REASON_INGESTION,
                interrupt=dict(value),
                current_node=current_node,
                next_poll_at=next_poll,
                ingestion_deadline_at=deadline,
            )
            await self._emit(
                run_id,
                "run_waiting",
                {
                    "status": RunStatus.WAITING_INGESTION.value,
                    "waiting_reason": "ingestion_wait",
                    "next_poll_at": next_poll.isoformat(),
                    "ingestion_deadline_at": deadline.isoformat(),
                },
            )
            self._spawn(run_id, self._poll_ingestion(run_id))
            return
        await self._fail(
            run_id, "INTERNAL_ERROR", f"运行遇到未知中断类型 {kind!r}，无法继续。"
        )

    async def _poll_ingestion(self, run_id: str) -> None:
        """Sleep until ``next_poll_at`` then resume the graph with a poll tick."""

        try:
            while True:
                record = await self._repository.get_run(run_id)
                if record is None or record.status is not RunStatus.WAITING_INGESTION:
                    return
                delay = (
                    max(0.0, (record.next_poll_at - utc_now()).total_seconds())
                    if record.next_poll_at is not None
                    else 0.0
                )
                await asyncio.sleep(delay)
                record = await self._repository.get_run(run_id)
                if record is None or record.status is not RunStatus.WAITING_INGESTION:
                    return
                if (
                    record.ingestion_deadline_at is not None
                    and utc_now() >= record.ingestion_deadline_at
                ):
                    await self._fail(
                        run_id,
                        "INGESTION_TIMEOUT",
                        "等待文档入库超时，已终止运行。",
                    )
                    return
                await self._emit(
                    run_id,
                    "ingestion_poll",
                    {
                        "document_id": (record.interrupt or {}).get("document_id"),
                        "status": record.interrupt.get("status") if record.interrupt else None,
                    },
                )
                self._spawn(
                    run_id,
                    self._run_to_completion(
                        run_id,
                        payload=None,
                        resume=Command(resume={"poll": True}),
                        auth=None,
                        resumed=True,
                    ),
                )
                return
        except asyncio.CancelledError:
            return

    async def _finalize_success(self, run_id: str, values: Mapping[str, Any]) -> None:
        answer = values.get("answer")
        if answer is None:
            await self._fail(run_id, "INTERNAL_ERROR", "运行结束但未产出答案。")
            return
        document = values.get("document")
        flow_error = values.get("error")
        if flow_error is not None:
            await self._repository.update_run(
                run_id,
                status=RunStatus.FAILED,
                current_node=None,
                answer=answer.model_dump(mode="json"),
                document=document.model_dump(mode="json") if document is not None else None,
                tool_calls=int(values.get("tool_calls", 0) or 0),
                warnings=list(values.get("warnings") or []),
                error=flow_error.model_dump(mode="json"),
                waiting_reason=None,
                interrupt=None,
                next_poll_at=None,
            )
            await self._emit(
                run_id,
                "run_failed",
                {"code": flow_error.code.value},
            )
            return
        status = (
            RunStatus.PARTIAL
            if answer.answer_type is AnswerType.PARTIAL
            else RunStatus.COMPLETED
        )
        await self._repository.update_run(
            run_id,
            status=status,
            current_node=None,
            answer=answer.model_dump(mode="json"),
            document=document.model_dump(mode="json") if document is not None else None,
            tool_calls=int(values.get("tool_calls", 0) or 0),
            warnings=list(values.get("warnings") or []),
            error=None,
            waiting_reason=None,
            interrupt=None,
            next_poll_at=None,
        )
        await self._emit(
            run_id,
            "run_completed",
            {"status": status.value, "answer_type": answer.answer_type.value},
        )

    async def _fail(self, run_id: str, code: str, message: str) -> None:
        record = await self._repository.get_run(run_id)
        if record is not None and record.status in TERMINAL_RUN_STATUSES:
            return
        await self._repository.update_run(
            run_id,
            status=RunStatus.FAILED,
            error={"code": code, "message": message[:2000]},
            waiting_reason=None,
            interrupt=None,
            next_poll_at=None,
            current_node=None,
        )
        await self._emit(run_id, "run_failed", {"code": code})

    async def _emit(self, run_id: str, type_: str, payload: dict[str, Any]) -> None:
        await self._repository.append_event(
            run_id, type_, sanitize_event_payload(payload)
        )

    # Restart recovery ---------------------------------------------------------------

    async def _recover_pending_runs(self) -> None:
        assert self._graph is not None
        records = await self._repository.list_runs(
            {RunStatus.QUEUED, RunStatus.RUNNING, RunStatus.WAITING_INGESTION}
        )
        for record in records:
            try:
                await self._recover_run(record)
            except Exception:
                logger.exception("failed to recover agent run %s", record.run_id)
                await self._fail(
                    record.run_id, "RECOVERY_FAILED", "重启后恢复该运行失败。"
                )

    async def _recover_run(self, record: AgentRunRecord) -> None:
        assert self._graph is not None
        config = self._config(record.run_id)
        snapshot = await self._graph.aget_state(config)
        state_values = snapshot.values or {}
        interrupts = [
            interrupt_ for task in snapshot.tasks for interrupt_ in task.interrupts
        ]

        if record.status is RunStatus.WAITING_INGESTION:
            if (
                record.ingestion_deadline_at is not None
                and utc_now() >= record.ingestion_deadline_at
            ):
                await self._fail(
                    record.run_id, "INGESTION_TIMEOUT", "等待文档入库超时，已终止运行。"
                )
                return
            next_poll = record.next_poll_at or utc_now() + timedelta(
                seconds=self._settings.agent_ingestion_poll_interval_seconds
            )
            await self._repository.update_run(record.run_id, next_poll_at=next_poll)
            await self._emit(
                record.run_id,
                "run_recovered",
                {"from_status": record.status.value},
            )
            self._spawn(record.run_id, self._poll_ingestion(record.run_id))
            return

        if interrupts:
            current = snapshot.next[0] if snapshot.next else None
            await self._emit(
                record.run_id, "run_recovered", {"from_status": record.status.value}
            )
            await self._handle_interrupt(
                record.run_id, interrupts[0].value, current_node=current
            )
            return

        has_checkpoint = bool(snapshot.next) or bool(state_values)
        if _needs_srm_credentials(record.request, state_values):
            await self._mark_credentials_required(record)
            return
        if not has_checkpoint:
            # Never started: execute from the original request payload.
            await self._emit(
                record.run_id, "run_recovered", {"from_status": record.status.value}
            )
            self._spawn(
                record.run_id,
                self._run_to_completion(
                    record.run_id,
                    payload=record.request.model_dump(),
                    resume=None,
                    auth=None,
                    resumed=False,
                ),
            )
            return
        if snapshot.next:
            # Crashed mid-run: continue from the persisted checkpoint.
            await self._emit(
                record.run_id, "run_recovered", {"from_status": record.status.value}
            )
            self._spawn(
                record.run_id,
                self._run_to_completion(
                    record.run_id, payload=None, resume=None, auth=None, resumed=True
                ),
            )
            return
        # Checkpoint reached END but the run row was never finalized.
        await self._emit(
            record.run_id, "run_recovered", {"from_status": record.status.value}
        )
        await self._finalize_success(record.run_id, state_values)

    async def _mark_credentials_required(self, record: AgentRunRecord) -> None:
        await self._repository.update_run(
            record.run_id,
            status=RunStatus.WAITING_USER,
            waiting_reason=WAITING_REASON_CREDENTIALS_REQUIRED,
            interrupt={
                "type": "credentials_required",
                "message": (
                    "重启后该运行仍需 SRM 步骤（resolve/ingest），"
                    "请通过 POST /messages 重传 coclaw-empno 与 coclaw-token 后恢复。"
                ),
            },
        )
        await self._emit(
            record.run_id,
            "run_waiting",
            {"status": RunStatus.WAITING_USER.value, "waiting_reason": "credentials_required"},
        )


__all__ = [
    "AgentRunManager",
    "CredentialsRequiredError",
    "InstrumentedAgentLLMPort",
    "InstrumentedKnowledgeBasePort",
    "RunEventRecorder",
    "RunNotFoundError",
    "RunStateError",
    "sanitize_event_payload",
]
