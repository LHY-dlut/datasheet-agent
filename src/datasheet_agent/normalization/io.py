"""JSONL persistence for normalized LlamaIndex nodes."""

from __future__ import annotations

import json
from collections.abc import Iterable
from pathlib import Path

from llama_index.core.schema import TextNode


def write_nodes_jsonl(path: Path, nodes: Iterable[TextNode]) -> None:
    """Write nodes atomically enough for a single producer into UTF-8 JSONL."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for node in nodes:
            handle.write(json.dumps(node.to_dict(), ensure_ascii=False, sort_keys=True))
            handle.write("\n")


def read_nodes_jsonl(path: Path) -> list[TextNode]:
    """Load nodes created by :func:`write_nodes_jsonl`."""
    nodes: list[TextNode] = []
    with path.open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError as error:
                raise ValueError(f"invalid JSONL at {path}:{line_number}") from error
            nodes.append(TextNode.from_dict(payload))
    return nodes
