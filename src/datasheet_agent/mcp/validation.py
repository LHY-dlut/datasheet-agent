"""Preserve strict JSON input and protocol errors across FastMCP transports."""

from __future__ import annotations

from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext
from fastmcp.tools import ToolResult
from jsonschema import Draft202012Validator
from mcp import types
from mcp.shared.exceptions import MCPError


class ContractValidation(Middleware):
    async def on_call_tool(
        self,
        context: MiddlewareContext[types.CallToolRequestParams],
        call_next: CallNext[types.CallToolRequestParams, ToolResult],
    ) -> ToolResult:
        server = context.fastmcp_context
        assert server is not None
        tools = {tool.name: tool for tool in await server.fastmcp.list_tools()}
        tool = tools.get(context.message.name)
        if tool is None:
            raise MCPError(code=-32602, message="unknown tool")
        arguments = context.message.arguments or {}
        validator = Draft202012Validator(tool.parameters)
        error = next(validator.iter_errors(arguments), None)
        if error is not None:
            # Do not echo input values (which may contain confidential content).
            path = ".".join(str(item) for item in error.absolute_path) or "arguments"
            raise MCPError(code=-32602, message=f"invalid input at {path}: {error.validator}")
        if tool.name == "search_evidence":
            query_ids = [query["query_id"] for query in arguments["queries"]]
            if len(set(query_ids)) != len(query_ids):
                raise MCPError(code=-32602, message="query_id values must be unique")
        return await call_next(context)
