"""Validation of the native MinerU 4.x artifacts consumed by ingestion."""

from typing import Any


def validate_artifacts(middle: Any, content: Any) -> None:
    if not isinstance(middle, dict) or (middle.get("schema"), middle.get("schema_version")) != (
        "docvortex.middle",
        "2.0",
    ):
        raise ValueError("middle_json must use docvortex.middle schema 2.0")
    for name, payload in (("middle_json", middle), ("structured_content", content)):
        if not isinstance(payload, dict) or not isinstance(payload.get("pages"), list):
            raise ValueError(f"{name} must contain a pages array")
        if payload.get("is_full_document") is not True:
            raise ValueError(f"{name} must describe a full document")
        seen: set[int] = set()
        for page in payload["pages"]:
            if not isinstance(page, dict):
                raise ValueError(f"{name} page must be an object")
            index = page.get("page_idx")
            if type(index) is not int or index < 0 or index in seen:
                raise ValueError(f"{name} page_idx must be unique nonnegative integers")
            seen.add(index)
            if not isinstance(page.get("blocks"), list):
                raise ValueError(f"{name} page must contain a blocks array")
            for block in page["blocks"]:
                if not isinstance(block, dict) or not isinstance(block.get("type"), str):
                    raise ValueError(f"{name} block must have a type")
                if name == "structured_content" and not isinstance(block.get("content", ""), str):
                    raise ValueError("structured block content must be text")
    if [p["page_idx"] for p in middle["pages"]] != [p["page_idx"] for p in content["pages"]]:
        raise ValueError("middle_json and structured_content pages disagree")
