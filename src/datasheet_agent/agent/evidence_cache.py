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


def read_context_for_sections(
    message: ToolMessage, document_id: str, sections: set[str], dependencies: set[str]
) -> ToolMessage | None:
    """给子图的原文视图按目标章节裁剪；父图保留未经修改的真实工具响应。"""
    if not sections:
        return message
    from datasheet_agent.agent.review import decode_tool_result

    try:
        payload = decode_tool_result(message)
    except (ValueError, TypeError):
        return None
    rows = raw_read_rows(payload, document_id, message.name or "")
    selected = [r for r in rows if r.get("section_id") in sections or r["chunk_id"] in dependencies]
    if not selected:
        return None
    if len(selected) == len(rows) or message.name == "get_evidence":
        return message
    # 不截短单块正文、不造新chunk、不把摘录升格原文；仅缩小模型上下文的块集合。
    view = {**payload, "blocks": selected, "context_subset": {"original_blocks": len(rows)}}
    return ToolMessage(
        name=message.name,
        tool_call_id=message.tool_call_id,
        content=json.dumps(view, ensure_ascii=False),
        status=message.status,
    )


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
