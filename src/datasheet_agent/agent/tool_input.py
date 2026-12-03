"""Return invalid MCP arguments to the model without repeating a tool operation."""

import logging
from collections.abc import Awaitable, Callable, Sequence
from typing import Any, cast

from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError
from langchain.agents.middleware import AgentMiddleware, AgentState, ToolCallRequest
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langchain_core.tools import BaseTool
from langgraph.runtime import Runtime
from langgraph.types import Command
from mcp.shared.exceptions import MCPError
from pydantic import BaseModel

from datasheet_agent.observability import trace_stage

_ERROR_MARKER = "datasheet_agent_tool_input_error"
DEFAULT_MAX_CORRECTIONS = 4


class ToolInputRecoveryExhaustedError(RuntimeError):
    """The model failed to correct tool arguments within this question's budget."""


def invalid_input_rounds(messages: Sequence[BaseMessage]) -> int:
    """Count failed model turns since the last user question, not parallel calls."""
    rounds = 0
    invalid_round = False
    for message in messages:
        if isinstance(message, HumanMessage):
            rounds = 0
            invalid_round = False
        elif isinstance(message, AIMessage):
            rounds += int(invalid_round)
            invalid_round = False
        elif (
            isinstance(message, ToolMessage)
            and message.status == "error"
            and isinstance(message.artifact, dict)
            and message.artifact.get(_ERROR_MARKER) is True
        ):
            invalid_round = True
    return rounds + int(invalid_round)


def _validation_hint(error: ValidationError) -> str:
    path = ".".join(str(part) for part in error.absolute_path) or "arguments"
    if error.validator == "type":
        expected = {"array": "JSON 数组", "object": "JSON 对象", "string": "字符串"}.get(
            str(error.validator_value), str(error.validator_value)
        )
        detail = f"应为{expected}"
    elif error.validator == "required":
        required = cast(list[str], error.validator_value)
        missing = [name for name in required if name not in cast(dict[str, Any], error.instance)]
        detail = f"缺少必填字段：{', '.join(missing)}"
    elif error.validator == "additionalProperties":
        allowed = ", ".join(cast(dict[str, Any], error.schema).get("properties", {}))
        detail = f"不允许额外字段；允许字段：{allowed}"
    elif error.validator == "uniqueItems":
        detail = "不允许重复项"
    else:
        detail = f"不满足 {error.validator} 约束：{str(error.validator_value)[:200]}"
    return f"字段 {path} {detail}"


class ToolInputRecoveryMiddleware(AgentMiddleware[AgentState[Any], Any, Any]):
    """Validate discovered schemas and let the model correct rejected arguments."""

    def __init__(
        self, tools: Sequence[BaseTool], *, max_corrections: int = DEFAULT_MAX_CORRECTIONS
    ) -> None:
        self._max_corrections = max_corrections
        self._validators: dict[str, Draft202012Validator] = {}
        for tool in tools:
            schema = tool.args_schema
            if schema is None:
                continue
            if not isinstance(schema, dict):
                schema = (
                    schema.model_json_schema() if issubclass(schema, BaseModel) else schema.schema()
                )
            Draft202012Validator.check_schema(schema)
            self._validators[tool.name] = Draft202012Validator(schema)

    def before_model(self, state: AgentState[Any], runtime: Runtime[Any]) -> dict[str, Any] | None:
        if invalid_input_rounds(state["messages"]) > self._max_corrections:
            raise ToolInputRecoveryExhaustedError(
                f"工具参数纠正失败：本问题已用完{self._max_corrections}轮纠正机会，无法继续工具查询"
            )
        return None

    async def abefore_model(
        self, state: AgentState[Any], runtime: Runtime[Any]
    ) -> dict[str, Any] | None:
        return self.before_model(state, runtime)

    def _feedback(self, request: ToolCallRequest, detail: str) -> ToolMessage:
        name = request.tool_call["name"]
        hint = ""
        if name == "search_evidence" and "get_evidence" in self._validators:
            hint = "按 chunk_id 展开证据应使用 get_evidence。"
        return ToolMessage(
            content=(
                f"工具 {name} 的参数被拒绝：{detail}。"
                "请按该工具的 Schema 修正参数后重新调用；"
                f"{hint}"
                "参数错误不代表手册没有相关信息，不得凭空生成答案。"
            ),
            name=name,
            tool_call_id=request.tool_call["id"],
            status="error",
            artifact={_ERROR_MARKER: True},
        )

    async def awrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], Awaitable[ToolMessage | Command[Any]]],
    ) -> ToolMessage | Command[Any]:
        validator = self._validators.get(request.tool_call["name"])
        if validator is not None:
            error = next(validator.iter_errors(request.tool_call["args"]), None)
            if error is not None:
                return self._feedback(request, _validation_hint(error))
        try:
            with trace_stage(
                "agent.tool." + request.tool_call["name"],
                document_id=request.tool_call["args"].get("document_id")
                or request.tool_call["args"].get("expected_document_id"),
            ):
                result = await handler(request)
            if isinstance(result, ToolMessage):
                artifact = result.artifact
                content = (
                    artifact.get("structured_content")
                    if isinstance(artifact, dict)
                    else (getattr(artifact, "structured_content", None))
                )
                logging.getLogger(__name__).info(
                    "MCP trace linked",
                    extra={
                        "stage": "agent.tool.result",
                        "mcp_trace_id": content.get("trace_id")
                        if isinstance(content, dict)
                        else None,
                        "event": "failed" if result.status == "error" else "completed",
                    },
                )
            return result
        except MCPError as exc:
            if exc.code != -32602:
                raise
            return self._feedback(request, exc.message[:500])
