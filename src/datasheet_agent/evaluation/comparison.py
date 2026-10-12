"""Paired exploratory comparison: local agent versus a direct answer-generating MCP."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal, cast

import yaml
from fastmcp import Client
from langchain_core.messages import AIMessage, HumanMessage
from pydantic import Field, field_validator
from pydantic_core import to_jsonable_python

from datasheet_agent.agent import chat
from datasheet_agent.config import get_settings
from datasheet_agent.domain.models import StrictModel
from datasheet_agent.evaluation.correctness import CorrectnessJudge
from datasheet_agent.evaluation.loader import load_golden_dataset
from datasheet_agent.evaluation.models import GoldenCase

DEFAULT_MAPPING = Path("dataset/golden/service_comparison.yaml")
DEFAULT_GOLDEN = Path("dataset/golden/eval_golden.yaml")
DEFAULT_SIMPLE_MCP = "http://your-mcp-host:3002/mcp"


class DocumentMapping(StrictModel):
    material_code: str = Field(pattern=r"^[0-9]{12}$")
    datasheet_name: str
    file_name: str
    document_id: str
    case_ids: list[int]
    agent_document_id: str | None = None

    @property
    def local_document_id(self) -> str:
        return self.agent_document_id or self.document_id


class ComparisonMapping(StrictModel):
    schema_version: Literal["1.0"]
    sample_ids: list[int]
    documents: list[DocumentMapping]

    @field_validator("documents")
    @classmethod
    def deduplicate(cls, rows: list[DocumentMapping]) -> list[DocumentMapping]:
        unique: dict[tuple[str, str], DocumentMapping] = {}
        for row in rows:
            key = (row.material_code, row.file_name)
            if key in unique and unique[key] != row:
                raise ValueError(f"conflicting mapping for {key}")
            unique[key] = row
        return list(unique.values())


def load_mapping(path: Path, cases: list[GoldenCase]) -> ComparisonMapping:
    mapping = ComparisonMapping.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    by_id = {c.id: c for c in cases}
    seen: set[int] = set()
    for doc in mapping.documents:
        for case_id in doc.case_ids:
            case = by_id[case_id]
            if case_id in seen:
                raise ValueError(f"duplicate case mapping: {case_id}")
            if (case.datasheet_name, case.document_id) != (doc.datasheet_name, doc.document_id):
                raise ValueError(f"golden document mismatch for case {case_id}")
            seen.add(case_id)
    if (
        len(set(mapping.sample_ids)) != len(mapping.sample_ids)
        or not set(mapping.sample_ids) <= seen
    ):
        raise ValueError("sample_ids must be unique and mapped")
    return mapping


def question_for(doc: DocumentMapping, case: GoldenCase) -> str:
    return f"请根据物料代码 {doc.material_code} 的《{doc.file_name}》器件手册回答：{case.question}"


def raw_result(result: Any) -> dict[str, Any]:
    return {
        "content": [b.model_dump(mode="json") for b in result.content],
        "structured_content": result.structured_content,
        "meta": result.meta,
        "data": to_jsonable_python(result.data),
        "is_error": result.is_error,
    }


def parse_value(value: Any) -> Any:
    if isinstance(value, str):
        value = value.strip()
        fenced = re.fullmatch(r"```(?:json)?\s*([\s\S]*?)\s*```", value)
        if fenced:
            value = fenced.group(1)
        try:
            return json.loads(value)
        except ValueError:
            if value.startswith(("{", "[")):
                raise ValueError("malformed JSON answer") from None
    return value


def extract_answer(raw: dict[str, Any], material_code: str) -> str:
    """Select exactly one material result; never treat errors as answers."""
    if raw.get("is_error"):
        raise ValueError("MCP tool returned isError=true")
    value = raw.get("structured_content")
    if value is None:
        texts = [b["text"] for b in raw.get("content", []) if b.get("type") == "text"]
        if len(texts) != 1:
            raise ValueError("expected one textual result")
        value = texts[0]
    for _ in range(12):
        value = parse_value(value)
        if isinstance(value, str):
            answer = re.sub(r"<think>.*?</think>", "", value, flags=re.S).strip()
            if not answer:
                raise ValueError("empty answer")
            return answer
        if isinstance(value, list):
            if not value:
                raise ValueError("empty material results")
            matches = [
                v
                for v in value
                if isinstance(v, dict)
                and str(v.get("material_code", v.get("materialCode", ""))) == material_code
            ]
            if len(matches) == 1:
                value = matches[0]
            elif not matches and len(value) == 1:
                value = value[0]
            else:
                raise ValueError("ambiguous or mismatched material results")
            continue
        if not isinstance(value, dict):
            raise ValueError("unsupported answer payload")
        code = value.get("material_code", value.get("materialCode"))
        if code is not None and str(code) != material_code:
            raise ValueError("material code mismatch")
        if (
            value.get("error")
            or value.get("isError")
            or value.get("is_error")
            or value.get("success") is False
            or value.get("status") in ("error", "failed", "failure")
        ):
            reason = value.get("error") or value.get("notes") or value.get("message")
            raise ValueError(f"MCP business error: {reason or value.get('status')}")
        if "content" in value and isinstance(value["content"], list):
            texts = [
                b["text"]
                for b in value["content"]
                if isinstance(b, dict) and b.get("type") == "text"
            ]
            if len(texts) != 1:
                raise ValueError("expected one nested textual result")
            value = texts[0]
            continue
        if "abstract" in value and "conclusion" in value:
            abstract = value["abstract"]
            if isinstance(abstract, str):
                abstract = [abstract]
            conclusion = value["conclusion"]
            if (
                not isinstance(abstract, list)
                or not all(isinstance(a, str) for a in abstract)
                or not isinstance(conclusion, str)
            ):
                raise ValueError("unsupported subagent output")
            value = "\n".join([*abstract, conclusion])
            continue
        for key in (
            "answer",
            "conclusion",
            "response",
            "summaries",
            "subagent_output",
            "results",
            "result",
            "data",
        ):
            if key in value:
                value = value[key]
                break
        else:
            raise ValueError("no answer field in MCP result")
    raise ValueError("excessively nested answer payload")


async def local_answer(
    graph: Any, doc: DocumentMapping, query: str, recursion_limit: int, outcome: dict[str, Any]
) -> str:
    messages: list[Any] = []
    try:
        async for update in graph.astream(
            {
                "messages": [
                    HumanMessage(
                        content=f"请仅使用已入库手册 document_id={doc.local_document_id}。\n{query}"
                    )
                ]
            },
            {"recursion_limit": recursion_limit},
            stream_mode="updates",
        ):
            for state in update.values():
                if isinstance(state, dict):
                    messages.extend(state.get("messages", []))
    finally:
        outcome["raw"] = [m.model_dump(mode="json") for m in messages]
    final = messages[-1] if messages else None
    if not isinstance(final, AIMessage) or final.tool_calls:
        raise ValueError("agent did not produce a final answer")
    answer = re.sub(r"<think>.*?</think>", "", final.text, flags=re.S).strip()
    if not answer:
        raise ValueError("empty agent answer")
    return answer


async def simple_answer(
    url: str, doc: DocumentMapping, query: str, timeout: float, outcome: dict[str, Any]
) -> str:
    async with Client(url, timeout=timeout) as client:
        result = await client.call_tool(
            "datasheet_interpretation",
            {"material_codes": [doc.material_code], "query": query},
            raise_on_error=False,
        )
        outcome["raw"] = raw_result(result)
    return extract_answer(outcome["raw"], doc.material_code)


async def execute_answer(operation: Any, outcome: dict[str, Any], timeout: float) -> None:
    started = time.monotonic()
    try:
        outcome["answer"] = await asyncio.wait_for(operation, timeout)
    except Exception as exc:
        outcome["answer_error"] = f"{type(exc).__name__}: {exc}"
    outcome["seconds"] = round(time.monotonic() - started, 3)


async def score_answer(judge: Any, case: GoldenCase, outcome: dict[str, Any]) -> None:
    if not outcome.get("answer") or outcome.get("judgment"):
        return
    try:
        result = await judge.evaluate(case, outcome["answer"])
        outcome["judgment"] = result.model_dump(mode="json")
        outcome["judge_error"] = None
    except Exception as exc:
        outcome["judge_error"] = f"{type(exc).__name__}: {exc}"


def recover_saved_answer(outcome: dict[str, Any], material_code: str) -> None:
    """Retry decoding saved bytes after adapter fixes, never rerun a remote question."""
    if outcome.get("answer") or not outcome.get("raw"):
        return
    try:
        answer = extract_answer(outcome["raw"], material_code)
    except ValueError as exc:
        error = f"{type(exc).__name__}: {exc}"
        if outcome.get("answer_error") != error:
            outcome.setdefault(
                "extraction_recovery", {"previous_error": outcome.get("answer_error")}
            )
            outcome["answer_error"] = error
        return
    outcome["extraction_recovery"] = {"previous_error": outcome.get("answer_error")}
    outcome["answer"] = answer
    outcome["answer_error"] = None


def pair_label(row: dict[str, Any]) -> str:
    outcomes = [row.get(s) for s in ("A", "B")]
    if any(o is None for o in outcomes):
        return "未完成"
    completed = cast(list[dict[str, Any]], outcomes)
    if any(o.get("answer") and not o.get("judgment") for o in completed):
        return "待评"
    a, b = [bool(o.get("judgment") and o["judgment"]["verdict"] == "pass") for o in completed]
    return {
        (True, True): "双方通过",
        (True, False): "A 通过 B 未通过",
        (False, True): "B 通过 A 未通过",
        (False, False): "双方未通过",
    }[(a, b)]


def write_report(path: Path, report: dict[str, Any]) -> None:
    rows = report["cases"]
    complete = bool(rows) and all(pair_label(r) not in ("未完成", "待评") for r in rows)
    report["scoring_complete"] = complete
    report["pass_rates"] = {
        side: (
            sum(
                bool(r[side].get("judgment") and r[side]["judgment"]["verdict"] == "pass")
                for r in rows
            )
            / len(rows)
            if complete
            else None
        )
        for side in ("A", "B")
    }
    for row in rows:
        row["pair_result"] = pair_label(row)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)
    lines = [
        "# 双服务答案正确性小样本评测",
        "",
        "A：本服务 Agent；B：简易版 MCP 直接调用。探索性样本，非正式 test 集结论。",
        "",
        f"共同样本 {len(rows)} 题；准备检查排除 {len(report['excluded'])} 题。",
        f"模型：{report['model']}；裁判：{report['judge_model']}；"
        "只评答案正确性，不评引用和工具次数。",
        "",
    ]
    if complete:
        lines.append(
            f"通过率：A {report['pass_rates']['A']:.1%}；"
            f"B {report['pass_rates']['B']:.1%}。问答失败计入分母。"
        )
    else:
        lines.append("尚无最终通过率：无共同样本、问答未完成或裁判待补评。")
    for excluded in report["excluded"]:
        lines.append(f"- 排除题 {excluded['id']}：{excluded['reason']}")
    lines.extend(["", "| ID | 原 split | A | B | 配对结果 |", "|---|---|---|---|---|"])
    for row in rows:
        statuses = [
            (row.get(s) or {}).get("judgment", {}).get("verdict", "未完成/错误/待评")
            for s in ("A", "B")
        ]
        lines.append(
            f"| {row['id']} | {row['split']} | {statuses[0]} | {statuses[1]} | "
            f"{row['pair_result']} |"
        )
    for row in rows:
        lines.extend(["", f"## 题目 {row['id']}", "", row["query"]])
        for side in ("A", "B"):
            outcome = row.get(side) or {}
            lines.extend(["", f"### {side}", "", outcome.get("answer") or "未取得答案", ""])
            judgment = outcome.get("judgment")
            if judgment:
                lines.append(f"{judgment['verdict']}：{judgment['rationale']}")
            for key in ("answer_error", "judge_error"):
                if outcome.get(key):
                    lines.append(f"{key}：{outcome[key]}")
    lines.extend(["", "人工复核：双方通过状态不同的题目需复核；复核记录另存，保留原裁判结果。", ""])
    path.with_suffix(".md").write_text("\n".join(lines), encoding="utf-8")


async def run_evaluation(args: argparse.Namespace) -> None:
    settings = get_settings()
    golden = load_golden_dataset(args.golden)
    cases = {c.id: c for c in golden.cases}
    golden_hash = hashlib.sha256(args.golden.read_bytes()).hexdigest()
    judge = CorrectnessJudge.from_settings(settings)
    try:
        if args.rejudge:
            report = json.loads(args.report.read_text(encoding="utf-8"))
            if (
                report["golden_sha256"] != golden_hash
                or report["rubric_version"] != judge.rubric_version
            ):
                raise ValueError("golden dataset or rubric changed; cannot rejudge")
            report.setdefault("judge_recovery", []).append(
                {"at": datetime.now(timezone.utc).isoformat(), "judge_model": judge.model}
            )
            for row in report["cases"]:
                if row.get("B"):
                    recover_saved_answer(row["B"], row["mapping"]["material_code"])
                for side in ("A", "B"):
                    await score_answer(judge, cases[row["id"]], row.get(side) or {})
                    write_report(args.report, report)
            write_report(args.report, report)
            return
        if args.report.exists():
            raise ValueError("report already exists; choose a new path or use --rejudge")
        mapping = load_mapping(args.mapping, golden.cases)
        by_id = {i: d for d in mapping.documents for i in d.case_ids}
        ids = args.case_ids if args.case_ids is not None else mapping.sample_ids
        if not ids or len(set(ids)) != len(ids) or not set(ids) <= set(by_id):
            raise ValueError("case IDs must be nonempty, unique and mapped")
        target: Any = (
            str(settings.agent_mcp_url)
            if settings.agent_mcp_url
            else {
                "mcpServers": {
                    "datasheet": {
                        "command": "uv",
                        "args": ["run", "--frozen", "datasheet-agent-mcp"],
                    }
                }
            }
        )
        report = {
            "started_at": datetime.now(timezone.utc).isoformat(),
            "kind": "exploratory",
            "model": settings.llm_model,
            "judge_model": judge.model,
            "rubric_version": judge.rubric_version,
            "golden_sha256": golden_hash,
            "mapping_sha256": hashlib.sha256(args.mapping.read_bytes()).hexdigest(),
            "system_prompt": chat.SYSTEM_PROMPT,
            "runtime_config": {
                name: value
                for name, value in settings.model_dump(mode="json").items()
                if name.startswith(("llm_max", "llm_request", "judge_llm_"))
            },
            "mcp_A": str(settings.agent_mcp_url) if settings.agent_mcp_url else "local-stdio",
            "mcp_B": args.simple_mcp_url,
            "timeout": args.timeout,
            "recursion_limit": args.recursion_limit,
            "selected_ids": ids,
            "preflight": {},
            "excluded": [],
            "cases": [],
        }
        for case_id in ids:
            case, doc = cases[case_id], by_id[case_id]
            if not case.runnable:
                report["excluded"].append({"id": case_id, "reason": "runnable=false"})
                continue
            if doc.local_document_id not in report["preflight"]:
                try:
                    async with Client(target, timeout=30) as client:
                        result = await client.call_tool(
                            "get_ingestion_status",
                            {"document_id": doc.local_document_id},
                            raise_on_error=False,
                        )
                        raw = raw_result(result)
                        value = raw["structured_content"]
                        if value is None and raw["content"]:
                            value = parse_value(raw["content"][0].get("text"))
                        if (
                            raw["is_error"]
                            or not isinstance(value, dict)
                            or value.get("status") != "ready"
                        ):
                            raise ValueError(f"document not ready: {value}")
                        report["preflight"][doc.local_document_id] = {"ready": True, "raw": raw}
                except Exception as exc:
                    report["preflight"][doc.local_document_id] = {
                        "ready": False,
                        "error": f"{type(exc).__name__}: {exc}",
                    }
            check = report["preflight"][doc.local_document_id]
            if not check["ready"]:
                report["excluded"].append({"id": case_id, "reason": check["error"]})
                continue
            report["cases"].append(
                {
                    "id": case_id,
                    "split": case.split.value,
                    "category": case.category.value,
                    "mapping": doc.model_dump(mode="json"),
                    "query": question_for(doc, case),
                }
            )
        write_report(args.report, report)
        if not report["cases"]:
            print("没有共同可评测样本；详见准备检查报告。", flush=True)
            return
        graph = None
        graph_error = None
        try:
            graph = await chat.build_graph(settings)
        except Exception as exc:
            graph_error = f"{type(exc).__name__}: {exc}"
        for index, row in enumerate(report["cases"]):
            doc, case = by_id[row["id"]], cases[row["id"]]
            row["execution_order"] = ["A", "B"] if index % 2 == 0 else ["B", "A"]
            for side in row["execution_order"]:
                outcome: dict[str, Any] = {"answer": None}
                row[side] = outcome
                if side == "A" and graph_error:
                    outcome["answer_error"] = graph_error
                else:
                    operation = (
                        local_answer(graph, doc, row["query"], args.recursion_limit, outcome)
                        if side == "A"
                        else simple_answer(
                            args.simple_mcp_url, doc, row["query"], args.timeout, outcome
                        )
                    )
                    await execute_answer(operation, outcome, args.timeout)
                write_report(args.report, report)
                await score_answer(judge, case, outcome)
                write_report(args.report, report)
                print(
                    f"题 {case.id} {side}："
                    f"{outcome.get('judgment', {}).get('verdict', '错误/待评')}",
                    flush=True,
                )
    finally:
        await judge.aclose()


def run() -> None:
    parser = argparse.ArgumentParser(description="双服务探索性答案正确性评测")
    parser.add_argument("--golden", type=Path, default=DEFAULT_GOLDEN)
    parser.add_argument("--mapping", type=Path, default=DEFAULT_MAPPING)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--simple-mcp-url", default=DEFAULT_SIMPLE_MCP)
    parser.add_argument("--case-ids", type=int, nargs="+")
    parser.add_argument("--timeout", type=float, default=600)
    parser.add_argument("--recursion-limit", type=int, default=40)
    parser.add_argument("--rejudge", action="store_true", help="仅补评已保存答案，不重跑问答")
    args = parser.parse_args()
    if args.timeout <= 0 or args.recursion_limit < 1:
        parser.error("timeout and recursion-limit must be positive")
    asyncio.run(run_evaluation(args))


if __name__ == "__main__":
    run()
