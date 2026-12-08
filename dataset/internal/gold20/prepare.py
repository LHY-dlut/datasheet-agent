"""离线生成内部逐册候选及资料就绪清单；不访问模型、SRM或数据库。"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import yaml

from datasheet_agent.evaluation.internal_split import source_digest, split_manual_cases

ROOT = Path(__file__).resolve().parents[3]
SOURCE = ROOT / "dataset/sche_review_traj/langfuse_questions_selected_20_answers.yaml"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=SOURCE)
    parser.add_argument(
        "--scope-rules", type=Path, default=Path(__file__).with_name("scope_rules.json")
    )
    parser.add_argument(
        "--output", type=Path, default=Path(__file__).parent / "manual_candidates.yaml"
    )
    parser.add_argument("--documents-root", type=Path, help="包含原始 attachment_path 的资料根目录")
    parser.add_argument("--check", action="store_true", help="校验候选未漂移，不写回候选")
    args = parser.parse_args()
    source = args.source.read_bytes()
    rules = args.scope_rules.read_bytes()
    payload = split_manual_cases(yaml.safe_load(source), source_digest(source), json.loads(rules))
    payload["metadata"]["scope_rules_sha256"] = source_digest(rules)
    text = yaml.safe_dump(payload, allow_unicode=True, sort_keys=False, width=100)
    if args.check:
        if not args.output.is_file() or args.output.read_text(encoding="utf-8") != text:
            raise SystemExit(
                "candidate snapshot differs from source; inspect changes before regeneration"
            )
    else:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding="utf-8")
    # 文件未提供时记unknown，不把资料不可用伪装成手册本身无答案。
    inventory = []
    for case in payload["cases"]:
        state = "unknown"
        if args.documents_root is not None:
            root = args.documents_root.resolve()
            paths = [(root / rel).resolve() for rel in case["attachment_paths"]]
            if any(not path.is_relative_to(root) for path in paths):
                raise ValueError("attachment path escapes documents root")
            existing = next((path for path in paths if path.is_file()), None)
            state = (
                "missing"
                if existing is None
                else (
                    "source_verified"
                    if source_digest(existing.read_bytes()) == case["source_sha256"]
                    else "hash_mismatch"
                )
            )
        inventory.append(
            {
                "child_id": case["child_id"],
                "parent_id": case["parent_id"],
                "expected_document_id": case["expected_document_id"],
                "source_state": state,
                "review_status": case["review_status"],
            }
        )
    summary = {**payload["metadata"], "model_calls": 0, "inventory": inventory}
    if not args.check:
        args.output.with_suffix(".inventory.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    print(
        json.dumps(
            {
                k: summary[k]
                for k in ("parent_count", "child_count", "unique_manuals", "model_calls")
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
