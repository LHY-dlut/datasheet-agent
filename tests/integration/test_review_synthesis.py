"""Exercise model attribution and synthesis through the real review graph."""

from time import monotonic

import pytest
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage
from langchain_core.tools import StructuredTool

from datasheet_agent.agent.review import ReviewRuntime
from datasheet_agent.agent.review_models import Evidence, Item
from datasheet_agent.config import Settings


class ToolCallingModel(FakeMessagesListChatModel):
    def bind_tools(self, *args, **kwargs):
        return self


def synthesis_message(*groups):
    return AIMessage(
        content="",
        tool_calls=[
            {
                "name": "ReviewSynthesis",
                "id": "summary",
                "args": {"groups": list(groups)},
            }
        ],
    )


def group(*item_ids, text="Vgs(th) 最大值均为 1.5 V，条件：VDS=VGS、ID=250 µA。", conflict=False):
    return {"item_ids": list(item_ids), "text": text, "conflict": conflict}


def state(*, second_status="supported", same_target=False):
    items = [
        Item(
            id=f"d{i}:item-1",
            target="MOS-A" if i == 1 or same_target else "MOS-B",
            document_ids=[f"d{i}"],
            question="Vgs(th) 最大值",
            status=status,
            fact="Max=1.5 V" if status == "supported" else "",
            conclusion="" if status == "supported" else "未完成查证",
            conditions=["VDS=VGS", "ID=250 µA"] if status == "supported" else [],
            evidence_ids=[f"d{i}:c1"] if status == "supported" else [],
        )
        for i, status in [(1, "supported"), (2, second_status)]
    ]
    return {
        "question": "030000000001 Vgs(th) 最大值是多少？",
        "deadline": monotonic() + 30,
        "documents": [{"document_id": f"d{i}", "file_name": f"{i}.pdf"} for i in (1, 2)],
        "items": items,
        "evidence": [
            Evidence(
                id=f"d{i}:c1",
                document_id=f"d{i}",
                file_name=f"{i}.pdf",
                chunk_id="c1",
                quote="原始完整正文",
                page=i,
            )
            for i in (1, 2)
            if items[i - 1].status == "supported"
        ],
        "answer": "逐手册回退答案",
        "warnings": [],
    }


async def aggregate(runtime, input_state):
    result = await runtime.aggregate(input_state)
    return runtime.finalize({**input_state, **result})["response"]


async def test_common_conclusion_merges_and_keeps_models_sources_and_raw_evidence():
    runtime = ReviewRuntime(
        Settings(_env_file=None),
        ToolCallingModel(responses=[synthesis_message(group("d1:item-1", "d2:item-1"))]),
        {},
    )
    input_state = state()
    response = await aggregate(runtime, input_state)
    assert response.status == "answered"
    assert response.answer.count("1.5 V") == 1
    assert "MOS-A、MOS-B" in response.answer
    assert "1.pdf，第 1 页" in response.answer and "2.pdf，第 2 页" in response.answer
    assert response.items == input_state["items"]
    assert response.evidence == input_state["evidence"]


async def test_model_and_condition_differences_remain_separate():
    runtime = ReviewRuntime(
        Settings(_env_file=None),
        ToolCallingModel(
            responses=[
                synthesis_message(
                    group("d1:item-1", text="Vgs(th) Max=1.5 V，ID=250 µA。"),
                    group("d2:item-1", text="Vgs(th) Max=2.0 V，ID=1 mA。"),
                )
            ]
        ),
        {},
    )
    input_state = state()
    input_state["items"][1].fact = "Max=2.0 V"
    input_state["items"][1].conditions = ["ID=1 mA"]
    response = await aggregate(runtime, input_state)
    assert response.status == "answered"
    assert (
        "MOS-A" in response.answer
        and "Max=1.5 V" in response.answer
        and "ID=250 µA" in response.answer
    )
    assert (
        "MOS-B" in response.answer
        and "Max=2.0 V" in response.answer
        and "ID=1 mA" in response.answer
    )
    assert "不可直接比较" in response.answer


async def test_same_model_conflict_is_reported_as_partial():
    runtime = ReviewRuntime(
        Settings(_env_file=None),
        ToolCallingModel(
            responses=[
                synthesis_message(
                    group(
                        "d1:item-1",
                        "d2:item-1",
                        text="来源冲突：分别为 1.5 V 和 2 V。",
                        conflict=True,
                    )
                )
            ]
        ),
        {},
    )
    input_state = state(same_target=True)
    input_state["items"][1].fact = "Max=2 V"
    response = await aggregate(runtime, input_state)
    assert response.status == "partial"
    assert "来源冲突" in response.answer
    assert "冲突" in response.warnings[0]
    assert len(response.evidence) == 2


@pytest.mark.parametrize("status", ["failed", "not_found", "ambiguous", "not_applicable"])
async def test_unsolved_items_cannot_be_omitted_or_promoted_by_synthesis(status):
    runtime = ReviewRuntime(
        Settings(_env_file=None),
        ToolCallingModel(
            responses=[synthesis_message(group("d1:item-1", text="Vgs(th) Max=1.5 V。"))]
        ),
        {},
    )
    response = await aggregate(runtime, state(second_status=status))
    assert response.items[1].status == status
    assert "MOS-B" in response.answer and "未完成查证" in response.answer
    assert response.status == ("answered" if status == "not_applicable" else "partial")


@pytest.mark.parametrize(
    "groups",
    [
        [group("d1:item-1")],
        [group("d1:item-1", "d2:item-1", "unknown")],
        [group("d1:item-1", "d2:item-1"), group("d1:item-1")],
    ],
)
async def test_invalid_synthesis_preserves_original_items_and_fallback(groups):
    runtime = ReviewRuntime(
        Settings(_env_file=None), ToolCallingModel(responses=[synthesis_message(*groups)]), {}
    )
    input_state = state()
    response = await aggregate(runtime, input_state)
    assert response.status == "answered"
    assert "MOS-A、MOS-B" in response.answer
    assert "1.pdf，第 1 页" in response.answer and "2.pdf，第 2 页" in response.answer
    assert response.items == input_state["items"]
    assert response.evidence == input_state["evidence"]
    assert not response.warnings


async def test_synthesis_timeout_preserves_facts_without_starting_model():
    runtime = ReviewRuntime(Settings(_env_file=None), None, {})
    input_state = state()
    input_state["deadline"] = monotonic() - 1
    result = await runtime.aggregate(input_state)
    response = runtime.finalize({**input_state, **result})["response"]
    assert response.status == "answered"
    assert "MOS-A、MOS-B" in response.answer
    assert result["synthesis_trace"]["reason"] == "short_deadline"


async def test_large_results_and_failed_manual_render_without_model():
    runtime = ReviewRuntime(Settings(_env_file=None), None, {})
    input_state = state()
    source = input_state["items"][0]
    extra = [
        source.model_copy(update={"id": f"extra-{i}", "question": f"参数{i}"}) for i in range(17)
    ]
    input_state["items"].extend(extra)
    input_state["items"][1].conditions = ["ID=1 mA"]
    input_state["items"][1].question = "SCL VIL"
    input_state["items"][0].question = "SDA VIL"
    input_state["items"].append(
        Item(
            id="d3:fail",
            target="MOS-C",
            document_ids=["d3"],
            question="引脚1",
            status="failed",
            conclusion="查证超时",
        )
    )
    input_state["warnings"] = ["未覆盖附件：D.pdf"]
    result = await runtime.aggregate(input_state)
    response = runtime.finalize({**input_state, **result})["response"]
    assert response.status == "partial"
    assert result["synthesis_trace"]["reason"] == "large_result"
    assert "### VIL" in response.answer and "**MOS-A · SDA VIL**" in response.answer
    assert "**MOS-B · SCL VIL**" in response.answer
    assert "MOS-A、MOS-B" not in response.answer
    assert all(item.question in response.answer for item in extra)
    assert "查证超时" in response.answer and "D.pdf" in response.answer
    assert response.items == input_state["items"]
    assert response.evidence == input_state["evidence"]


async def test_model_cannot_merge_similar_values_with_different_test_conditions():
    runtime = ReviewRuntime(
        Settings(_env_file=None),
        ToolCallingModel(responses=[synthesis_message(group("d1:item-1", "d2:item-1"))]),
        {},
    )
    input_state = state()
    input_state["items"][1].conditions = ["ID=1 mA"]
    result = await runtime.aggregate(input_state)
    assert result["synthesis_trace"]["reason"] == "ValueError"
    assert "MOS-A、MOS-B" not in result["answer"]
    assert "ID=250 µA" in result["answer"] and "ID=1 mA" in result["answer"]


async def test_numbers_without_conditions_remain_separate():
    runtime = ReviewRuntime(Settings(_env_file=None), None, {})
    input_state = state()
    input_state["deadline"] = monotonic() - 1
    for item in input_state["items"]:
        item.conditions = []
    result = await runtime.aggregate(input_state)
    assert "MOS-A、MOS-B" not in result["answer"]
    assert result["answer"].count("1.5 V") == 2


async def test_full_graph_keeps_srm_model_context_and_synthesizes():
    calls = []

    async def resolve_datasheet(component_code: str) -> dict:
        return {
            "candidates": [
                {
                    "file_name": f"{i}.pdf",
                    "file_type": "PDF",
                    "brand_style": model,
                    "material_code": component_code,
                    "item_uuid": f"srm-{i}",
                }
                for i, model in [(1, "MOS-A"), (2, "MOS-B")]
            ]
        }

    async def ingest_datasheet(component_code: str, file_name: str) -> dict:
        return {"document_id": f"d{file_name[0]}", "status": "ready"}

    async def get_evidence(chunk_id: str, expected_document_id: str) -> dict:
        calls.append((chunk_id, expected_document_id))
        return {
            "document_id": expected_document_id,
            "evidence": {
                "chunk_id": chunk_id,
                "content": "Max=1.5 V; ID=250 µA",
                "page": 2,
            },
        }

    responses = []
    for i in (1, 2):
        responses.extend(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "get_evidence",
                            "id": f"read-{i}",
                            "args": {"chunk_id": "c1", "expected_document_id": f"d{i}"},
                        }
                    ],
                ),
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "DocumentAssessment",
                            "id": f"assessment-{i}",
                            "args": {
                                "items": [
                                    {
                                        "question": "Vgs(th) 最大值",
                                        "status": "supported",
                                        "fact": "Max=1.5 V",
                                        "conclusion": "",
                                        "conditions": ["ID=250 µA"],
                                        "chunk_ids": ["c1"],
                                    }
                                ]
                            },
                        }
                    ],
                ),
            ]
        )
    responses.append(synthesis_message(group("d1:item-1", "d2:item-1")))
    model = ToolCallingModel(responses=responses)
    tools = [
        StructuredTool.from_function(coroutine=fn, description=fn.__name__)
        for fn in (resolve_datasheet, ingest_datasheet, get_evidence)
    ]
    runtime = ReviewRuntime(
        Settings(_env_file=None, review_planning_enabled=False), model, {t.name: t for t in tools}
    )
    result = await runtime.graph().ainvoke(
        {
            "question": "030000000001 Vgs(th) 最大值？",
            "component_code": "030000000001",
            "deadline": monotonic() + 30,
        }
    )
    response = result["response"]
    assert response.status == "answered"
    assert [item.target for item in response.items] == ["MOS-A", "MOS-B"]
    assert "MOS-A、MOS-B" in response.answer and response.answer.count("1.5 V") == 1
    assert calls == [("c1", "d1"), ("c1", "d2")]
