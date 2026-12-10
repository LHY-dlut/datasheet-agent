"""请求内完整原文复用；缓存不跨请求，也不缓存搜索摘要或模型结论。"""

import asyncio
import json
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any

from langchain_core.messages import ToolMessage

RAW_READ_TOOLS = frozenset({"get_evidence", "read_document_sections"})


def raw_read_rows(
    payload: dict[str, Any], document_id: str, tool_name: str
) -> list[dict[str, Any]]:
    """只接受实际读取工具的本册正文；章节分页标记不截断本页已返回的chunk正文。"""
    if tool_name not in RAW_READ_TOOLS or payload.get("document_id") != document_id:
        return []
    rows = [payload.get("evidence")] if tool_name == "get_evidence" else payload.get("blocks", [])
    return [
        row
        for row in rows
        if isinstance(row, dict)
        and row.get("document_id") in (None, document_id)
        and row.get("chunk_id")
        and isinstance(row.get("content"), str)
        and row["content"].strip()
    ]


@dataclass
class ReadCache:
    values: dict[str, ToolMessage] = field(default_factory=dict)
    locks: dict[str, asyncio.Lock] = field(default_factory=dict)


_cache: ContextVar[ReadCache | None] = ContextVar("datasheet_request_reads", default=None)


@contextmanager
def request_reads() -> Iterator[None]:
    if _cache.get() is not None:
        yield
        return
    token = _cache.set(ReadCache())
    try:
        yield
    finally:
        _cache.reset(token)


async def read_once(call: dict[str, Any], execute: Callable[[], Awaitable[Any]]) -> Any:
    cache = _cache.get()
    if cache is None or call["name"] not in RAW_READ_TOOLS:
        return await execute()
    # 文档范围已经由调用方校验；读取选项也进入key，截断结果不能冒充完整读取。
    key = json.dumps([call["name"], call["args"]], sort_keys=True, ensure_ascii=False)
    async with cache.locks.setdefault(key, asyncio.Lock()):
        if key in cache.values:
            return cache.values[key].model_copy(deep=True, update={"tool_call_id": call["id"]})
        value = await execute()
        if isinstance(value, ToolMessage) and value.status != "error":
            cache.values[key] = value.model_copy(deep=True)
        return value
