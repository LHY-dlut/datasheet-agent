"""多册模板只作用于当前轮，不能悄悄改掉单册基线提示词。"""

from typing import Any

from fastmcp import FastMCP
from langchain.mcp import MCPAdapter
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, HumanMessage
from pydantic import Field

from datasheet_agent.agent import chat
from datasheet_agent.agent.review_synthesis import ANSWER_FORMAT_PROMPT
from datasheet_agent.agent.source_policy import INPUT_CLASSIFICATION_POLICY
from datasheet_agent.config import Settings


class Model(FakeMessagesListChatModel):
    prompts: list[str] = Field(default_factory=list)

    def bind_tools(self, tools: Any, **kwargs: Any) -> Any:
        return self

    async def _agenerate(self, messages, **kwargs):
        self.prompts.append(messages[0].text)
        return await super()._agenerate(messages, **kwargs)


async def test_input_classification_uses_shared_policy_then_plain_question_restores_base(
    monkeypatch,
):
    mcp = FastMCP("classification-routing")

    @mcp.tool
    def get_evidence(chunk_id: str):
        return {"chunk_id": chunk_id, "content": "fixture"}

    model = Model(
        responses=[
            AIMessage(content="fixture classification"),
            AIMessage(content="fixture ordinary"),
        ]
    )
    monkeypatch.setattr(chat, "MCPAdapter", lambda _: MCPAdapter(mcp))
    monkeypatch.setattr(chat, "init_chat_model", lambda **kwargs: model)
    graph = await chat.build_graph(
        Settings(_env_file=None, llm_url="http://example.invalid/v1", llm_model="fixture")
    )
    await graph.ainvoke(
        {
            "messages": [
                HumanMessage(content="请按题设a/b/c/e分类管脚输入类型，CMOS结构未确认时归其他输入")
            ]
        }
    )
    await graph.ainvoke({"messages": [HumanMessage(content="供电电压是多少？")]})
    assert INPUT_CLASSIFICATION_POLICY in model.prompts[0]
    assert model.prompts[1] == chat.system_prompt()


async def test_multi_turn_gets_template_then_single_turn_restores_original_prompt(monkeypatch):
    mcp = FastMCP("format-routing")

    @mcp.tool
    def get_evidence(chunk_id: str, expected_document_id: str):
        return {
            "document_id": expected_document_id,
            "evidence": {
                "chunk_id": chunk_id,
                "content": "仅测试工具调用，不是器件事实",
            },
        }

    model = Model(
        responses=[
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "get_evidence",
                        "args": {"chunk_id": "c" + doc, "expected_document_id": doc},
                        "id": doc,
                        "type": "tool_call",
                    }
                    for doc in ["a", "b"]
                ],
            ),
            AIMessage(content="多册占位输出"),
            AIMessage(content="单册占位输出"),
        ]
    )
    monkeypatch.setattr(chat, "MCPAdapter", lambda _: MCPAdapter(mcp))
    monkeypatch.setattr(chat, "init_chat_model", lambda **kwargs: model)
    graph = await chat.build_graph(
        Settings(_env_file=None, llm_url="http://model.test/v1", llm_model="test")
    )
    first = await graph.ainvoke({"messages": [HumanMessage(content="比较两份手册")]})
    assert model.prompts[0] == chat.system_prompt()
    assert model.prompts[1] == chat.system_prompt() + ANSWER_FORMAT_PROMPT
    await graph.ainvoke(
        {"messages": [*first["messages"], HumanMessage(content="只看document_id=a")]}
    )
    assert model.prompts[-1] == chat.system_prompt()
