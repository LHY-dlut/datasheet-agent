from __future__ import annotations

from importlib.resources import files
from pathlib import Path
from typing import Any

import yaml
from mcp import types


def contract_path() -> Path:
    repository_copy = Path(__file__).resolve().parents[3] / "doc" / "mcp-tools.yaml"
    if repository_copy.is_file():
        return repository_copy
    return Path(str(files("datasheet_agent").joinpath("mcp-tools.yaml")))


def load_contract() -> dict[str, Any]:
    payload = yaml.safe_load(contract_path().read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("tools"), list):
        raise RuntimeError("invalid MCP tool contract")
    if len(payload["tools"]) != payload.get("publication", {}).get("phase1ToolCount"):
        raise RuntimeError("MCP tool count does not match publication contract")
    return payload


def contract_tools(contract: dict[str, Any] | None = None) -> list[types.Tool]:
    source = contract or load_contract()
    return [
        types.Tool(
            name=item["name"],
            title=item.get("title"),
            description=item.get("description"),
            inputSchema=item["inputSchema"],
            outputSchema=item.get("outputSchema"),
            annotations=types.ToolAnnotations.model_validate(item.get("annotations", {})),
            _meta=item.get("_meta"),
        )
        for item in source["tools"]
    ]
