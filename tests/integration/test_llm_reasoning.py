"""Opt-in probes of reasoning separation on the configured model endpoint.

Run: DATASHEET_TEST_LIVE_LLM=1 uv run pytest tests/integration/test_llm_reasoning.py -rA
"""

import json
import os
from typing import Any

import httpx
import pytest

from datasheet_agent.config import get_settings

pytestmark = pytest.mark.skipif(
    os.environ.get("DATASHEET_TEST_LIVE_LLM") != "1",
    reason="真实模型探测需显式设置 DATASHEET_TEST_LIVE_LLM=1",
)


@pytest.mark.parametrize("stream", [False, True], ids=["nonstream", "stream"])
@pytest.mark.parametrize("split", [False, True], ids=["default", "reasoning-split"])
async def test_live_reasoning_separation(
    stream: bool,
    split: bool,
    record_property: Any,
) -> None:
    settings = get_settings()
    assert settings.llm_url and settings.llm_model and settings.llm_api_key
    payload: dict[str, Any] = {
        "model": settings.llm_model,
        "messages": [{"role": "user", "content": "17乘以23是多少？请只回复结果。"}],
        "max_tokens": 512,
        "stream": stream,
    }
    if split:
        payload["reasoning_split"] = True
    headers = {"Authorization": f"Bearer {settings.llm_api_key.get_secret_value()}"}
    url = str(settings.llm_url).rstrip("/") + "/chat/completions"
    parts = []
    client = httpx.AsyncClient(timeout=settings.llm_request_timeout_seconds)
    async with client, client.stream("POST", url, headers=headers, json=payload) as response:
        assert response.status_code == 200, (await response.aread()).decode()
        if stream:
            async for line in response.aiter_lines():
                if not line.startswith("data:"):
                    continue
                event = line[5:].strip()
                if event == "[DONE]":
                    break
                data = json.loads(event)
                assert "error" not in data, data.get("error")
                parts.extend(choice.get("delta", {}) for choice in data.get("choices", []))
        else:
            data = json.loads(await response.aread())
            parts.append(data["choices"][0]["message"])
    content = "".join(part.get("content") or "" for part in parts)
    reasoning = "".join(part.get("reasoning_content") or "" for part in parts)
    fields = sorted({key for part in parts for key in part})
    summary = {
        "fields": fields,
        "content": content,
        "reasoning_chars": len(reasoning),
        "inline_think": "<think>" in content,
    }
    record_property("response_summary", json.dumps(summary, ensure_ascii=False))
    print(json.dumps(summary, ensure_ascii=False))
    assert "391" in content
    if split:
        assert reasoning.strip(), "reasoning_split=true 未返回独立 reasoning_content"
        assert "<think>" not in content and "</think>" not in content
