"""Check ChatOpenAI forwarding and treatment of the custom reasoning field."""

import json

import httpx
import pytest
from langchain.chat_models import init_chat_model


@pytest.mark.parametrize("stream", [False, True], ids=["nonstream", "stream"])
@pytest.mark.parametrize(
    "extra_body", [{}, {"reasoning_split": True}, {"thinking": {"type": "disabled"}}]
)
async def test_openai_client_forwards_options_and_keeps_answer_clean(stream, extra_body) -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        for key, value in extra_body.items():
            assert body[key] == value
        if "reasoning_split" not in extra_body:
            assert "reasoning_split" not in body
        assert body.get("stream", False) is stream
        message = {"role": "assistant", "content": "391", "reasoning_content": "test-reasoning"}
        response = {
            "id": "chatcmpl-test",
            "model": "test-model",
            "created": 1,
            "choices": [{"index": 0, "message": message, "finish_reason": "stop"}],
        }
        if stream:
            response["choices"] = [{"index": 0, "delta": message, "finish_reason": None}]
            return httpx.Response(
                200,
                headers={"Content-Type": "text/event-stream"},
                text="data: " + json.dumps(response) + "\n\ndata: [DONE]\n\n",
            )
        return httpx.Response(200, json=response)

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        model = init_chat_model(
            model="test-model",
            model_provider="openai",
            api_key="test-key",
            base_url="https://model.test/v1",
            http_async_client=client,
            extra_body=extra_body,
        )
        if stream:
            chunks = [chunk async for chunk in model.astream("计算 17 * 23")]
            content = "".join(chunk.content for chunk in chunks)
            extra = [chunk.additional_kwargs for chunk in chunks]
        else:
            result = await model.ainvoke("计算 17 * 23")
            content = result.content
            extra = [result.additional_kwargs]
    assert content == "391"
    # Generic ChatOpenAI currently discards the provider's custom reasoning field.
    assert all("reasoning_content" not in item for item in extra)
