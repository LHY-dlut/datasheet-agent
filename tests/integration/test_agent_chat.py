"""Exercise tool calls and conversation checkpoints in the minimal agent."""

from typing import Any

import pytest
from fastmcp import FastMCP
from langchain.mcp import MCPAdapter
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.checkpoint.memory import InMemorySaver

from datasheet_agent.agent import chat
from datasheet_agent.config import Settings


class ToolCallingModel(FakeMessagesListChatModel):
    def bind_tools(self, tools: Any, **kwargs: Any) -> Any:
        return self


@pytest.mark.parametrize(
    "extra_body", [{}, {"reasoning_split": True}, {"thinking": {"type": "disabled"}}]
)
async def test_agent_calls_mcp_tool_and_preserves_conversation(
    monkeypatch: pytest.MonkeyPatch,
    extra_body: dict[str, Any],
) -> None:
    server = FastMCP("test-knowledge-base")
    calls = []

    @server.tool
    def search_evidence(document_id: str, question: str) -> str:
        calls.append((document_id, question))
        return "第 3 页：VIH min 1.2 V，VCC=3.3 V"

    model = ToolCallingModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "search_evidence",
                        "args": {"document_id": "doc-1", "question": "VIH 最小值"},
                        "id": "call-1",
                        "type": "tool_call",
                    }
                ],
            ),
            AIMessage(content="VIH 最小值 1.2 V，VCC=3.3 V（第 3 页）。"),
            AIMessage(content="刚才查询的手册是 doc-1。"),
        ]
    )
    targets = []

    def adapter(target: Any) -> MCPAdapter:
        targets.append(target)
        return MCPAdapter(server)

    monkeypatch.setattr(chat, "MCPAdapter", adapter)

    def init_model(**kwargs: Any) -> ToolCallingModel:
        assert kwargs["extra_body"] == extra_body
        return model

    monkeypatch.setattr(chat, "init_chat_model", init_model)
    monkeypatch.setattr(
        chat,
        "get_settings",
        lambda: Settings(
            _env_file=None,
            llm_url="http://model.test/v1",
            llm_model="test-model",
            llm_extra_body=extra_body,
            agent_mcp_url=None,
        ),
    )
    graph = (await chat.create_graph()).copy(update={"checkpointer": InMemorySaver()})
    config = {"configurable": {"thread_id": "chat"}}
    updates = [
        item
        async for item in graph.astream(
            {"messages": [HumanMessage(content="查询 doc-1 的 VIH 最小值")]},
            config,
            stream_mode="updates",
        )
    ]
    assert any("tools" in item for item in updates)
    state = (await graph.aget_state(config)).values
    assert calls == [("doc-1", "VIH 最小值")]
    assert any(isinstance(message, ToolMessage) for message in state["messages"])
    assert "1.2 V" in state["messages"][-1].content
    result = await graph.ainvoke(
        {"messages": [HumanMessage(content="刚才用了哪本手册？")]},
        config,
    )
    assert len(result["messages"]) == 6
    assert "doc-1" in result["messages"][-1].content
    assert targets[0]["mcpServers"]["datasheet"]["args"][-1] == "datasheet-agent-mcp"


async def test_missing_model_config_fails_before_connecting_mcp(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        chat,
        "get_settings",
        lambda: Settings(
            _env_file=None,
            llm_url=None,
            llm_model=None,
        ),
    )
    with pytest.raises(ValueError, match="DATASHEET_LLM_URL"):
        await chat.create_graph()


async def test_ask_http_calls_chat_agent_with_mcp_tools(monkeypatch, tmp_path, database) -> None:
    from datetime import datetime, timezone

    import httpx

    from datasheet_agent.domain import Document, DocumentStatus
    from datasheet_agent.ingestion.repository import DocumentRepository
    from datasheet_agent.main import create_app

    server = FastMCP("ask-test")
    calls = []

    @server.tool
    def search_evidence(document_id: str, question: str) -> str:
        calls.append((document_id, question))
        return "第3页：VIH min 1.2 V，VCC=3.3 V"

    model = ToolCallingModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "search_evidence",
                        "args": {"document_id": "doc-1", "question": "VIH"},
                        "id": "call-1",
                        "type": "tool_call",
                    }
                ],
            ),
            AIMessage(content="VIH最小值1.2 V，VCC=3.3 V（第3页）。"),
        ]
    )
    monkeypatch.setattr(chat, "MCPAdapter", lambda target: MCPAdapter(server))
    monkeypatch.setattr(chat, "init_chat_model", lambda **kwargs: model)
    settings = Settings(
        _env_file=None,
        environment="test",
        mineru_url=None,
        elasticsearch_url=None,
        embedding_url=None,
        llm_url="http://model.test/v1",
        llm_model="test-model",
    )
    repository = DocumentRepository(database)
    repository.initialize()
    now = datetime.now(timezone.utc)
    repository.create_document(
        Document(
            document_id="doc-1",
            sha256="a" * 64,
            source_name="manual.pdf",
            source_path=tmp_path / "manual.pdf",
            source_type="pdf",
            status=DocumentStatus.READY,
            created_at=now,
            updated_at=now,
        )
    )
    app = create_app(settings)
    app.state.repository = repository
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post(
            "/v1/ask", json={"question": "document_id=doc-1 的 VIH最小值？"}
        )
    assert response.status_code == 200
    assert response.json() == {
        "answer": "VIH最小值1.2 V，VCC=3.3 V（第3页）。",
    }
    assert calls == [("doc-1", "VIH")]
