"""Validation of the native MinerU 4.x artifacts consumed by ingestion."""

import hashlib
import logging
from pathlib import Path
from typing import Any

from pypdf import PdfReader

logger = logging.getLogger(__name__)


def validate_artifacts(
    middle: Any, content: Any, *, source_pdf: Path | None = None, expected_sha256: str | None = None
) -> None:
    """校验原生页序，仅在证实空白时为内存中的 middle 页补齐 blocks。"""
    if not isinstance(middle, dict) or (middle.get("schema"), middle.get("schema_version")) != (
        "docvortex.middle",
        "2.0",
    ):
        raise ValueError("middle_json must use docvortex.middle schema 2.0")
    omitted: list[int] = []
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
            if name == "middle_json" and page.keys() == {"page_idx"}:
                omitted.append(index)
                continue
            if not isinstance(page.get("blocks"), list):
                raise ValueError(f"{name} page must contain a blocks array")
            for block in page["blocks"]:
                if not isinstance(block, dict) or not isinstance(block.get("type"), str):
                    raise ValueError(f"{name} block must have a type")
                if name == "structured_content" and not isinstance(block.get("content", ""), str):
                    raise ValueError("structured block content must be text")
    indices = [p["page_idx"] for p in middle["pages"]]
    if indices != [p["page_idx"] for p in content["pages"]]:
        raise ValueError("middle_json and structured_content pages disagree")
    if not omitted:
        return
    # 两份产物都按源页号连续覆盖，下面才能用 index 同时定位 PDF 页和 JSON 页。
    if source_pdf is None or expected_sha256 is None or indices != list(range(len(indices))):
        raise ValueError("middle_json page missing blocks without complete PDF page coverage")
    for index in omitted:
        if content["pages"][index]["blocks"] != []:
            raise ValueError(f"middle_json missing blocks for nonempty structured page {index + 1}")
    try:
        with source_pdf.open("rb") as stream:
            # 在同一文件句柄上核验身份再读页面，不能用另一份同页数 PDF 证明空白。
            digest = hashlib.sha256()
            for part in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(part)
            matches_source = digest.hexdigest() == expected_sha256
            blank = False
            if matches_source:
                stream.seek(0)
                reader = PdfReader(stream, strict=True)
                blank = len(reader.pages) == len(indices)
            # /Resources 自身不绘制内容。即使提取不到文字，含绘图流或注释的页仍须拒绝。
            if blank:
                for index in omitted:
                    page = reader.pages[index]
                    if "/Contents" in page or "/Annots" in page:
                        blank = False
                        break
    except Exception as exc:
        raise ValueError(
            f"cannot verify middle_json missing blocks against source PDF ({type(exc).__name__})"
        ) from None
    if not matches_source:
        raise ValueError("source PDF hash does not match the document identity")
    if not blank:
        raise ValueError("middle_json page missing blocks without a verified blank source PDF page")
    for index in omitted:
        middle["pages"][index]["blocks"] = []
        logger.info(
            "Verified empty source PDF page %d for omitted middle_json blocks", index + 1,
            extra={"stage": "artifact.verify_blank_page", "event": "completed", "page": index + 1},
        )
