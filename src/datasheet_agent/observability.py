import asyncio
import contextvars
import json
import logging
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request

request_id_context: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "request_id", default=None
)


class JsonFormatter(logging.Formatter):
    def __init__(self, *, include_exceptions: bool = True) -> None:
        super().__init__()
        self.include_exceptions = include_exceptions

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        request_id = request_id_context.get()
        if request_id:
            payload["request_id"] = request_id
        for field in (
            "method",
            "path",
            "status_code",
            "duration_ms",
            "service",
            "document_id",
            "page",
            "stage",
            "error_type",
            "error_kind",
            "event",
            "task_id",
            "tier",
            "remote_status",
            "mcp_trace_id",
            "stop_reason",
            "tool_calls",
            "model_calls",
            "final_calls",
            "evidence_reads",
        ):
            if hasattr(record, field):
                payload[field] = getattr(record, field)
        if record.exc_info and self.include_exceptions:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


@contextmanager
def trace_stage(stage: str, **fields: Any) -> Iterator[None]:
    """记录阶段边界与关联 ID，失败时只留异常类型，不复制远端敏感消息。"""
    logger = logging.getLogger("datasheet_agent.trace")
    started = time.perf_counter()
    data = {"stage": stage, **fields}
    logger.info("Stage started", extra={**data, "event": "started"})
    try:
        yield
    except (Exception, asyncio.CancelledError) as exc:
        # ReadingError 的受控分类能区分参数错误与旧索引，不能把任意异常内容写入追踪。
        kind = getattr(exc, "kind", None)
        error_fields = (
            {"error_kind": kind}
            if isinstance(kind, str) and kind in {"invalid", "stale", "not_found", "not_ready"}
            else {}
        )
        logger.warning(
            "Stage failed",
            extra={
                **data,
                "event": "failed",
                "error_type": type(exc).__name__,
                **error_fields,
                "duration_ms": round((time.perf_counter() - started) * 1000, 2),
            },
        )
        raise
    else:
        logger.info(
            "Stage completed",
            extra={
                **data,
                "event": "completed",
                "duration_ms": round((time.perf_counter() - started) * 1000, 2),
            },
        )


def configure_logging(level: str, trace_file: Path | None = None) -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    root_logger = logging.getLogger()
    for old in root_logger.handlers:
        if old.get_name() == "datasheet.trace":
            old.close()
    root_logger.handlers.clear()
    root_logger.addHandler(handler)
    root_logger.setLevel(level.upper())
    if trace_file is not None:
        trace_file.parent.mkdir(parents=True, exist_ok=True)
        trace = logging.FileHandler(trace_file, encoding="utf-8")
        trace.set_name("datasheet.trace")
        trace.setFormatter(JsonFormatter(include_exceptions=False))
        trace.addFilter(lambda record: record.name.startswith("datasheet_agent."))
        root_logger.addHandler(trace)


def register_request_logging(app: FastAPI) -> None:
    logger = logging.getLogger("datasheet_agent.request")

    @app.middleware("http")
    async def log_request(request: Request, call_next: Any) -> Any:
        supplied_request_id = request.headers.get("X-Request-ID", "")
        request_id = (
            supplied_request_id
            if supplied_request_id and len(supplied_request_id) <= 128
            else str(uuid.uuid4())
        )
        token = request_id_context.set(request_id)
        started = time.perf_counter()
        try:
            response = await call_next(request)
            response.headers["X-Request-ID"] = request_id
            logger.info(
                "request completed",
                extra={
                    "method": request.method,
                    "path": request.url.path,
                    "status_code": response.status_code,
                    "duration_ms": round((time.perf_counter() - started) * 1000, 2),
                },
            )
            return response
        except Exception:
            logger.exception(
                "request failed",
                extra={
                    "method": request.method,
                    "path": request.url.path,
                    "duration_ms": round((time.perf_counter() - started) * 1000, 2),
                },
            )
            raise
        finally:
            request_id_context.reset(token)
