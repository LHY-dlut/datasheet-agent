"""把内部逐册参考答案整理为候选题；不生成器件事实，不推断人工审核状态。"""

from __future__ import annotations

import hashlib
import re
from pathlib import PurePosixPath
from typing import Any

from datasheet_agent.evaluation.models import GoldenCase

_ATTACHMENT = re.compile(r"/documents/([a-f0-9]{64})/([^/]+)$")


def _draft_question(
    parent: dict[str, Any], models: list[str], file_name: str, edits: list[dict[str, str]]
) -> str:
    original = parent["question"]
    if not isinstance(original, str) or not original.strip():
        raise ValueError("parent question must be nonempty text")
    # 闭集单册不再让模型按父题物料代码重新选册；原始问题仍完整保存在parents中。
    scoped = re.sub(r"^器件代码为[0-9]{12}[，,]\s*", "", original.strip())
    for edit in edits:
        if not edit.get("reason") or scoped.count(edit["old"]) != 1:
            raise ValueError(f"scope edit no longer matches {parent['question_id']}")
        scoped = scoped.replace(edit["old"], edit["new"], 1)
    return (
        f"仅根据指定的这一份手册，针对目标型号 {'、'.join(models) or file_name} 作答。\n"
        "下面保留父题的查询字段和条件；涉及跨手册并集、比较时，本题只提取本册信息。\n" + scoped
    )


def split_manual_cases(
    records: list[dict[str, Any]],
    source_sha256: str,
    scope_edits: dict[str, list[dict[str, str]]] | None = None,
) -> dict[str, Any]:
    children: list[dict[str, Any]] = []
    parents: list[dict[str, Any]] = []
    seen_parents: set[str] = set()
    for parent in records:
        parent_id = str(parent["question_id"])
        if parent_id in seen_parents:
            raise ValueError(f"duplicate parent: {parent_id}")
        seen_parents.add(parent_id)
        edits = (scope_edits or {}).get(parent_id, [])
        groups: dict[str, dict[str, Any]] = {}
        child_ids = []
        for manual in parent["document_answers"]:
            match = _ATTACHMENT.search(manual["attachment_path"])
            if not match or PurePosixPath(match[2]).suffix.lower() not in {".pdf", ".docx"}:
                raise ValueError(f"invalid manual identity in {parent_id}")
            sha, file_name = match.groups()
            answer = manual.get("answer")
            quotes = manual.get("原文引用") or []
            if not isinstance(answer, str) or not answer.strip():
                raise ValueError(f"missing per-manual reference in {parent_id}: {file_name}")
            # 同一父题同一文件只保留一题；不同参考答案不擅自合并，必须先裁决。
            if sha in groups:
                if groups[sha]["gold_answer"] != answer:
                    raise ValueError(f"conflicting references for one manual in {parent_id}")
                child = groups[sha]
                child["attachment_paths"].append(manual["attachment_path"])
                for quote in quotes:
                    if quote not in child["reference_quotes"]:
                        child["reference_quotes"].append(quote)
                models = child["target_models"]
                models.extend(
                    s["brand_style"]
                    for s in manual.get("sources", [])
                    if s.get("brand_style") and s["brand_style"] not in models
                )
                child["question"] = _draft_question(parent, models, child["file_name"], edits)
                continue
            models = list(
                dict.fromkeys(
                    s["brand_style"] for s in manual.get("sources", []) if s.get("brand_style")
                )
            )
            child_id = f"{parent_id}-{sha[:12]}"
            question = _draft_question(parent, models, file_name, edits)
            flags = [
                "question_scope_review",
                "reference_vs_original_review",
                "document_readiness_unknown",
            ]
            if not quotes:
                # 原集的无答案/附件不匹配项可能没有引文，保留其分母并明确阻塞，不能补造。
                flags.append("reference_quotes_missing")
            if "MD" in answer or "解析" in answer:
                flags.append("reference_may_describe_parser_limit")
            if parent.get("issues"):
                flags.append("parent_has_review_notes")
            child = {
                "id": len(children) + 1,
                "child_id": child_id,
                "parent_id": parent_id,
                "source_sha256": sha,
                "expected_document_id": "doc-" + sha[:32],
                "file_name": file_name,
                "attachment_paths": [manual["attachment_path"]],
                "target_models": models,
                "question": question,
                "question_scope_edits": edits,
                "gold_answer": answer,
                "reference_quotes": list(dict.fromkeys(quotes)),
                "review_status": "candidate",
                "review_flags": flags,
                "expected_response": "needs_review",
                "source_review_status": parent.get("review_status"),
            }
            children.append(child)
            groups[sha] = child
            child_ids.append(child_id)
        if not child_ids:
            raise ValueError(f"parent has no manual: {parent_id}")
        parents.append(
            {
                "parent_id": parent_id,
                "original_question": parent["question"],
                "original_answer": parent["answer"],
                "child_ids": child_ids,
                "source_status": parent.get("status"),
                "source_issues": parent.get("issues") or [],
            }
        )
    return {
        "schema_version": "internal-manual-candidates-1",
        "metadata": {
            "source_sha256": source_sha256,
            "parent_count": len(parents),
            "child_count": len(children),
            "unique_manuals": len({c["source_sha256"] for c in children}),
            "status": "candidate_not_a_verified_benchmark",
            "note": (
                "仅复用逐册答案；父题金标未改，参考引文不进入在线问题；未确认原件就绪或人工终审。"
            ),
        },
        "parents": parents,
        "cases": children,
    }


def source_digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def reviewed_case(child: dict[str, Any], review: dict[str, Any]) -> GoldenCase:
    """显式审核后复用现有评测契约；不从参考答案自动猜题型或应答/拒答行为。"""
    for field in (
        "question",
        "category",
        "expected_response",
        "review_status",
        "reviewed_by",
        "reviewed_at",
        "notes",
    ):
        if not isinstance(review.get(field), str) or not review[field].strip():
            raise ValueError(f"review requires {field}: {child['child_id']}")
    if review["review_status"] not in {"ai_verified", "human_verified"}:
        raise ValueError(f"review_status must explicitly identify AI or human: {child['child_id']}")
    if not child["reference_quotes"]:
        raise ValueError(f"review cannot approve missing reference quotes: {child['child_id']}")
    name = "internal_" + child["source_sha256"][:16]
    # 现有schema要求legacy标签。实际内容寻址ID只在运行时映射，不为适配改金标验证器。
    return GoldenCase.model_validate(
        {
            "id": child["id"],
            "difficulty": "medium",
            "data_source": "Trajectory",
            "datasheet_name": name,
            "document_page_count": None,
            "document_id": "legacy:" + name,
            "split": "test",
            "category": review["category"],
            "runnable": True,
            "question": review["question"],
            "gold_answer": child["gold_answer"],
            "expected_response": review["expected_response"],
            "evidence": [
                {
                    "evidence_id": f"{child['child_id']}-ref-{i}",
                    "page": None,
                    "type": "text",
                    "section": "source reference",
                    "quote": quote,
                }
                for i, quote in enumerate(child["reference_quotes"], start=1)
            ],
            "source_review": {
                # 审核主体必须显式保留，不能把助手核验自动升级为人工金标。
                "status": review["review_status"],
                "notes": (f"{review['reviewed_by']} at {review['reviewed_at']}: {review['notes']}"),
            },
        }
    )
