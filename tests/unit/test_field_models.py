import pytest
from pydantic import ValidationError

from datasheet_agent.agent.field_models import FieldAssessment, FieldResult, QuestionPlan
from datasheet_agent.agent.field_workflow import normalize_results, render_results


def plan():
    return QuestionPlan.model_validate(
        {
            "fields": [
                {"id": "direction", "question": "引脚方向"},
                {
                    "id": "vil",
                    "question": "输入低电平最大值",
                    "depends_on": ["direction"],
                    "activation_condition": "引脚为输入时",
                },
            ]
        }
    )


def finding(key="direction", **kwargs):
    return {
        "field_id": key,
        "question": "标签不由模型改写",
        "status": "supported",
        "fact": "输入",
        "conclusion": "",
        "conditions": [],
        "chunk_ids": ["chunk-a"],
        **kwargs,
    }


@pytest.mark.parametrize(
    "fields",
    [
        [{"id": "a", "question": "a"}, {"id": "a", "question": "b"}],
        [{"id": "a", "question": "a", "depends_on": ["absent"]}],
        [
            {"id": "a", "question": "a", "depends_on": ["b"]},
            {"id": "b", "question": "b", "depends_on": ["a"]},
        ],
        [{"id": "a", "question": "a", "activation_condition": "输入"}],
    ],
)
def test_invalid_plan_dependencies(fields):
    with pytest.raises(ValidationError):
        QuestionPlan(fields=fields)


def test_missing_field_is_visible_and_unknown_fields_do_not_count():
    result = normalize_results(
        plan(), FieldAssessment(items=[finding(), finding("unexpected")]), {"chunk-a"}
    )
    assert [r.field_id for r in result] == ["direction", "vil"]
    assert [r.status for r in result] == ["supported", "failed"]
    assert "输入低电平最大值：未完成" in render_results(result, [])


@pytest.mark.parametrize("chunks", [[], ["chunk-forged"]])
def test_supported_requires_actual_full_evidence(chunks):
    result = normalize_results(
        plan(), FieldAssessment(items=[finding(chunk_ids=chunks)]), {"chunk-a"}
    )
    assert result[0].status == "failed"
    assert result[0].fact == "" and not result[0].chunk_ids


def test_duplicate_submission_is_failed_without_hiding_other_fields():
    result = normalize_results(plan(), FieldAssessment(items=[finding(), finding()]), {"chunk-a"})
    assert all(r.status == "failed" for r in result)


def test_repair_only_returns_missing_field_and_retains_completed_dependency():
    before = [
        FieldResult(
            field_id="direction",
            question="引脚方向",
            status="supported",
            fact="输出",
            chunk_ids=["chunk-a"],
        )
    ]
    result = normalize_results(
        plan(),
        FieldAssessment(
            items=[
                finding(
                    "vil",
                    status="not_applicable",
                    fact="",
                    conclusion="已确认输出，跳过输入参数",
                    chunk_ids=[],
                )
            ]
        ),
        {"chunk-a"},
        before,
    )
    assert [r.status for r in result] == ["supported", "not_applicable"]


def test_not_applicable_requires_confirmed_dependency():
    result = normalize_results(
        plan(),
        FieldAssessment(
            items=[
                finding(
                    "vil",
                    status="not_applicable",
                    fact="",
                    conclusion="输入分支不适用",
                    chunk_ids=[],
                )
            ]
        ),
        set(),
    )
    assert result[1].status == "ambiguous"


def test_not_found_is_not_proof_of_absence():
    result = normalize_results(
        plan(),
        FieldAssessment(
            items=[
                finding(status="not_found", fact="功能不存在", conclusion="不存在", chunk_ids=[])
            ]
        ),
        set(),
    )
    assert result[0].fact == ""
    assert "不代表手册中不存在" in result[0].conclusion


def test_supported_child_cannot_bypass_unknown_parent():
    result = normalize_results(plan(), FieldAssessment(items=[finding("vil")]), {"chunk-a"})
    assert result[1].status == "ambiguous"


def test_uncertain_package_does_not_block_independent_register_fact():
    request = QuestionPlan(
        fields=[
            {"id": "package", "question": "目标封装"},
            {"id": "resolution", "question": "寄存器步长"},
            {"id": "applicable", "question": "目标是否适用", "depends_on": ["package"]},
        ]
    )
    result = normalize_results(
        request,
        FieldAssessment(
            items=[
                finding("package", status="ambiguous", fact="", chunk_ids=[]),
                finding("resolution", fact="0.0078125 °C / LSB"),
                finding("applicable", fact="适用"),
            ]
        ),
        {"chunk-a"},
    )
    assert [r.status for r in result] == ["ambiguous", "supported", "ambiguous"]


def test_structured_submission_can_omit_question_without_losing_original_label():
    original = QuestionPlan(fields=[{"id": "value", "question": "所需参数的最大值"}])
    answer = finding("value", fact="Max=4 V")
    answer.pop("question")
    result = normalize_results(original, FieldAssessment(items=[answer]), {"chunk-a"})
    assert result[0].status == "supported"
    assert result[0].question == "所需参数的最大值"


def test_explicit_unknown_fallback_can_use_completed_not_found_dependency():
    request = QuestionPlan.model_validate(
        {
            "fields": [
                {"id": "structure", "question": "输入级结构与内部上下拉"},
                {
                    "id": "category",
                    "question": "按题设归类",
                    "depends_on": ["structure"],
                    "activation_condition": "查证后仍无法确认结构时按题设归其他输入",
                    "accept_not_found_dependency": True,
                },
            ]
        }
    )
    result = normalize_results(
        request,
        FieldAssessment(
            items=[
                finding(
                    "structure",
                    status="not_found",
                    fact="",
                    conclusion="未找到结构信息",
                    chunk_ids=[],
                ),
                finding(
                    "category",
                    fact="pin1为选择输入",
                    conclusion="按题设归其他输入，未断言结构不存在",
                ),
            ]
        ),
        {"chunk-a"},
    )
    assert result[0].status == "not_found"
    assert result[1].status == "supported"


def test_unknown_direction_cannot_silently_skip_input_branch():
    result = normalize_results(
        plan(),
        FieldAssessment(
            items=[
                finding(status="not_found", fact="", conclusion="未找到方向", chunk_ids=[]),
                finding(
                    "vil",
                    status="not_applicable",
                    fact="",
                    conclusion="输入分支不适用",
                    chunk_ids=[],
                ),
            ]
        ),
        set(),
    )
    assert result[1].status == "ambiguous"


def test_unconfirmed_applicability_retains_cited_source_fact_with_explicit_qualification():
    result = normalize_results(
        plan(),
        FieldAssessment(
            items=[
                finding(
                    status="not_found", fact="16脚封装表的pin3是RESET输入", chunk_ids=["chunk-a"]
                ),
                finding("vil", status="not_found", fact="", chunk_ids=[]),
            ]
        ),
        {"chunk-a"},
    )
    assert result[0].fact == "16脚封装表的pin3是RESET输入"
    assert result[1].status == "ambiguous"
    text = render_results(result, [])
    assert "对目标的适用性待确认" in text
    assert "[chunk-a]" in text
    assert "不等于手册未提供参数" in text


def test_plan_supports_forward_dependency_and_preserves_display_order():
    question_plan = QuestionPlan(fields=list(reversed(plan().fields)))
    result = normalize_results(
        question_plan,
        FieldAssessment(items=[finding(), finding("vil", fact="Max0.3VCC")]),
        {"chunk-a"},
    )
    assert [r.field_id for r in result] == ["vil", "direction"]
    assert all(r.status == "supported" for r in result)
