"""推导借用请求剩余预算，但不能延长总时限，且原题假设不在子图边界丢失。"""

import json
from time import monotonic

import pytest

from datasheet_agent.agent import review
from datasheet_agent.agent.review_models import Evidence, Item
from datasheet_agent.agent.review_planning import ReviewPlan
from datasheet_agent.config import Settings


@pytest.mark.parametrize("remaining", [60, 10])
async def test_derivation_uses_remaining_request_time_and_keeps_original_assumptions(
    monkeypatch, remaining
):
    waits = []
    payloads = []

    class Agent:
        async def ainvoke(self, state, config):
            payloads.append(json.loads(state["messages"][0].text))
            return {
                "structured_response": {
                    "items": [
                        {
                            "task_id": "cmp",
                            "status": "supported",
                            "operation": "qualitative",
                            "source_item_ids": ["a:af", "b:bf"],
                            "conclusion": "按原题条件不保证可直接互换",
                            "conditions": [],
                        }
                    ]
                }
            }

    async def wait(coro, timeout):
        waits.append(timeout)
        return await coro

    monkeypatch.setattr(review, "create_agent", lambda **kwargs: Agent())
    monkeypatch.setattr(review.asyncio, "wait_for", wait)
    plan = ReviewPlan.model_validate(
        {
            "documents": [
                {"document_id": d, "plan": {"fields": [{"id": d + "f", "question": "interface"}]}}
                for d in ["a", "b"]
            ],
            "comparisons": [
                {
                    "id": "cmp",
                    "question": "Can these interfaces be directly substituted?",
                    "field_ids": ["af", "bf"],
                }
            ],
        }
    )
    docs = [
        {"document_id": d, "file_name": d + ".pdf", "sources": [{"brand_style": d}]}
        for d in ["a", "b"]
    ]
    items = [
        Item(
            id=f"{d}:{d}f",
            target=d,
            document_ids=[d],
            question="interface",
            status="supported",
            fact="protocol " + d,
            evidence_ids=["e" + d],
        )
        for d in ["a", "b"]
    ]
    evidence = [
        Evidence(
            id="e" + d,
            document_id=d,
            file_name=d + ".pdf",
            chunk_id="c" + d,
            quote="protocol " + d,
            page=1,
        )
        for d in ["a", "b"]
    ]
    question = "按原题指定共用电源等前提比较，不把供电相交当作接口互换。"
    result = await review.ReviewRuntime(Settings(_env_file=None), None, {}).aggregate_planned(
        {
            "review_plan": plan,
            "items": items,
            "evidence": evidence,
            "documents": docs,
            "question": question,
            "deadline": monotonic() + remaining,
        }
    )
    assert payloads[0]["original_question"] == question
    assert 0 < waits[0] <= min(45, remaining - 1)
    if remaining == 60:
        assert waits[0] > 18
    assert result["items"][-1].status == "supported"
