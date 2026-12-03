"""Inspect the JSONL stage trace without exposing prompts or configuration."""

import argparse
import html
import json
from collections import defaultdict
from pathlib import Path
from typing import Any

from datasheet_agent.config import get_settings


def select_events(
    path: Path, *, document_id: str | None = None, request_id: str | None = None
) -> list[dict[str, Any]]:
    events = []
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            try:
                value = json.loads(line)
            except ValueError:
                continue  # 文件可能正被后台任务追加，最后一行尚未写完。
            if isinstance(value, dict):
                events.append(value)
    if not document_id and not request_id:
        return events
    # 同一工具调用在两端有各自的请求 ID，可从文档、父请求或 MCP 子请求进入追踪。
    by_id: dict[str, list[int]] = defaultdict(list)
    selected: set[int] = set()
    pending = [request_id] if request_id else []
    for index, event in enumerate(events):
        matches_document = document_id is not None and event.get("document_id") == document_id
        if matches_document:
            selected.add(index)
        for field in ("request_id", "mcp_trace_id"):
            value = event.get(field)
            if isinstance(value, str) and value:
                by_id[value].append(index)
                if matches_document:
                    pending.append(value)
    # 每个 ID 最多展开一次。只沿实际调用边关联，保留日志原有顺序。
    while pending:
        for index in by_id.pop(pending.pop(), []):
            selected.add(index)
            for field in ("request_id", "mcp_trace_id"):
                value = events[index].get(field)
                if isinstance(value, str) and value in by_id:
                    pending.append(value)
    return [event for i, event in enumerate(events) if i in selected]


def render_html(events: list[dict[str, Any]]) -> str:
    columns = (
        "timestamp",
        "stage",
        "event",
        "duration_ms",
        "document_id",
        "page",
        "task_id",
        "request_id",
        "mcp_trace_id",
        "tier",
        "remote_status",
        "error_type",
        "error_kind",
        "stop_reason",
        "tool_calls",
        "model_calls",
        "final_calls",
        "evidence_reads",
    )
    rows = []
    for event in events:
        cells = "".join(f"<td>{html.escape(str(event.get(key, '')))}</td>" for key in columns)
        failed = event.get("event") == "failed" or event.get("error_type")
        rows.append(f'<tr class="{"failed" if failed else ""}">{cells}</tr>')
    return (
        '<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        "<title>Datasheet Agent 阶段追溯</title><style>"
        "body{font:14px/1.6 system-ui;margin:24px;color:#234}table{border-collapse:collapse}"
        "td,th{padding:8px;border:1px solid #ccd;vertical-align:top;overflow-wrap:anywhere}"
        "th{background:#eef3f0}.failed{background:#fff0ed}.scroll{overflow:auto}</style>"
        f"<h1>全链路阶段追溯</h1><p>{len(events)} 条事件。失败行已标红。"
        "duration_ms 为当前阶段墙钟耗时；parse_total 包含提交、轮询、下载和产物整理。"
        '同一任务恢复后的记录按此次执行分别计时。</p><div class="scroll"><table><thead><tr>'
        + "".join(f"<th>{key}</th>" for key in columns)
        + "</tr></thead><tbody>"
        + "".join(rows)
        + "</tbody></table></div></html>"
    )


def run() -> None:
    parser = argparse.ArgumentParser(description="导出文档/请求关联的阶段追溯 HTML")
    parser.add_argument("--trace-file", type=Path)
    parser.add_argument("--document-id")
    parser.add_argument("--request-id")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    source = args.trace_file or get_settings().storage_root / "traces.jsonl"
    if args.output.resolve() == source.resolve():
        parser.error("输出文件不能覆盖追踪源文件")
    events = select_events(source, document_id=args.document_id, request_id=args.request_id)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(render_html(events), encoding="utf-8")
    print(f"已导出 {len(events)} 条事件：{args.output}")


if __name__ == "__main__":
    run()
