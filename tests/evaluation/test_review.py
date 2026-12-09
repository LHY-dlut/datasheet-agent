import argparse
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from langchain_core.messages import AIMessage, ToolMessage

from datasheet_agent.agent import review
from datasheet_agent.agent.review_models import DocumentAssessment
from datasheet_agent.config import Settings
from datasheet_agent.evaluation import agent
from datasheet_agent.evaluation.models import GoldenCase, JudgeResult
from datasheet_agent.evaluation.review import evaluate_review_case


@pytest.fixture
def case():
    return GoldenCase.model_validate(
        {
            "id": 1,
            "difficulty": "easy",
            "data_source": "Generated",
            "datasheet_name": "manual",
            "document_page_count": None,
            "document_id": "legacy:manual",
            "split": "test",
            "category": "parameter_lookup",
            "runnable": True,
            "question": "What is the typical current?",
            "gold_answer": "GOLD_ONLY_MARKER 2.2 uA",
            "expected_response": "answer",
            "evidence": [
                {"evidence_id": "ref", "type": "text", "section": "Spec", "quote": "2.2 uA typ"}
            ],
            "source_review": {"status": "ai_verified", "notes": "Controlled fixture"},
        }
    )


class Judge:
    model = "test"

    def __init__(self):
        self.answers = []
        self.aclose = AsyncMock()

    async def evaluate(self, case, answer):
        self.answers.append(answer)
        dimension = {"score": 4, "reason": "Controlled fixture"}
        return JudgeResult(
            case_id=case.id,
            verdict="pass",
            response_correct=True,
            semantic_correctness=dimension,
            citation_groundedness=dimension,
            rationale="Controlled fixture",
            confidence=1,
            judge_model="test",
            rubric_version="test",
        )


def runtime_for(case, *, ids=None, status="supported", foreign=False, slow=False):
    settings = Settings(_env_file=None, llm_url="http://model.test/v1", llm_model="test")
    runtime = review.ReviewRuntime(settings, None, {})
    assessment = DocumentAssessment.model_validate(
        {
            "items": [
                {
                    "question": "Typical current",
                    "status": status,
                    "fact": "2.2 uA typ" if status == "supported" else "",
                    "conclusion": "" if status == "supported" else "未检索到所需参数",
                    "conditions": [],
                    "chunk_ids": ["c1"] if ids is None else ids,
                }
            ]
        }
    )
    payload = {
        "document_id": case.document_id,
        "results": [
            {
                "evidence": [
                    {"chunk_id": "c1", "excerpt": "short search excerpt", "page": 2},
                    {"chunk_id": "unrelated", "excerpt": "unrelated candidate", "page": 3},
                ]
            }
        ],
    }
    tool_message = ToolMessage(
        name="search_evidence",
        content="search result",
        tool_call_id="call",
        artifact={"structured_content": payload},
    )

    class StreamingAgent:
        async def astream(self, inputs, **kwargs):
            assert "GOLD_ONLY_MARKER" not in str(inputs)
            assert kwargs["stream_mode"] == "values"
            yield {"messages": [*inputs["messages"], tool_message]}
            if slow:
                await asyncio.sleep(1)
            yield {
                "messages": [*inputs["messages"], tool_message, AIMessage(content="display")],
                "structured_response": assessment,
            }

    runtime.agent = StreamingAgent()
    runtime.tool = AsyncMock(
        return_value={
            "document_id": "foreign" if foreign else case.document_id,
            "evidence": {
                "chunk_id": "c1",
                "content": "Full raw source: 2.2 uA typ",
                "page": 2,
                "section_title": "Long > Electrical Characteristics",
            },
        }
    )
    return runtime


async def test_structured_ids_reach_judge_even_without_text_citations(case, monkeypatch):
    monkeypatch.setattr(agent, "cites_evidence", lambda *_: pytest.fail("No text matching allowed"))
    runtime, judge = runtime_for(case), Judge()
    row = await evaluate_review_case(runtime, judge, case, timeout=10)
    assert row["agent_error"] is None and row["judge_error"] is None
    assert "c1" not in row["answer"] and "Electrical" not in row["answer"]
    assert row["citation_binding"] == "structured_item_ids"
    assert row["judge_evidence_ids"] == ["c1"]
    assert row["retrieved_evidence_count"] == 2 and row["cited_evidence_count"] == 1
    assert judge.answers[0].evidence[0].text == "Full raw source: 2.2 uA typ"
    assert row["review_response"]["items"][0]["evidence_ids"] == ["legacy:manual:c1"]
    assert row["evidence_reads"][0]["status"] == "ok"


@pytest.mark.parametrize("ids", [[], ["forged"]])
async def test_missing_or_unseen_ids_cannot_become_supported_answers(case, ids):
    runtime, judge = runtime_for(case, ids=ids), Judge()
    row = await evaluate_review_case(runtime, judge, case, timeout=10)
    assert row["agent_error"] and row["answer"] is None
    assert row["review_response"]["items"][0]["status"] == "failed"
    assert judge.answers == []
    runtime.tool.assert_not_awaited()


async def test_foreign_document_hydration_does_not_reach_judge(case):
    runtime, judge = runtime_for(case, foreign=True), Judge()
    row = await evaluate_review_case(runtime, judge, case, timeout=10)
    assert row["agent_error"] and not judge.answers
    assert row["evidence_reads"][0]["status"] == "failed"


async def test_refusal_does_not_attach_unrelated_search_hits(case):
    runtime, judge = runtime_for(case, ids=[], status="not_found"), Judge()
    row = await evaluate_review_case(runtime, judge, case, timeout=10)
    assert row["agent_error"] is None
    assert row["review_response"]["status"] == "unresolved"
    assert judge.answers[0].evidence == [] and row["judge_evidence_ids"] == []
    runtime.tool.assert_not_awaited()


async def test_timeout_keeps_completed_tool_messages(case):
    runtime, judge = runtime_for(case, slow=True), Judge()
    row = await evaluate_review_case(runtime, judge, case, timeout=5.03)
    assert "TimeoutError" in row["agent_error"] and row["judge"] is None
    assert any(message["type"] == "tool" for message in row["messages"])


async def test_judge_failure_keeps_structured_response_and_ids(case):
    judge = Judge()
    judge.evaluate = AsyncMock(side_effect=RuntimeError("offline judge unavailable"))
    row = await evaluate_review_case(runtime_for(case), judge, case, timeout=10)
    assert row["answer"] and row["review_response"] and row["judge_evidence_ids"] == ["c1"]
    assert "offline judge unavailable" in row["judge_error"]


async def test_review_runner_never_initializes_chat_graph(case, tmp_path, monkeypatch):
    runtime, judge = runtime_for(case), Judge()
    golden = tmp_path / "gold.yaml"
    golden.write_text("controlled fixture", encoding="utf-8")
    monkeypatch.setattr(agent, "get_settings", lambda: runtime.settings)
    monkeypatch.setattr(
        agent, "load_golden_dataset", lambda _: SimpleNamespace(cases=[case], metadata={})
    )
    monkeypatch.setattr(review, "build_runtime", AsyncMock(return_value=runtime))
    monkeypatch.setattr(
        agent.chat, "create_graph", AsyncMock(side_effect=AssertionError("wrong path"))
    )
    monkeypatch.setattr(agent.OpenAICompatibleJudge, "from_settings", lambda _: judge)
    report = tmp_path / "report.json"
    await agent.run_evaluation(
        argparse.Namespace(
            golden=golden,
            split="test",
            case_ids=None,
            concurrency=1,
            timeout=10,
            recursion_limit=40,
            report=report,
            run_type="rerun_agent",
            agent_path="review",
        )
    )
    import json

    saved = json.loads(report.read_text(encoding="utf-8"))
    assert saved["agent_path"] == "review" and saved["system_prompt"] == review.SYSTEM_PROMPT
    assert saved["cases"][0]["judge_evidence_ids"] == ["c1"]


def test_review_command_defaults_to_review(monkeypatch):
    from unittest.mock import Mock

    run = Mock()
    monkeypatch.setattr(agent, "run", run)
    agent.run_review()
    run.assert_called_once_with(default_agent_path="review")


async def test_review_experiment_cannot_overwrite_old_report(case, tmp_path, monkeypatch):
    path = tmp_path / "old.json"
    path.write_text("immutable", encoding="utf-8")
    runtime = runtime_for(case)
    monkeypatch.setattr(agent, "get_settings", lambda: runtime.settings)
    monkeypatch.setattr(agent, "load_golden_dataset", lambda _: SimpleNamespace(cases=[case]))
    initialize = AsyncMock(side_effect=AssertionError("No model initialization"))
    monkeypatch.setattr(review, "build_runtime", initialize)
    with pytest.raises(ValueError, match="新报告路径"):
        await agent.run_evaluation(
            argparse.Namespace(
                golden=path,
                split="test",
                case_ids=None,
                agent_path="review",
                report=path,
            )
        )
    assert path.read_text(encoding="utf-8") == "immutable"
    initialize.assert_not_awaited()


def test_dirty_fingerprint_decodes_chinese_git_diff_as_utf8(monkeypatch):
    def output(command, **kwargs):
        if "diff" in command:
            assert kwargs["encoding"] == "utf-8"
            return "+中文变更\n"
        return "testcommit"

    monkeypatch.setattr(agent.subprocess, "check_output", output)
    assert agent._code_fingerprint()["dirty_lines"] == 1


def test_uploaded_document_routing_preserves_question_and_gold(case, tmp_path):
    import json

    digest = "a" * 64
    path = tmp_path / "corpus.json"
    path.write_text(
        json.dumps(
            {
                "documents": [
                    {
                        "part": "manual",
                        "document_id": "doc-" + digest[:32],
                        "upload_sha256": digest,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    mapped = agent.route_cases([case], path)[0]
    assert mapped.document_id == "doc-" + digest[:32]
    assert mapped.question == case.question and mapped.gold_answer == case.gold_answer
    assert case.document_id == "legacy:manual"


@pytest.mark.parametrize(
    "documents",
    [
        [],
        [{"part": "manual", "document_id": ""}],
        [{"part": "manual", "document_id": "doc-wrong", "upload_sha256": "a" * 64}],
        [{"part": "manual", "document_id": "doc-1"}] * 2,
    ],
)
def test_incomplete_or_inconsistent_routing_fails_before_model(case, tmp_path, documents):
    import json

    path = tmp_path / "corpus.json"
    path.write_text(json.dumps({"documents": documents}), encoding="utf-8")
    with pytest.raises(ValueError):
        agent.route_cases([case], path)
