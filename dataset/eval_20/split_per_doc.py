#!/usr/bin/env python3
"""把 20 道 Langfuse 题按文档拆成 74 个单手册用例。

拆分规则：
1. brand_match：gold 答案里能匹配到该文档的厂商/型号；
2. single_passthrough：该题本来就只有一份文档，整段 gold 即答案；
3. llm_split：gold 里没有明确厂商名，交给 LLM 抽取该文档对应片段；
4. manual：LLM 也抽不出，留空待人工补。
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path

import httpx
import yaml

from datasheet_agent.config import get_settings

SUFFIX = "（仅依据该手册回答，不要引用其他手册。）"


def load_source(path: Path) -> dict[str, dict]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return {item["question_id"]: item for item in data}


def load_local(directory: Path) -> list[dict]:
    docs: list[dict] = []
    for name in ("local_document_ids_multi.json", "local_document_ids.json", "q009_docx_ids.json"):
        path = directory / name
        if path.is_file():
            docs.extend(json.loads(path.read_text(encoding="utf-8")).get("documents", []))
    return docs


def match_entry(doc: dict, question: dict) -> dict | None:
    source = Path(doc.get("source") or "")
    for entry in question.get("document_answers") or []:
        path = Path(entry.get("attachment_path") or "")
        if path.name and path.name == source.name:
            return entry
        # 本地文件可能是 runtime/decrypted/<hash>.pdf 或 docx_sanitized/<hash>.docx，
        # 用附件目录名（64 位 hash）在本地路径里做包含匹配。
        if path.parent.name and path.parent.name in str(source):
            return entry
    return None


def names_of(entry: dict | None) -> list[str]:
    names: list[str] = []
    for item in (entry or {}).get("sources") or []:
        for key in ("brand_style", "brand_name"):
            value = (item.get(key) or "").strip()
            if len(value) >= 3 and value not in names:
                names.append(value)
    return names


def rule_split(answer: str, names: list[str]) -> str:
    lines = [line.strip() for line in answer.splitlines() if line.strip()]
    hits = [line for line in lines if any(name.lower() in line.lower() for name in names)]
    return "\n".join(hits)


def llm_split(question: str, answer: str, names: list[str]) -> str:
    settings = get_settings()
    if not settings.llm_url or not settings.llm_api_key:
        return ""
    prompt = (
        "下面是一道器件手册问题的汇总答案，涉及多个厂商/型号。\n"
        f"问题：{question}\n\n"
        f"汇总答案：\n{answer}\n\n"
        f"请只提取与这些厂商/型号相关的内容：{', '.join(names)}。\n"
        "如果答案没有提到该厂商/型号，found 设为 false。\n"
        '只输出 JSON：{"found": true/false, "answer": "提取到的内容"}'
    )
    try:
        response = httpx.post(
            f"{str(settings.llm_url).rstrip('/')}/chat/completions",
            headers={"Authorization": f"Bearer {settings.llm_api_key.get_secret_value()}"},
            json={
                "model": settings.llm_model,
                "temperature": 0,
                "messages": [{"role": "user", "content": prompt}],
            },
            timeout=60,
        )
        response.raise_for_status()
        content = response.json()["choices"][0]["message"]["content"]
        match = re.search(r"\{.*\}", content, re.S)
        if not match:
            return ""
        data = json.loads(match.group(0))
        return data.get("answer", "").strip() if data.get("found") else ""
    except Exception:  # noqa: BLE001
        return ""


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--source",
        type=Path,
        default=Path("/home/10362846/下载/langfuse_questions_selected_20_answers_merged.yaml"),
    )
    parser.add_argument("--eval-dir", type=Path, default=Path("dataset/eval_20"))
    parser.add_argument("--out", type=Path, default=Path("dataset/eval_20/single_per_doc.eval_golden.yaml"))
    parser.add_argument("--no-llm", action="store_true")
    args = parser.parse_args()

    source = load_source(args.source)
    docs = load_local(args.eval_dir)
    categories = {}
    for name in ("single_manual_3.eval_golden.yaml", "multi_manual_17.eval_golden.yaml"):
        data = yaml.safe_load((args.eval_dir / name).read_text(encoding="utf-8"))
        for case in data["cases"]:
            categories[case["question"].strip()] = (case["category"], case["difficulty"])

    cases = []
    stats = Counter()
    manual: list[dict] = []
    next_id = 101
    for doc in docs:
        for qid in doc.get("questions") or []:
            question = source[qid]
            answer = question.get("answer") or ""
            entry = match_entry(doc, question)
            names = names_of(entry)
            doc_count = len({x.get("attachment_path") for x in question.get("document_answers") or []})
            if doc_count <= 1:
                snippet, rule = answer.strip(), "single_passthrough"
            else:
                snippet, rule = rule_split(answer, names), "brand_match"
                if not snippet and not args.no_llm and names:
                    snippet, rule = llm_split(question["question"], answer, names), "llm_split"
                if not snippet:
                    rule = "manual"
                    manual.append({"qid": qid, "document_id": doc["document_id"], "names": names})
            stats[rule] += 1
            category, difficulty = categories.get(
                question["question"].strip(), ("parameter_lookup", "medium")
            )
            text = question["question"].strip() + SUFFIX
            cases.append(
                {
                    "id": next_id,
                    "difficulty": difficulty,
                    "data_source": "Trajectory",
                    "datasheet_name": Path(doc.get("source") or doc["document_id"]).stem[:80],
                    "material_code": question.get("material_code"),
                    "document_page_count": None,
                    "document_id": doc["document_id"],
                    "split": "test",
                    "category": category,
                    "runnable": bool(snippet) and rule != "manual",
                    "question": text,
                    "gold_answer": snippet or "（待人工补：该文档对应答案未抽取）",
                    "expected_response": "answer",
                    "answer_values": [],
                    "evidence": [
                        {
                            "evidence_id": "e1",
                            "page": None,
                            "type": "text",
                            "section": f"split:{qid}",
                            "quote": (snippet or "待人工补")[:300],
                        }
                    ],
                    "retrieval_requirements": [],
                    "source_review": {
                        "status": "ai_verified" if rule != "manual" else "blocked",
                        "notes": f"auto split from {qid}; rule={rule}",
                    },

                }
            )
            next_id += 1

    payload = {
        "schema_version": "1.3",
        "metadata": {
            "title": "Langfuse 20 题 · 按文档拆分的单手册用例",
            "source": str(args.source),
            "split_rules": dict(stats),
            "cases": len(cases),
        },
        "cases": cases,
    }
    args.out.write_text(yaml.safe_dump(payload, allow_unicode=True, sort_keys=False), encoding="utf-8")
    print(json.dumps({"cases": len(cases), "rules": dict(stats)}, ensure_ascii=False))
    if manual:
        print("manual:", json.dumps(manual, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
