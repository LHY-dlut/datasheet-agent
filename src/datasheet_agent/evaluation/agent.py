"""Evaluate the production tool-calling graph, directly rather than through /v1/ask."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import re
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from datasheet_agent.agent import chat
from datasheet_agent.config import get_settings
from datasheet_agent.domain import Answer, AnswerConfidence, Evidence
from datasheet_agent.evaluation.judge import OpenAICompatibleJudge, aggregate_judgments
from datasheet_agent.evaluation.loader import load_golden_dataset
from datasheet_agent.evaluation.models import GoldenCase, JudgeResult

_PAGE_REFERENCE = re.compile(
    r"第\s*([0-9]+)\s*页|(?<![a-z0-9_])(?:page\s+|p\.\s*)([0-9]+)(?![a-z0-9_]|\.[0-9])",
    re.IGNORECASE | re.ASCII,
)


def cited_evidence(answer: str, available: list[Evidence], document_id: str) -> list[Evidence]:
    """只从本题实际取得的工具证据中选取答案明确标注的块、完整章节或页码。"""
    pages = {
        (chinese or english).lstrip("0") for chinese, english in _PAGE_REFERENCE.findall(answer)
    }
    return [
        e
        for e in available
        if e.document_id == document_id
        and (
            e.chunk_id in answer
            or (e.section_title and e.section_title in answer)
            or (e.page is not None and str(e.page) in pages)
        )
    ]


def tool_payloads(content: Any) -> list[dict[str, Any]]:
    """Decode MCP text blocks; retain only actual tool output, never gold evidence."""
    blocks = content if isinstance(content, list) else [content]
    result = []
    for block in blocks:
        value = block.get("text", "") if isinstance(block, dict) else block
        if not isinstance(value, str):
            continue
        try:
            payload = json.loads(value)
        except ValueError:
            continue
        if isinstance(payload, dict):
            result.append(payload)
    return result


def _leaf(title: str | None) -> str | None:
    if not title:
        return None
    parts = [item.strip() for item in title.split(">") if item.strip()]
    return parts[-1] if parts else None


def _merge_evidence(existing: Evidence | None, incoming: Evidence) -> Evidence:
    """同一 chunk 可能被多个工具返回：取更长的正文，但完整路径与叶子章节名都要留下。

    典型场景：搜索先给短标题 "8.3.1 Operating Voltage"，get_evidence 补读正文后把标题
    升级成完整路径；如果只保留其中一个，答案里的 "§8.3.1" 就匹配不上，读到的原文会被漏送。
    """
    if existing is None:
        incoming.section_leaf = incoming.section_leaf or _leaf(incoming.section_title)
        return incoming
    text = existing.text if len(existing.text) >= len(incoming.text) else incoming.text
    titles = [existing.section_title, incoming.section_title]
    full = max((title for title in titles if title), key=len, default=None)
    # 叶子名跟随最终采用的完整路径，避免搜索阶段的旧短名覆盖升级后的定位。
    leaf = _leaf(full) or existing.section_leaf or incoming.section_leaf
    return existing.model_copy(
        update={
            "text": text,
            "page": existing.page if existing.page is not None else incoming.page,
            "section_title": full,
            "section_leaf": leaf,
            "source": existing.source or incoming.source,
        }
    )


def collected_evidence(messages: list[Any], document_id: str) -> list[Evidence]:
    evidence: dict[str, Evidence] = {}
    for message in messages:
        if not isinstance(message, ToolMessage):
            continue
        for payload in tool_payloads(message.content):
            if payload.get("document_id") != document_id:
                continue
            items = list(payload.get("blocks", []))
            detail = payload.get("evidence")
            if isinstance(detail, dict):
                items.append(detail)
            for result in payload.get("results", []):
                items.extend(result.get("evidence", []))
            for item in items:
                text = item.get("content") or item.get("excerpt")
                if item.get("chunk_id") and text:
                    incoming = Evidence(
                        chunk_id=item["chunk_id"],
                        document_id=document_id,
                        text=text,
                        page=item.get("page"),
                        section_title=item.get("section_title"),
                        source=getattr(message, "name", None),
                    )
                    evidence[item["chunk_id"]] = _merge_evidence(
                        evidence.get(item["chunk_id"]), incoming
                    )
    return list(evidence.values())


_MARKDOWN_NOISE = re.compile(r"[*_`~\u00a7]")


def normalize_citation_text(text: str) -> str:
    """去空白、Markdown 强调符与 § 后再比较，避免 "§8.3.1 *Operating Voltage*" 匹配不上。"""
    cleaned = _MARKDOWN_NOISE.sub("", text or "")
    return re.sub(r"\s+", "", cleaned).lower()


def section_title_variants(title: str | None) -> list[str]:
    """把 "A > B (continued)" 拆成可用于答案匹配的短名。"""
    if not title:
        return []
    variants = []
    for part in title.split(">"):
        cleaned = re.sub(r"\(\s*continued\s*\)", "", part, flags=re.IGNORECASE).strip()
        if len(cleaned) >= 6:
            variants.append(cleaned)
    return variants


def evidence_relevance(answer: str, evidence: Evidence) -> float:
    """答案与证据的粗相关度：共享数字权重最高，其次共享词。

    法官窗口只有 20 条，先按相关度排序，避免真正支撑结论的块被挤掉。
    """
    answer_numbers = set(re.findall(r"\d+(?:\.\d+)?", answer or ""))
    text_numbers = set(re.findall(r"\d+(?:\.\d+)?", evidence.text or ""))
    shared_numbers = len(answer_numbers & text_numbers)
    answer_tokens = set(re.findall(r"[A-Za-z_]{3,}", (answer or "").lower()))
    text_tokens = set(re.findall(r"[A-Za-z_]{3,}", (evidence.text or "").lower()))
    shared_tokens = len(answer_tokens & text_tokens)
    return shared_numbers * 10 + shared_tokens


def cites_evidence(answer: str, evidence: Evidence) -> bool:
    """答案是否明确引用了这条证据：chunk_id、完整章节路径或任一短章节名。"""
    if not answer:
        return False
    if evidence.chunk_id and evidence.chunk_id in answer:
        return True
    answer_norm = normalize_citation_text(answer)
    candidates = [evidence.section_title, evidence.section_leaf]
    candidates.extend(section_title_variants(evidence.section_title))
    for candidate in candidates:
        if candidate and normalize_citation_text(candidate) in answer_norm:
            return True
    return False


async def evaluate_case(
    graph: Any, judge: Any, case: GoldenCase, *, timeout: float, recursion_limit: int
) -> dict[str, Any]:
    started = time.monotonic()
    messages: list[Any] = []
    row: dict[str, Any] = {
        "id": case.id,
        "document_id": case.document_id,
        "question": case.question,
        "category": case.category.value,
        "answer": None,
        "judge": None,
        "agent_error": None,
        "judge_error": None,
    }

    async def collect() -> None:
        async for update in graph.astream(
            {
                "messages": [
                    HumanMessage(
                        content=(
                            f"请使用已入库手册 document_id={case.document_id} 回答：\n"
                            f"{case.question}"
                        )
                    )
                ]
            },
            {"recursion_limit": recursion_limit},
            stream_mode="updates",
        ):
            for state in update.values():
                if isinstance(state, dict):
                    messages.extend(state.get("messages", []))

    try:
        await asyncio.wait_for(collect(), timeout=timeout)
        final = next((m for m in reversed(messages) if isinstance(m, AIMessage)), None)
        if final is None or final.tool_calls or not final.text:
            raise ValueError("agent did not produce a final answer")
        row["answer"] = re.sub(r"<think>.*?</think>", "", final.text, flags=re.S).strip()
    except Exception as exc:
        row["agent_error"] = f"{type(exc).__name__}: {exc}"
    row["agent_seconds"] = round(time.monotonic() - started, 3)
    row["messages"] = [m.model_dump(mode="json") for m in messages]
    row["tool_calls"] = [
        call for m in messages if isinstance(m, AIMessage) for call in m.tool_calls
    ]
    available = collected_evidence(messages, case.document_id)
    row["retrieved_evidence"] = [e.model_dump(mode="json") for e in available]
    if row["answer"]:
        cited = cited_evidence(row["answer"], available, case.document_id)
        cited.sort(key=lambda e: evidence_relevance(row["answer"], e), reverse=True)
        # 报告里分开记录"取到的证据"和"真正送进裁判的证据"，便于审计漏送。
        row["cited_evidence_ids"] = [e.chunk_id for e in cited]
        row["retrieved_evidence_count"] = len(available)
        row["cited_evidence_count"] = len(cited)
        # 裁判实际只收到前 20 条、每条正文最多 3000 字符；把截断情况一并记录。
        row["judge_evidence_ids"] = [e.chunk_id for e in cited[:20]]
        row["judge_evidence_dropped"] = max(0, len(cited) - 20)
        row["judge_evidence_text_truncated"] = sum(1 for e in cited[:20] if len(e.text) > 3000)
        cited_ids = {e.chunk_id for e in cited}
        row["unmatched_evidence_ids"] = [
            e.chunk_id for e in available if e.chunk_id not in cited_ids
        ][:50]
        started = time.monotonic()
        try:
            result = await judge.evaluate(
                case,
                Answer(
                    conclusion=row["answer"],
                    evidence=cited,
                    confidence=AnswerConfidence.LOW,
                ),
            )
            row["judge"] = result.model_dump(mode="json")
            row["judge_status"] = "ok"
        except Exception as exc:
            row["judge_status"] = "failed"
            row["judge_error"] = f"{type(exc).__name__}: {exc}"
        row["judge_seconds"] = round(time.monotonic() - started, 3)
    return row


def _git_commit() -> str | None:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"], text=True, stderr=subprocess.DEVNULL
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def _append_run_index(path: Path, report: dict[str, Any]) -> None:
    """把每次运行追加到 runs.jsonl，按 run_type 归档，便于禁止跨类型比分数。"""
    index = path.parent / "runs.jsonl"
    entry = {
        "report": str(path),
        "started_at": report.get("started_at"),
        "run_type": report.get("run_type"),
        "gold_version": report.get("gold_version"),
        "git_commit": report.get("git_commit"),
        "model": report.get("model"),
        "judge_model": report.get("judge_model"),
        "cases": len(report.get("cases") or []),
    }
    try:
        with index.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        pass


def _sha256_file(path: Path) -> str | None:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()[:12]
    except OSError:
        return None


def _sha256_files(paths: list[Path]) -> str | None:
    digest = hashlib.sha256()
    for path in paths:
        try:
            digest.update(path.read_bytes())
        except OSError:
            return None
    return digest.hexdigest()[:12]


def _code_fingerprint() -> dict[str, Any]:
    """代码版本 = git commit + 未提交改动指纹（单文件哈希覆盖不了整条链路）。"""
    diff = ""
    try:
        diff = subprocess.check_output(
            ["git", "diff", "HEAD", "--", "src", "dataset/external/datasheet-rag"],
            text=True,
            stderr=subprocess.DEVNULL,
        )
    except (OSError, subprocess.CalledProcessError):
        diff = ""
    return {
        "commit": _git_commit(),
        "dirty_sha": hashlib.sha256(diff.encode("utf-8")).hexdigest()[:12] if diff else None,
        "dirty_lines": diff.count("\n"),
    }


def write_report(path: Path, report: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    _append_run_index(path, report)
    rows = report["cases"]
    judgments = [JudgeResult.model_validate(r["judge"]) for r in rows if r["judge"]]
    metrics = aggregate_judgments(judgments, attempted_cases=len(rows)) if judgments else None
    report["metrics"] = metrics.model_dump(mode="json") if metrics else None
    report["agent_completed"] = sum(r["answer"] is not None for r in rows)
    total = len(rows)
    failed = sum(1 for row in rows if row.get("judge_status") == "failed")
    report["judge_failure_rate"] = (failed / total) if total else 0.0
    report["pass_rate_all_attempted"] = (
        sum(r["judge"] is not None and r["judge"]["verdict"] == "pass" for r in rows) / len(rows)
        if rows
        else 0
    )
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)
    lines = [
        f"# Agent {report['split']} 评测",
        "",
        f"模型：{report['model']}；裁判：{report['judge_model']}",
        "",
        f"Agent 完成：{report['agent_completed']}/{len(rows)}；"
        f"全量通过率：{report['pass_rate_all_attempted']:.1%}",
        "",
        f"跳过的题目：{report['skipped_ids']}",
        "",
        "裁判使用本轮答案关联的真实工具证据；"
        "同模型裁判和未经人工终审的黄金集限制了结论可信度。",
        "",
        "| ID | 类型 | 结果 | 工具次数 | Agent 秒 | 错误/裁判说明 |",
        "|---|---|---|---|---|---|",
    ]
    if "initial_metrics" in report:
        lines[3:3] = [
            "首次运行全量通过率："
            f"{report['initial_pass_rate_all_attempted']:.1%}；"
            "当前指标包含对相同答案补跑裁判的结果，详见 JSON 的 judge_recovery。",
            "",
        ]
    for row in rows:
        verdict = row["judge"]["verdict"] if row["judge"] else "error"
        reason = row["agent_error"] or row["judge_error"] or row["judge"]["rationale"]
        reason = reason.replace("|", "/").replace("\n", " ")
        calls = row.get("tool_calls")
        count = str(len(calls)) if calls is not None else "未采集"
        lines.append(
            f"| {row['id']} | {row['category']} | {verdict} | "
            f"{count} | {row['agent_seconds']} | {reason} |"
        )
    path.with_suffix(".md").write_text("\n".join(lines) + "\n", encoding="utf-8")


async def run_evaluation(args: argparse.Namespace) -> None:
    settings = get_settings()
    dataset = load_golden_dataset(args.golden)
    selected = [c for c in dataset.cases if c.split.value == args.split]
    cases = [c for c in selected if c.runnable and (not args.case_ids or c.id in args.case_ids)]
    graph = await chat.create_graph()
    judge = OpenAICompatibleJudge.from_settings(settings)
    report: dict[str, Any] = {
        "started_at": datetime.now(timezone.utc).isoformat(),
        "run_type": args.run_type,
        "gold_version": dataset.metadata.get("gold_version"),
        "git_commit": _git_commit(),
        "normalizer_sha": _sha256_files(
            [
                Path("src/datasheet_agent/normalization/tables.py"),
                Path("src/datasheet_agent/normalization/service.py"),
            ]
        ),
        "code_fingerprint": _code_fingerprint(),
        "strict_answer": os.getenv("DATASHEET_STRICT_ANSWER") == "1",
        "judge_code_sha": _sha256_file(Path("src/datasheet_agent/evaluation/judge.py")),
        "split": args.split,
        "model": settings.llm_model,
        "judge_model": judge.model,
        "runtime_config": {
            name: value
            for name, value in settings.model_dump(mode="json").items()
            if name.startswith(
                (
                    "retrieval_",
                    "rerank_",
                    "embedding_",
                    "elasticsearch_index",
                    "llm_max",
                    "llm_request",
                    "judge_llm_",
                )
            )
            and "key" not in name
        },
        "system_prompt": chat.SYSTEM_PROMPT,
        "prompt_sha256": hashlib.sha256(chat.SYSTEM_PROMPT.encode()).hexdigest(),
        "golden_sha256": hashlib.sha256(args.golden.read_bytes()).hexdigest(),
        "mcp_url": str(settings.agent_mcp_url) if settings.agent_mcp_url else "local-stdio",
        "timeout": args.timeout,
        "recursion_limit": args.recursion_limit,
        "concurrency": args.concurrency,
        "selected_ids": [c.id for c in cases],
        "skipped_ids": [c.id for c in selected if not c.runnable],
        "cases": [],
    }
    semaphore = asyncio.Semaphore(args.concurrency)

    async def one(case: GoldenCase) -> None:
        async with semaphore:
            row = await evaluate_case(
                graph, judge, case, timeout=args.timeout, recursion_limit=args.recursion_limit
            )
            report["cases"].append(row)
            report["cases"].sort(key=lambda r: r["id"])
            write_report(args.report, report)
            print(
                json.dumps(
                    {
                        "id": case.id,
                        "verdict": row["judge"]["verdict"] if row["judge"] else "error",
                        "seconds": row["agent_seconds"],
                    },
                    ensure_ascii=False,
                ),
                flush=True,
            )

    try:
        await asyncio.gather(*(one(c) for c in cases))
    finally:
        await judge.aclose()
        write_report(args.report, report)


def run() -> None:
    parser = argparse.ArgumentParser(description="Evaluate agent/chat.py using MCP tools")
    parser.add_argument("--golden", type=Path, default=Path("dataset/golden/eval_golden.yaml"))
    parser.add_argument("--split", required=True, choices=["tuning", "test"])
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--case-ids", type=int, nargs="+")
    parser.add_argument("--concurrency", type=int, default=2)
    parser.add_argument(
        "--run-type",
        default="rerun_agent",
        choices=["original_eval", "rerun_agent", "rejudge_only", "gold_modified"],
        help="标明本轮实验类型，报告按类型归档，禁止跨类型直接比分数",
    )
    parser.add_argument("--timeout", type=float, default=600)
    parser.add_argument("--recursion-limit", type=int, default=40)
    args = parser.parse_args()
    if args.concurrency < 1 or args.timeout <= 0 or args.recursion_limit < 1:
        parser.error("concurrency, timeout and recursion-limit must be positive")
    asyncio.run(run_evaluation(args))


if __name__ == "__main__":
    run()
