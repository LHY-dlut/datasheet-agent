import pytest

from datasheet_agent.agent.review_planning import ReviewPlan


def shared_payload():
    return {
        "documents": [{"document_id": f"d{i}", "plan": None} for i in range(6)],
        "shared_plan": {
            "fields": [
                {"id": "kind", "question": "是否为电平转换器", "evidence_group": "function"},
                {
                    "id": "levels",
                    "question": "信号引脚与电平",
                    "depends_on": ["kind"],
                    "activation_condition": "确认为电平转换器时",
                    "evidence_group": "electrical",
                },
            ]
        },
    }


def test_shared_questions_expand_to_independent_document_ids_and_dependencies():
    plan = ReviewPlan.model_validate(shared_payload())
    ids = [f.id for doc in plan.documents for f in doc.resolved_plan.fields]
    assert len(ids) == len(set(ids)) == 12
    for doc in plan.documents:
        first, second = doc.resolved_plan.fields
        assert second.depends_on == [first.id]
        assert first.question == "是否为电平转换器"
    plan.documents[0].resolved_plan.fields[0].question = "changed"
    assert plan.documents[1].resolved_plan.fields[0].question == "是否为电平转换器"
    assert plan.shared_plan.fields[0].question == "是否为电平转换器"


def test_expanded_shared_plan_roundtrips_without_double_prefixing():
    plan = ReviewPlan.model_validate(shared_payload())
    assert ReviewPlan.model_validate(plan.model_dump()).model_dump() == plan.model_dump()


def test_missing_template_and_unscoped_shared_comparisons_are_rejected():
    with pytest.raises(ValueError, match="无共享模板"):
        ReviewPlan.model_validate({"documents": [{"document_id": "d1"}]})
    with pytest.raises(ValueError, match="跨册推导"):
        ReviewPlan.model_validate(
            {
                **shared_payload(),
                "comparisons": [{"id": "compare", "question": "compare", "field_ids": ["kind"]}],
            }
        )
