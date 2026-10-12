import argparse
import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
import yaml
from langchain_core.messages import AIMessage

from datasheet_agent.config import Settings
from datasheet_agent.evaluation import comparison as c
from datasheet_agent.evaluation.correctness import CorrectnessJudge, CorrectnessResult
from datasheet_agent.evaluation.judge import OpenAICompatibleJudge
from datasheet_agent.evaluation.loader import load_golden_dataset


def cases() -> list[Any]:
    return load_golden_dataset(c.DEFAULT_GOLDEN).cases


def result(case_id: int = 1, verdict: str = "pass") -> CorrectnessResult:
    return CorrectnessResult.model_validate(
        {
            "case_id": case_id,
            "verdict": verdict,
            "response_correct": True,
            "semantic_correctness": {"score": 4 if verdict == "pass" else 2, "reason": "核对"},
            "rationale": "正确" if verdict == "pass" else "不完整",
            "judge_model": "judge",
            "rubric_version": "datasheet-answer-correctness-v1",
        }
    )


def test_mapping_preserves_codes_filenames_and_all_eight_cases(tmp_path: Path) -> None:
    mapping = c.load_mapping(c.DEFAULT_MAPPING, cases())
    assert mapping.sample_ids == [1, 7, 9, 14, 42, 49, 54, 64]
    assert len(mapping.documents) == 9
    fuse = next(d for d in mapping.documents if d.case_ids == [7])
    assert fuse.material_code == "044050400034"
    assert fuse.file_name.endswith(".pdf.pdf")
    assert fuse.local_document_id.startswith("doc-")
    raw = yaml.safe_load(c.DEFAULT_MAPPING.read_text())
    raw["documents"].append(raw["documents"][1])
    path = tmp_path / "mapping.yaml"
    path.write_text(yaml.safe_dump(raw))
    assert len(c.load_mapping(path, cases()).documents) == 9
    raw["documents"][0]["material_code"] = 44050400033
    path.write_text(yaml.safe_dump(raw))
    with pytest.raises(ValueError):
        c.load_mapping(path, cases())


def test_question_preserves_tps7a8400a_and_excludes_gold() -> None:
    case = next(case for case in cases() if case.id == 49)
    doc = next(d for d in c.load_mapping(c.DEFAULT_MAPPING, cases()).documents if 49 in d.case_ids)
    query = c.question_for(doc, case)
    assert case.question in query
    assert "TPS7A8400A" in query
    assert doc.material_code in query and doc.file_name in query
    assert case.gold_answer not in query


def test_raw_response_serializes_sdk_generated_models() -> None:
    raw = c.raw_result(
        SimpleNamespace(
            content=[],
            structured_content={"answer": "回答"},
            meta=None,
            data=result(),
            is_error=False,
        )
    )
    assert json.loads(json.dumps(raw))["data"]["verdict"] == "pass"


def test_real_nested_subagent_response_and_saved_recovery() -> None:
    content = {
        "summaries": [
            {
                "material_code": "003060100051",
                "status": "success",
                "subagent_output": {"abstract": ["完整条件", "额外参数"], "conclusion": "结论"},
            }
        ]
    }
    raw = {"structured_content": {"content": [{"type": "text", "text": json.dumps(content)}]}}
    assert c.extract_answer(raw, "003060100051") == "完整条件\n额外参数\n结论"
    outcome = {"answer": None, "answer_error": "old decoder error", "raw": raw}
    c.recover_saved_answer(outcome, "003060100051")
    assert outcome["answer_error"] is None
    assert outcome["extraction_recovery"]["previous_error"] == "old decoder error"
    raw["structured_content"] = {
        "summaries": [
            {"material_code": "003060100051", "status": "failed", "subagent_output": "错误"}
        ]
    }
    with pytest.raises(ValueError, match="business error"):
        c.extract_answer(raw, "003060100051")


@pytest.mark.parametrize(
    "value",
    [
        {"answer": "回答"},
        [{"material_code": "044050400034", "answer": "回答"}],
        {"results": [{"material_code": "044050400034", "answer": "回答"}]},
        {"result": json.dumps([{"material_code": "044050400034", "answer": "回答"}])},
    ],
)
def test_structured_and_text_result(value: Any) -> None:
    assert c.extract_answer({"structured_content": value}, "044050400034") == "回答"
    raw = {"content": [{"type": "text", "text": json.dumps(value)}]}
    assert c.extract_answer(raw, "044050400034") == "回答"
    raw["structured_content"] = {"answer": "优先结构化"}
    assert c.extract_answer(raw, "044050400034") == "优先结构化"


@pytest.mark.parametrize(
    "raw",
    [
        {"is_error": True, "structured_content": {"answer": "错误"}},
        {"structured_content": {"error": "失败", "answer": "错误"}},
        {"structured_content": {"status": "failed", "answer": "错误"}},
        {"structured_content": {"answer": "  "}},
        {"structured_content": {"answer": "<think>thinking</think>"}},
        {"structured_content": [{"material_code": "wrong", "answer": "错物料"}]},
        {"structured_content": [{"answer": "a"}, {"answer": "b"}]},
        {
            "structured_content": [
                {"material_code": "code", "answer": "a"},
                {"material_code": "code", "answer": "b"},
            ]
        },
        {"content": [{"type": "text", "text": "[broken"}]},
    ],
)
def test_errors_and_ambiguity_are_not_answers(raw: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        c.extract_answer(raw, "code")


async def test_timeout_does_not_retry() -> None:
    count = 0

    async def slow() -> str:
        nonlocal count
        count += 1
        await asyncio.sleep(10)
        return "answer"

    outcome: dict[str, Any] = {"answer": None}
    await c.execute_answer(slow(), outcome, 0.01)
    assert count == 1 and "TimeoutError" in outcome["answer_error"]


async def test_correctness_judge_has_no_citation_requirement_or_service_identity() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        system = payload["messages"][0]["content"]
        assert "Missing citations must never lower" in system
        user = json.loads(payload["messages"][1]["content"])
        assert user["candidate_answer"] == "2.2 µA 和 6 µA"
        assert "source_quotes" in user["reference"]
        assert "service" not in user and "cited_evidence" not in user
        assert payload["temperature"] == 0
        answer = result().model_dump(exclude={"judge_model", "rubric_version"})
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(answer)}}]})

    transport = OpenAICompatibleJudge(
        base_url="http://judge/v1",
        api_key="test",
        model="judge",
        transport=httpx.MockTransport(handler),
    )
    judge = CorrectnessJudge(transport)
    try:
        judgment = await judge.evaluate(cases()[0], "2.2 µA 和 6 µA")
        assert judgment.verdict == "pass"
        assert "citation_groundedness" not in judgment.model_dump()
    finally:
        await judge.aclose()


def test_pending_judge_and_execution_failure_denominators(tmp_path: Path) -> None:
    report = {
        "model": "m",
        "judge_model": "j",
        "excluded": [],
        "cases": [
            {
                "id": 1,
                "split": "tuning",
                "query": "q",
                "A": {"answer": "a"},
                "B": {"answer_error": "timeout"},
            }
        ],
    }
    c.write_report(tmp_path / "report.json", report)
    assert report["pass_rates"] == {"A": None, "B": None}
    assert report["cases"][0]["pair_result"] == "待评"
    report["cases"][0]["A"]["judgment"] = result().model_dump()
    c.write_report(tmp_path / "report.json", report)
    assert report["pass_rates"] == {"A": 1, "B": 0}


async def test_paired_run_context_isolation_exclusion_and_judge_only_recovery(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[Any] = []
    judge_calls: list[int] = []
    fail_judge = True

    class FakeClient:
        def __init__(self, *args: Any, **kwargs: Any):
            pass

        async def __aenter__(self) -> Any:
            return self

        async def __aexit__(self, *args: Any) -> None:
            pass

        async def call_tool(self, name: str, arguments: Any, **kwargs: Any) -> Any:
            calls.append((name, arguments))
            value = (
                {"status": "ready"}
                if name == "get_ingestion_status"
                else {"answer": "B回答", "material_code": arguments["material_codes"][0]}
            )
            return SimpleNamespace(
                content=[], structured_content=value, is_error=False, meta=None, data=value
            )

    class FakeGraph:
        async def astream(self, inputs: Any, config: Any, **kwargs: Any) -> Any:
            assert len(inputs["messages"]) == 1
            query = inputs["messages"][0].content
            assert "gold_answer" not in query and "doc-" in query
            calls.append(("A", query))
            yield {"model": {"messages": [AIMessage(content="A回答")]}}

    class FakeJudge:
        model = "judge"
        rubric_version = "datasheet-answer-correctness-v1"

        async def evaluate(self, case: Any, answer: str) -> Any:
            judge_calls.append(case.id)
            if fail_judge:
                raise RuntimeError("judge unavailable")
            return result(case.id)

        async def aclose(self) -> None:
            pass

    async def build_graph(settings: Any) -> Any:
        return FakeGraph()

    monkeypatch.setattr(c, "Client", FakeClient)
    monkeypatch.setattr(c.chat, "build_graph", build_graph)
    monkeypatch.setattr(c, "get_settings", lambda: Settings(_env_file=None))
    monkeypatch.setattr(c.CorrectnessJudge, "from_settings", lambda s: FakeJudge())
    args = argparse.Namespace(
        golden=c.DEFAULT_GOLDEN,
        mapping=c.DEFAULT_MAPPING,
        report=tmp_path / "report.json",
        rejudge=False,
        case_ids=[1, 14, 44],
        simple_mcp_url="http://simple/mcp",
        timeout=1,
        recursion_limit=40,
    )
    await c.run_evaluation(args)
    report = json.loads(args.report.read_text())
    assert [r["execution_order"] for r in report["cases"]] == [["A", "B"], ["B", "A"]]
    assert report["excluded"][0]["id"] == 44
    assert sum(name == "get_ingestion_status" for name, _ in calls) == 1
    answer_calls = list(calls)
    fail_judge = False
    args.rejudge = True
    await c.run_evaluation(args)
    recovered = json.loads(args.report.read_text())
    assert calls == answer_calls
    assert len(judge_calls) == 8
    assert recovered["pass_rates"] == {"A": 1, "B": 1}
    await c.run_evaluation(args)
    assert len(judge_calls) == 8  # successful judgments are never replaced


async def test_unready_documents_are_excluded_without_ingestion(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeClient:
        def __init__(self, *args: Any, **kwargs: Any):
            pass

        async def __aenter__(self) -> Any:
            return self

        async def __aexit__(self, *args: Any) -> None:
            pass

        async def call_tool(self, name: str, arguments: Any, **kwargs: Any) -> Any:
            assert name == "get_ingestion_status"
            return SimpleNamespace(
                content=[],
                structured_content={"status": "parsing"},
                is_error=False,
                meta=None,
                data=None,
            )

    class FakeJudge:
        model = "judge"
        rubric_version = "datasheet-answer-correctness-v1"

        async def aclose(self) -> None:
            pass

    async def forbidden(*args: Any) -> Any:
        pytest.fail("must not build or invoke an agent for unready documents")

    monkeypatch.setattr(c, "Client", FakeClient)
    monkeypatch.setattr(c.chat, "build_graph", forbidden)
    monkeypatch.setattr(c, "get_settings", lambda: Settings(_env_file=None))
    monkeypatch.setattr(c.CorrectnessJudge, "from_settings", lambda s: FakeJudge())
    args = argparse.Namespace(
        golden=c.DEFAULT_GOLDEN,
        mapping=c.DEFAULT_MAPPING,
        report=tmp_path / "report.json",
        rejudge=False,
        case_ids=[1],
        simple_mcp_url="http://simple/mcp",
        timeout=1,
        recursion_limit=40,
    )
    await c.run_evaluation(args)
    report = json.loads(args.report.read_text())
    assert report["cases"] == [] and len(report["excluded"]) == 1
    assert "parsing" in report["excluded"][0]["reason"]
    assert report["pass_rates"] == {"A": None, "B": None}
