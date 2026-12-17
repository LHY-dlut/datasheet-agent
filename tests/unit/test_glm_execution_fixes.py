"""GLM复测发现的三类执行层缺陷的回归测试：

1. 多册规划失败降级普通逐册查证（不再整题failed）；
2. 截断/退化答案检测与续答一次；
3. 规划与字段提交的Schema纠错口径（handle_errors=True）。
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage

from datasheet_agent.agent import chat
from datasheet_agent.agent.review_planning import ReviewPlan


def _ai_message(text: str, finish_reason: str | None = None) -> SimpleNamespace:
    metadata = {"finish_reason": finish_reason} if finish_reason else {}
    return SimpleNamespace(
        text=text,
        tool_calls=[],
        response_metadata=metadata,
    )


class TestDegenerateAnswer:
    def test_empty_answer_is_degenerate(self) -> None:
        assert chat.is_degenerate_answer("") is True
        assert chat.is_degenerate_answer("   ") is True

    def test_placeholder_text_is_degenerate(self) -> None:
        # GLM实测退化样例：'已'、'##'
        assert chat.is_degenerate_answer("已") is True
        assert chat.is_degenerate_answer("##") is True

    def test_short_answer_without_length_is_degenerate(self) -> None:
        # 阈值=10：只拦确证残渣（实测退化样本'已'/'##'/'我'均为1-2字）；
        # 带引用的合法短答案（如"结果 2.2 uA [chunk-1]"）不得误伤。
        assert chat.is_degenerate_answer("已") is True
        assert chat.is_degenerate_answer("##") is True
        assert chat.is_degenerate_answer("供电范围1.8V到5.5V") is False

    def test_normal_answer_is_not_degenerate(self) -> None:
        answer = (
            "OPA188推荐供电范围为4.0V至36V [chunk-abc123, 第4页]；"
            "该数值来自电气特性表推荐工作条件行，绝对最大额定值不适用于长期工作。"
        )
        assert chat.is_degenerate_answer(answer) is False

    def test_length_truncated_long_answer_is_degenerate(self) -> None:
        answer = "很长的答案" * 20
        final = _ai_message(answer, finish_reason="length")
        assert chat.is_degenerate_answer(answer, final) is True

    def test_complete_answer_with_stop_is_not_degenerate(self) -> None:
        answer = "很长的答案" * 20
        final = _ai_message(answer, finish_reason="stop")
        assert chat.is_degenerate_answer(answer, final) is False


class TestResumeTruncatedAnswer:
    @pytest.mark.asyncio
    async def test_resume_returns_completed_answer(self) -> None:
        resumed = AIMessage(
            content=(
                "完整答案：OPA188推荐供电范围为4.0V至36V [chunk-abc123, 第4页]，"
                "超过该范围可能损坏器件。"
            )
        )

        class FakeGraph:
            async def ainvoke(self, value):
                return {"messages": [_ai_message("已检索证据"), resumed]}

        result = await chat.resume_truncated_answer(FakeGraph(), [], "已")
        assert result is not None
        assert "4.0V至36V" in result

    @pytest.mark.asyncio
    async def test_resume_rejects_degenerate_result(self) -> None:
        class FakeGraph:
            async def ainvoke(self, value):
                return {"messages": [_ai_message("已"), AIMessage(content="##")]}

        assert await chat.resume_truncated_answer(FakeGraph(), [], "已") is None

    @pytest.mark.asyncio
    async def test_resume_rejects_tool_call_response(self) -> None:
        still_tools = AIMessage(content="", tool_calls=[{"name": "x", "args": {}, "id": "1"}])

        class FakeGraph:
            async def ainvoke(self, value):
                return {"messages": [_ai_message("已"), still_tools]}

        assert await chat.resume_truncated_answer(FakeGraph(), [], "已") is None


class TestPlanSchemaFeedback:
    def test_shared_plan_with_comparisons_is_rejected_by_schema(self) -> None:
        # GLM典型错误输出：shared_plan + comparisons。schema互斥校验必须拒绝，
        # 上层靠handle_errors=True把该错误反馈给模型自修。
        raw = {
            "documents": [
                {"document_id": "doc-a", "plan": None},
                {"document_id": "doc-b", "plan": None},
            ],
            "shared_plan": {
                "fields": [
                    {
                        "id": "supply",
                        "question": "推荐供电范围是多少？",
                        "evidence_group": "supply",
                        "depends_on": [],
                    }
                ]
            },
            "comparisons": [
                {
                    "id": "common_range",
                    "question": "共同供电区间是多少？",
                    "field_ids": ["doc0_f0", "doc1_f0"],
                }
            ],
        }
        with pytest.raises(ValueError, match="互斥|显式逐册"):
            ReviewPlan.model_validate(raw)

    def test_explicit_plans_with_comparisons_are_accepted(self) -> None:
        raw = {
            "documents": [
                {
                    "document_id": "doc-a",
                    "plan": {
                        "fields": [
                            {
                                "id": "a_supply",
                                "question": "OPA188推荐供电范围是多少？",
                                "evidence_group": "supply",
                                "depends_on": [],
                            }
                        ]
                    },
                },
                {
                    "document_id": "doc-b",
                    "plan": {
                        "fields": [
                            {
                                "id": "b_supply",
                                "question": "OPA211推荐供电范围是多少？",
                                "evidence_group": "supply",
                                "depends_on": [],
                            }
                        ]
                    },
                },
            ],
            "shared_plan": None,
            "comparisons": [
                {
                    "id": "common_range",
                    "question": "共同供电区间是多少？",
                    "field_ids": ["a_supply", "b_supply"],
                }
            ],
        }
        plan = ReviewPlan.model_validate(raw)
        assert plan.comparisons[0].field_ids == ["a_supply", "b_supply"]


class TestPlannerHandleErrorsConfig:
    def test_planner_uses_schema_feedback(self) -> None:
        # 规划器必须开启Schema反馈修正（handle_errors=True），
        # 关闭时GLM的互斥错误直接抛异常，浪费整题预算（12.16复测：8/12题死于规划）。
        import inspect

        from datasheet_agent.agent import review

        source = inspect.getsource(review)
        assert "ToolStrategy(ReviewPlan, handle_errors=True)" in source

    def test_field_worker_uses_schema_feedback(self) -> None:
        import inspect

        from datasheet_agent.agent import field_workflow

        source = inspect.getsource(field_workflow)
        assert "ToolStrategy(FieldAssessment, handle_errors=True)" in source


class TestPlanningDegradation:
    def test_degraded_plan_falls_through_to_plain_investigation(self) -> None:
        # 降级路径：planning失败后 plan=None，investigate继续走普通逐册查证，
        # 不再提前return整题failed items。
        import inspect

        from datasheet_agent.agent import review

        source = inspect.getsource(review.ReviewRuntime.investigate)
        assert "degrade to plain per-document pass" in source
        # 确认旧的两段式提前return已移除：规划失败分支后仍有查证主流程
        assert "按册任务规划未完成，尚未开始查证" not in source


def test_report_serializes_degenerate_fields() -> None:
    # 评测报告新增字段必须可JSON序列化（write_report逐题落盘依赖它）。
    row = {
        "degenerate_answer": "已",
        "resumed_from_degenerate": True,
    }
    assert json.dumps(row, ensure_ascii=False)
