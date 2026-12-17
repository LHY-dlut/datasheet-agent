"""保留原业务规则，同时用分派字段和文档范围控制子图任务。"""

import json
from time import monotonic

from datasheet_agent.agent.field_models import FieldResult, QuestionPlan
from datasheet_agent.agent.review import ReviewRuntime
from datasheet_agent.config import Settings


async def test_assigned_document_worker_receives_original_classification_rules(monkeypatch):
    from datasheet_agent.agent import field_workflow

    recorded = []

    class Worker:
        async def investigate_fields(self, state):
            recorded.append(state)
            return {
                "field_results": [
                    FieldResult(
                        field_id="assigned",
                        question="本册输入类型",
                        status="not_found",
                        conclusion="fixture",
                    )
                ],
                "messages": [],
                "task_trace": [],
            }

    monkeypatch.setattr(field_workflow, "make_field_runtime", lambda *args: Worker())
    question = (
        "比较型号A与B。a类带上拉，b类带下拉，e为其他输入且结构未知时兜底；"
        "只有确认非电平转换才跳过。"
    )
    runtime = ReviewRuntime(Settings(_env_file=None), None, {})
    result = await runtime.check_planned_document(
        {
            "document": {
                "document_id": "docA",
                "file_name": "a.pdf",
                "sources": [{"brand_style": "A"}],
            },
            "question": question,
            "deadline": monotonic() + 30,
            "plan": QuestionPlan.model_validate(
                {"fields": [{"id": "assigned", "question": "本册输入类型"}]}
            ),
        }
    )
    payload = json.loads(recorded[0]["question"])
    assert payload["original_question"] == question
    assert payload["requests"] == ["本册输入类型"] and payload["target"] == "A"
    assert recorded[0]["document_id"] == "docA" and len(result["items"]) == 1
