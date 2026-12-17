"""真实框架回馈Schema错误，修正已知工况/依赖混淆，不放松DAG校验。"""

from typing import Any

from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.tools import StructuredTool

from datasheet_agent.agent.field_workflow import make_field_runtime
from datasheet_agent.config import Settings


class Model(FakeMessagesListChatModel):
    def bind_tools(self, tools: Any, **kwargs: Any) -> Any:
        return self


async def test_invalid_condition_plan_is_repaired_within_existing_graph_limit():
    bad = {
        "fields": [
            {"id": "dir_high", "question": "DIR为高时的方向", "activation_condition": "DIR=HIGH"}
        ]
    }
    good = {"fields": [{"id": "dir_high", "question": "用户给定DIR为高时的传输方向"}]}
    responses = [
        AIMessage(
            content="",
            tool_calls=[
                {"name": "QuestionPlan", "id": str(i), "args": payload, "type": "tool_call"}
            ],
        )
        for i, payload in enumerate([bad, good])
    ]
    model = Model(responses=responses)

    def raw(chunk_id: str) -> str:
        return "unused"

    tool = StructuredTool.from_function(raw, name="get_evidence", description="fixture raw read")
    runtime = make_field_runtime(Settings(_env_file=None), model, [tool], "")
    result = await runtime.planner.ainvoke(
        {"messages": [HumanMessage(content="给定DIR高，查方向")]}, {"recursion_limit": 6}
    )
    assert result["structured_response"].fields[0].activation_condition == ""
    assert any(isinstance(m, ToolMessage) and "前置" in m.text for m in result["messages"])
