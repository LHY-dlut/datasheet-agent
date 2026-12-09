"""Evaluate an explicit chat or structured-review path; record the actual entrypoint."""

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

from datasheet_agent.agent import chat, review
from datasheet_agent.agent.review_budget import REVIEW_GRAPH_RECURSION_LIMIT
from datasheet_agent.config import get_settings
from datasheet_agent.domain import Answer, AnswerConfidence, Evidence
from datasheet_agent.evaluation.judge import (
    OpenAICompatibleJudge,
    _evidence_limit,
    aggregate_judgments,
)
from datasheet_agent.evaluation.loader import load_golden_dataset
from datasheet_agent.evaluation.models import GoldenCase, JudgeResult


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
        if not isinstance(message, ToolMessage) or message.status == "error":
            continue
        artifact = message.artifact
        structured = (
            artifact.get("structured_content")
            if isinstance(artifact, dict)
            else getattr(artifact, "structured_content", None)
        )
        # 与Review主链一致：优先读取MCP结构化产物，正文可以只是短展示文本。
        payloads = (
            [review.decode_tool_result(message)]
            if structured is not None
            else tool_payloads(message.content)
        )
        for payload in payloads:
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


_PAGE_REF = re.compile(
    r"第\s*(?P<cn_start>\d{1,4})(?:\s*[-–—~至]\s*(?P<cn_end>\d{1,4}))?\s*页"
    r"|(?<![A-Za-z0-9_])(?:pages?|pp?\.)\s*(?P<en_start>\d{1,4})"
    r"(?:\s*[-–—~至]\s*(?P<en_end>\d{1,4}))?(?!\d|\.\d)",
    re.IGNORECASE,
)
_SECTION_REF = re.compile(
    r"(?:§\s*|(?<![A-Za-z0-9_])(?:sections?|chapters?|sec\.)\s*)"
    r"(?P<en>\d+(?:\.\d+)*)(?![\dA-Za-z_.])"
    r"|第\s*(?P<cn>\d+(?:\.\d+)*)\s*[章节]",
    re.IGNORECASE,
)


def page_references(answer: str) -> set[int]:
    """只识别明确页标记；不把第4脚、P2、DIP8或第7.5节误当页码。"""
    pages: set[int] = set()
    for match in _PAGE_REF.finditer(_MARKDOWN_NOISE.sub("", answer or "")):
        start = int(match.group("cn_start") or match.group("en_start"))
        end = int(match.group("cn_end") or match.group("en_end") or start)
        # 短范围覆盖实际的“第117–118页”；整册范围不能让所有候选自动变成引用。
        if 1 <= start <= end and end - start < 20:
            pages.update(range(start, end + 1))
    return pages


def section_references(answer: str) -> set[str]:
    """章节号必须带§/Section/第…节等标记，裸7.5可能是电压。"""
    cleaned = re.sub(r"[*_`~]", "", answer or "")
    return {match.group("en") or match.group("cn") for match in _SECTION_REF.finditer(cleaned)}


def _source_section_numbers(evidence: Evidence) -> set[str]:
    numbers: set[str] = set()
    for title in [evidence.section_title, evidence.section_leaf]:
        for part in (title or "").split(">"):
            match = re.match(r"\s*(\d+(?:\.\d+)*)(?:[.)])?(?=\s|$)", part.lstrip("# "))
            if match:
                numbers.add(match.group(1))
    return numbers


def evidence_relevance(answer: str, evidence: Evidence) -> float:
    """答案与证据的粗相关度：共享数字权重最高，其次共享词。

    先按相关度排序，避免真正支撑结论的块被配置的法官窗口挤掉。
    """
    answer_numbers = set(re.findall(r"\d+(?:\.\d+)?", answer or ""))
    text_numbers = set(re.findall(r"\d+(?:\.\d+)?", evidence.text or ""))
    shared_numbers = len(answer_numbers & text_numbers)
    answer_tokens = set(re.findall(r"[A-Za-z_]{3,}", (answer or "").lower()))
    text_tokens = set(re.findall(r"[A-Za-z_]{3,}", (evidence.text or "").lower()))
    shared_tokens = len(answer_tokens & text_tokens)
    # 答案显式写了 chunk_id 的证据必须排在前面，避免被法官窗口截掉；
    # 答案里提到的页码也加权，用于同名章节的消歧（仅影响排序，不删证据）。
    explicit = 1000 if evidence.chunk_id and evidence.chunk_id in (answer or "") else 0
    page_bonus = 500 if evidence.page and evidence.page in page_references(answer) else 0
    return explicit + page_bonus + shared_numbers * 10 + shared_tokens


def ambiguous_sections(evidence: list[Evidence]) -> list[str]:
    """同一叶子章节名跨多个页码时，提示可能存在同名章节（供审计，不影响选证）。"""
    pages: dict[str, set[int | None]] = {}
    for item in evidence:
        leaf = item.section_leaf or (item.section_title or "").split(">")[-1].strip()
        if not leaf:
            continue
        pages.setdefault(leaf, set()).add(item.page)
    ambiguous = [
        leaf
        for leaf, values in pages.items()
        if len({page for page in values if page is not None}) > 1
    ]
    return sorted(ambiguous)


def citation_match_reasons(answer: str, evidence: Evidence) -> list[str]:
    """解释定位匹配，不代表该块已经支撑所有声明。

    调用前必须由collected_evidence按单册document_id限定可见池。页码/章节号是该册
    内的候选范围，多手册不能只靠页码归属；不从数据库或金标补入Agent未见的正文。
    """
    if not answer:
        return []
    reasons = []
    if evidence.chunk_id and evidence.chunk_id in answer:
        reasons.append("chunk_id")
    answer_norm = normalize_citation_text(answer)
    candidates = [evidence.section_title, evidence.section_leaf]
    candidates.extend(section_title_variants(evidence.section_title))
    for candidate in candidates:
        if candidate and normalize_citation_text(candidate) in answer_norm:
            reasons.append("section_text")
            break
    # “§7.5”应匹配带完整标题的7.5及其子节，但不能误配7.50或反向猜父节内容。
    if any(
        source == reference or source.startswith(reference + ".")
        for reference in section_references(answer)
        for source in _source_section_numbers(evidence)
    ):
        reasons.append("section_number")
    if evidence.page is not None and evidence.page in page_references(answer):
        reasons.append("page")
    return reasons


def cites_evidence(answer: str, evidence: Evidence) -> bool:
    """兼容稳定chunk_id、章节标题/明确章节号及单册明确页码定位。"""
    return bool(citation_match_reasons(answer, evidence))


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
        # 仅按答案明确写出的定位关联本册工具证据；页码支持与Agent系统提示词一致。
        cited = [e for e in available if cites_evidence(row["answer"], e)]
        cited.sort(key=lambda e: evidence_relevance(row["answer"], e), reverse=True)
        # 报告里分开记录"取到的证据"和"真正送进裁判的证据"，便于审计漏送。
        row["cited_evidence_ids"] = [e.chunk_id for e in cited]
        row["retrieved_evidence_count"] = len(available)
        row["cited_evidence_count"] = len(cited)
        row["citation_match_reasons"] = {
            e.chunk_id: citation_match_reasons(row["answer"], e) for e in cited
        }
        # 审计和真正构造 Judge 请求使用同一配置，防止默认值或覆盖值变化后漏记引用。
        limit = _evidence_limit()
        row["judge_evidence_limit"] = limit
        row["judge_evidence_ids"] = [e.chunk_id for e in cited[:limit]]
        row["judge_evidence_dropped"] = max(0, len(cited) - limit)
        row["judge_evidence_text_truncated"] = sum(1 for e in cited[:limit] if len(e.text) > 3000)
        cited_ids = {e.chunk_id for e in cited}
        row["ambiguous_sections"] = ambiguous_sections(cited)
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
        "agent_path": report.get("agent_path", "chat"),
        "citation_binding": report.get("citation_binding"),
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
            encoding="utf-8",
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
        f"Agent路径：{report.get('agent_path', 'chat')}；"
        f"引用绑定：{report.get('citation_binding', 'answer_locators')}",
        "",
        f"Agent 完成：{report['agent_completed']}/{len(rows)}；"
        f"全量通过率：{report['pass_rate_all_attempted']:.1%}",
        "",
        f"跳过（runnable=false）：{report['skipped_ids']}",
        "",
        "裁判仅使用答案明确引用的 chunk_id/章节对应工具证据；"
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
        lines.append(
            f"| {row['id']} | {row['category']} | {verdict} | "
            f"{len(row['tool_calls'])} | {row['agent_seconds']} | {reason} |"
        )
    path.with_suffix(".md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def route_cases(cases: list[GoldenCase], corpus_lock: Path) -> list[GoldenCase]:
    """已上传语料用锁文件绑定真实ID；不把legacy身份校验误当作实际路由。"""
    payload = json.loads(corpus_lock.read_text(encoding="utf-8"))
    documents = payload.get("documents") if isinstance(payload, dict) else None
    if not isinstance(documents, list):
        raise ValueError("corpus-lock必须包含documents数组")
    mapping: dict[str, str] = {}
    for document in documents:
        part, identity = document.get("part"), document.get("document_id")
        if (
            not isinstance(part, str)
            or not part.strip()
            or not isinstance(identity, str)
            or not identity.strip()
        ):
            raise ValueError("corpus-lock的part/document_id必须是非空字符串")
        if part in mapping:
            raise ValueError(f"corpus-lock包含重复手册：{part}")
        digest = document.get("upload_sha256")
        if digest is not None and (
            not isinstance(digest, str)
            or not re.fullmatch(r"[0-9a-f]{64}", digest)
            or identity != f"doc-{digest[:32]}"
        ):
            raise ValueError(f"corpus-lock的上传SHA与document_id不一致：{part}")
        mapping[part] = identity
    missing = sorted({case.datasheet_name for case in cases} - mapping.keys())
    if missing:
        raise ValueError(f"corpus-lock缺少目标手册：{', '.join(missing)}")
    return [case.model_copy(update={"document_id": mapping[case.datasheet_name]}) for case in cases]


async def run_evaluation(args: argparse.Namespace) -> None:
    settings = get_settings()
    dataset = load_golden_dataset(args.golden)
    selected = [c for c in dataset.cases if c.split.value == args.split]
    cases = [c for c in selected if c.runnable and (not args.case_ids or c.id in args.case_ids)]
    original_document_ids = {case.id: case.document_id for case in cases}
    corpus_lock = getattr(args, "corpus_lock", None)
    if corpus_lock is not None:
        cases = route_cases(cases, corpus_lock)
    agent_path = getattr(args, "agent_path", "chat")
    if agent_path == "review" and args.report.exists():
        raise ValueError("Review新实验必须使用新报告路径，不得覆盖历史评测")
    runtime = await review.build_runtime(settings) if agent_path == "review" else None
    graph = await chat.create_graph() if agent_path == "chat" else None
    prompt = review.SYSTEM_PROMPT if agent_path == "review" else chat.system_prompt()
    judge = OpenAICompatibleJudge.from_settings(settings)
    report: dict[str, Any] = {
        "started_at": datetime.now(timezone.utc).isoformat(),
        "run_type": args.run_type,
        "gold_version": dataset.metadata.get("gold_version"),
        "git_commit": _git_commit(),
        "agent_path": agent_path,
        "citation_binding": "structured_item_ids" if agent_path == "review" else "answer_locators",
        "corpus_lock_sha256": _sha256_file(corpus_lock) if corpus_lock is not None else None,
        "normalizer_sha": _sha256_files(
            [
                Path("src/datasheet_agent/normalization/tables.py"),
                Path("src/datasheet_agent/normalization/service.py"),
            ]
        ),
        "code_fingerprint": _code_fingerprint(),
        "strict_answer": (os.getenv("DATASHEET_STRICT_ANSWER", "1") != "0")
        if agent_path == "chat"
        else None,
        "judge_evidence_limit": _evidence_limit(),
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
        "system_prompt": prompt,
        "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
        "golden_sha256": hashlib.sha256(args.golden.read_bytes()).hexdigest(),
        "mcp_url": str(settings.agent_mcp_url) if settings.agent_mcp_url else "local-stdio",
        "timeout": args.timeout,
        "recursion_limit": REVIEW_GRAPH_RECURSION_LIMIT
        if agent_path == "review"
        else args.recursion_limit,
        "review_max_tool_calls": settings.review_max_tool_calls if runtime is not None else None,
        "review_max_model_calls": settings.review_max_model_calls if runtime is not None else None,
        "concurrency": args.concurrency,
        "selected_ids": [c.id for c in cases],
        "skipped_ids": [c.id for c in selected if not c.runnable],
        "cases": [],
    }
    print(
        json.dumps(
            {
                "agent_path": agent_path,
                "citation_binding": report["citation_binding"],
                "prompt_sha256": report["prompt_sha256"],
            },
            ensure_ascii=False,
        ),
        flush=True,
    )
    semaphore = asyncio.Semaphore(args.concurrency)

    async def one(case: GoldenCase) -> None:
        async with semaphore:
            if runtime is not None:
                from datasheet_agent.evaluation.review import evaluate_review_case

                row = await evaluate_review_case(runtime, judge, case, timeout=args.timeout)
            else:
                row = await evaluate_case(
                    graph, judge, case, timeout=args.timeout, recursion_limit=args.recursion_limit
                )
            row["original_document_id"] = original_document_ids[case.id]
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


def run(*, default_agent_path: str = "chat") -> None:
    parser = argparse.ArgumentParser(description="Evaluate the explicit chat/review MCP agent path")
    parser.add_argument("--agent-path", choices=["chat", "review"], default=default_agent_path)
    parser.add_argument("--corpus-lock", type=Path, help="绑定已入库文档ID，不修改问题或Gold")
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


def run_review() -> None:
    """结构化查证评测入口；旧evaluate-chat命令仍可复现历史自由文本基线。"""
    run(default_agent_path="review")


if __name__ == "__main__":
    run()
