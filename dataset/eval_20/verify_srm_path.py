#!/usr/bin/env python3
"""Verify the production review path against real SRM credentials.

The review endpoint itself has no SRM auth headers; in development the MCP
server falls back to ``coclaw_empno`` / ``coclaw_token`` environment variables
(or the local UDS SSO at 19996). Start the app with those variables exported,
then run this script.

Usage:
    # App must have been started with coclaw_empno / coclaw_token exported.
    uv run --frozen python dataset/eval_20/verify_srm_path.py

    # Optional: use another question / base URL.
    uv run --frozen python dataset/eval_20/verify_srm_path.py \
        --question-id q001 --base-url http://127.0.0.1:8001
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

import httpx
import yaml

SOURCE = Path("/home/10362846/下载/langfuse_questions_selected_20_answers_merged.yaml")


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify the SRM-backed review path")
    parser.add_argument("--question-id", default="q001")
    parser.add_argument("--base-url", default="http://127.0.0.1:8001")
    parser.add_argument("--timeout", type=float, default=900)
    args = parser.parse_args()

    missing = [
        name for name in ("coclaw_empno", "coclaw_token") if not os.environ.get(name)
    ]
    if missing:
        raise SystemExit(
            "缺少 SRM 凭证环境变量："
            + ", ".join(missing)
            + "。请先用这些变量启动 8001 应用，或启动本地 SSO 19996。"
        )

    records = yaml.safe_load(SOURCE.read_text(encoding="utf-8"))
    record = next(
        (item for item in records if item["question_id"] == args.question_id), None
    )
    if record is None:
        raise SystemExit(f"unknown question_id: {args.question_id}")

    with httpx.Client(
        base_url=args.base_url.rstrip("/"),
        timeout=args.timeout,
        trust_env=False,
    ) as client:
        health = client.get("/health/live")
        health.raise_for_status()
        response = client.post(
            "/v1/datasheet-agent/ask", json={"question": record["question"]}
        )
        response.raise_for_status()
        payload = response.json()

    print(
        json.dumps(
            {
                "question_id": record["question_id"],
                "status": payload.get("status"),
                "items": len(payload.get("items") or []),
                "evidence": len(payload.get("evidence") or []),
                "warnings": payload.get("warnings") or [],
                "answer_prefix": str(payload.get("answer") or "")[:300],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    if payload.get("status") == "failed":
        raise SystemExit(
            "production review path failed; check app logs for resolve_datasheet / "
            "ingest_datasheet authentication errors"
        )


if __name__ == "__main__":
    main()
