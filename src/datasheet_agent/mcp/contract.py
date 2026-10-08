"""Export the Python MCP interface; YAML is a checked-in generated artifact."""

from __future__ import annotations

import argparse
import asyncio
from importlib.resources import files
from pathlib import Path
from typing import Any

import yaml

from .metadata import CONTRACT_HEADER, TOOL_METADATA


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


async def render_contract() -> str:
    from .server import create_mcp_server

    server = create_mcp_server()
    tools = []
    for tool in await server.list_tools():
        item = tool.to_mcp_tool().model_dump(by_alias=True, exclude_none=True)
        # Keep publication metadata unchanged; framework tags are runtime details.
        item.pop("_meta", None)
        if "_meta" in TOOL_METADATA[tool.name]:
            item["_meta"] = TOOL_METADATA[tool.name]["_meta"]
        tools.append(item)
    return (
        CONTRACT_HEADER
        + "tools:\n"
        + yaml.safe_dump(tools, allow_unicode=True, sort_keys=False, width=100)
    )


def run() -> None:
    parser = argparse.ArgumentParser(description="Export the Python MCP contract to YAML")
    parser.add_argument("--check", action="store_true", help="fail if the exported YAML is stale")
    parser.add_argument("--output", type=Path, default=contract_path())
    args = parser.parse_args()
    rendered = asyncio.run(render_contract())
    if args.check:
        if not args.output.is_file() or args.output.read_text(encoding="utf-8") != rendered:
            parser.exit(1, "MCP YAML 已过期，请运行 uv run datasheet-agent-mcp-export\n")
        print("MCP YAML 与 Python 接口定义一致")
    else:
        args.output.write_text(rendered, encoding="utf-8")
        print(f"已导出 MCP 契约：{args.output}")
