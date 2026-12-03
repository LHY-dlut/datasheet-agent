"""Exercise GPT tool calls through the real LangChain Responses transport, offline."""

import json

import httpx
from langchain.agents import create_agent
from langchain.chat_models import init_chat_model
from langchain_core.tools import tool


async def test_gpt_agent_completes_responses_tool_round_trip():
    requests = []
    executed = []

    @tool
    def read_manual() -> str:
        """Read a known value from a manual."""
        executed.append(True)
        return "VIH min 1.2 V, VCC=3.3 V, page 3"

    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/responses"
        body = json.loads(request.content)
        requests.append(body)
        assert "reasoning_split" not in body and "thinking" not in body
        assert "temperature" not in body
        assert body["model"] == "gpt-6.2-sol"
        if len(requests) == 1:
            output = [
                {
                    "type": "function_call",
                    "id": "fc_test",
                    "call_id": "call_test",
                    "name": "read_manual",
                    "arguments": "{}",
                    "status": "completed",
                }
            ]
        else:
            assert any(item.get("type") == "function_call_output" for item in body["input"])
            output = [
                {
                    "type": "message",
                    "id": "msg_test",
                    "role": "assistant",
                    "status": "completed",
                    "content": [
                        {"type": "output_text", "text": "VIH min 1.2 V", "annotations": []}
                    ],
                }
            ]
        return httpx.Response(
            200,
            json={
                "id": f"resp_test_{len(requests)}",
                "object": "response",
                "created_at": 1,
                "model": "gpt-6.2-sol",
                "status": "completed",
                "output": output,
                "parallel_tool_calls": True,
                "error": None,
                "incomplete_details": None,
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        model = init_chat_model(
            model="gpt-6.2-sol",
            model_provider="openai",
            api_key="test-key",
            base_url="https://model.test/v1",
            http_async_client=client,
            max_tokens=8192,
            extra_body={},
        )
        graph = create_agent(model=model, tools=[read_manual])
        result = await graph.ainvoke({"messages": [{"role": "user", "content": "Read VIH"}]})
    assert executed == [True]
    assert len(requests) == 2
    assert result["messages"][-1].text == "VIH min 1.2 V"
