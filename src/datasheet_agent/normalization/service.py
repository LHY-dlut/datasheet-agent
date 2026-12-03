"""Normalize MinerU artifacts into stable, evidence-addressable chunks."""

from __future__ import annotations

import hashlib
import json
import math
import re
from contextlib import ExitStack
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from llama_index.core.schema import TextNode

from datasheet_agent.domain import BoundingBox, Chunk, Document, DocumentStatus, ElementType
from datasheet_agent.normalization.artifacts import validate_artifacts
from datasheet_agent.normalization.pdf_figure_text import PdfFigureText, figure_text_parts
from datasheet_agent.normalization.retrieval_text import enrich_retrieval_text
from datasheet_agent.normalization.tables import (
    clip_head_tail,
    expand_html_table,
    retrieval_column_headers,
)

_WHITESPACE = re.compile(r"\s+")
_SENTENCE_BREAK = re.compile(r"(?<=[.!?;])\s+")
_MARKDOWN_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
_HTML_TAG = re.compile(r"<[^>]+>")


@dataclass(frozen=True)
class NormalizationResult:
    chunks: list[Chunk]
    nodes: list[TextNode]


class DatasheetNormalizer:
    """Chunk MinerU 4.x ordered structured blocks, preserving PDF evidence."""

    def __init__(
        self,
        *,
        max_text_length: int = 1_200,
        max_table_row_chars: int = 4_000,
        max_columns_chars: int = 2_000,
    ) -> None:
        self.max_text_length = max_text_length
        # Deterministic guardrails for degenerate tables (see case54's 960-column
        # VID table).  Normal datasheet rows and header sets stay far below both
        # budgets, so their rendering is byte-identical to before.
        self.max_table_row_chars = max_table_row_chars
        self.max_columns_chars = max_columns_chars

    def normalize(self, document: Document) -> NormalizationResult:
        if document.structured_content_path and document.middle_json_path:
            content = json.loads(document.structured_content_path.read_text(encoding="utf-8"))
            middle = json.loads(document.middle_json_path.read_text(encoding="utf-8"))
            validate_artifacts(
                middle,
                content,
                source_pdf=document.source_path
                if document.source_type == "application/pdf"
                else None,
                expected_sha256=document.sha256,
            )
            if (
                document.source_type == "application/pdf"
                and document.page_count
                and [p["page_idx"] for p in content["pages"]] != list(range(document.page_count))
            ):
                raise ValueError("parsed pages do not cover the full source PDF")
            records = [
                {**block, "page_idx": page["page_idx"]}
                for page in content["pages"]
                for block in page["blocks"]
            ]
            page_sizes = self._page_sizes(content)
            table_html = self._table_html(middle)
            with ExitStack() as stack:
                figure_text = (
                    PdfFigureText(document.source_path, stack)
                    if document.source_type == "application/pdf"
                    else None
                )
                chunks = self._normalize_structured_content(
                    document, records, page_sizes, table_html, figure_text
                )
        elif document.is_legacy and document.markdown_path:
            chunks = self._normalize_markdown(document, document.markdown_path)
        else:
            raise ValueError("document requires MinerU 4.x structured_content and middle_json")

        chunks = self._with_neighbors(chunks)
        return NormalizationResult(chunks=chunks, nodes=[self._to_node(chunk) for chunk in chunks])

    def write_jsonl(self, result: NormalizationResult, output_path: Path) -> Path:
        """Atomically persist chunks in the portable Stage 3 artifact format."""
        output_path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path = output_path.with_suffix(output_path.suffix + ".tmp")
        with temporary_path.open("w", encoding="utf-8") as stream:
            for chunk in result.chunks:
                stream.write(json.dumps(chunk.model_dump(mode="json"), ensure_ascii=False))
                stream.write("\n")
        temporary_path.replace(output_path)
        return output_path

    @staticmethod
    def _page_sizes(payload: dict[str, Any]) -> dict[int, tuple[float, float]]:
        pages = payload.get("extensions", {}).get("docvortex_layout", {}).get("pages", [])
        sizes: dict[int, tuple[float, float]] = {}
        for page in pages:
            index = page.get("page_idx")
            width, height = page.get("width_pt"), page.get("height_pt")
            if (
                isinstance(index, int)
                and isinstance(width, (int, float))
                and isinstance(height, (int, float))
                and math.isfinite(width)
                and math.isfinite(height)
                and width > 0
                and height > 0
            ):
                sizes[index] = (float(width), float(height))
        return sizes

    @staticmethod
    def _table_html(middle: dict[str, Any]) -> dict[tuple[int, tuple[float, ...]], str]:
        # Structured Content renders simple tables as Markdown. Read their native
        # HTML bodies from MiddleJson to retain rowspan/colspan semantics.
        tables: dict[tuple[int, tuple[float, ...]], str] = {}
        for page in middle["pages"]:
            for block in page["blocks"]:
                if block["type"] != "table" or not _valid_bbox(block.get("bbox")):
                    continue
                for child in block.get("content", []):
                    if isinstance(child, dict) and child.get("type") == "table_body":
                        html = child.get("content")
                        if isinstance(html, str) and "<table" in html.lower():
                            tables[(page["page_idx"], tuple(block["bbox"]))] = html
        return tables

    def _normalize_structured_content(
        self,
        document: Document,
        records: list[dict[str, Any]],
        page_sizes: dict[int, tuple[float, float]],
        table_html: dict[tuple[int, tuple[float, ...]], str],
        figure_text: PdfFigureText | None = None,
    ) -> list[Chunk]:
        headings: list[tuple[int, str]] = []
        chunks: list[Chunk] = []
        previous_table_title: str | None = None

        for ordinal, record in enumerate(records):
            raw_type = str(record.get("type", "")).lower()
            text = self._record_text(record)
            page_index = int(record["page_idx"])
            page = page_index + 1 if isinstance(page_index, int) and page_index >= 0 else None
            bbox = self._bbox(record.get("bbox"), page_index, page_sizes)

            if raw_type in {"header", "footer", "page_number"}:
                continue
            if raw_type in {"doc_title", "paragraph_title"}:
                if text:
                    level = int(record.get("level", 1))
                    self._append_heading(headings, max(level, 1), text)
                    chunks.extend(
                        self._text_chunks(
                            document,
                            text,
                            ElementType.HEADING,
                            headings,
                            page,
                            bbox,
                            ordinal,
                        )
                    )
                    previous_table_title = text
                continue

            if raw_type == "table":
                raw_bbox = record.get("bbox")
                html = table_html.get((page_index, tuple(raw_bbox))) if raw_bbox else None
                table = self._parse_native_table(html or text)
                caption = self._joined(record.get("captions")) or previous_table_title
                footnotes = self._as_text_list(record.get("footnotes"))
                chunks.extend(
                    self._table_chunks(
                        document,
                        table,
                        headings,
                        caption,
                        footnotes,
                        page,
                        bbox,
                        ordinal,
                    )
                )
                previous_table_title = None
                continue

            if raw_type in {"image", "figure", "chart"}:
                captions = self._as_text_list(record.get("captions"))
                notes = self._as_text_list(record.get("footnotes"))
                source = record.get("image_source")
                image = f"![image]({source})" if isinstance(source, str) else ""
                text = " ".join([*captions, text, *notes, image]).strip()
                if text:
                    chunks.extend(
                        self._text_chunks(
                            document,
                            text,
                            ElementType.FIGURE,
                            headings,
                            page,
                            bbox,
                            ordinal,
                        )
                    )
                if figure_text is not None and bbox is not None:
                    native_text = figure_text.text(page_index, bbox)
                    if native_text and native_text not in text:
                        # 单独保留原图 Chunk，文字补证共用同一图框，禁止凭字串推断连线关系。
                        chunks.extend(
                            self._text_chunks(
                                document,
                                native_text,
                                ElementType.FIGURE,
                                headings,
                                page,
                                bbox,
                                ordinal,
                                source_prefix="PDF 图内文字层：",
                            )
                        )
                continue

            if raw_type == "equation" and record.get("image_source"):
                text = f"{text} ![equation]({record['image_source']})".strip()
            if not text:
                continue
            element_type = self._element_type(raw_type, text)
            chunks.extend(
                self._text_chunks(
                    document,
                    text,
                    element_type,
                    headings,
                    page,
                    bbox,
                    ordinal,
                )
            )
        return chunks

    def _normalize_markdown(self, document: Document, path: Path) -> list[Chunk]:
        headings: list[tuple[int, str]] = []
        chunks: list[Chunk] = []
        paragraphs: list[str] = []
        ordinal = 0

        def flush() -> None:
            nonlocal ordinal
            text = _clean_text(" ".join(paragraphs))
            if text:
                chunks.extend(
                    self._text_chunks(
                        document, text, ElementType.PARAGRAPH, headings, None, None, ordinal
                    )
                )
                ordinal += 1
            paragraphs.clear()

        lines = path.read_text(encoding="utf-8").splitlines()
        line_index = 0
        while line_index < len(lines):
            raw_line = lines[line_index]
            heading = _MARKDOWN_HEADING.match(raw_line)
            if heading:
                flush()
                heading_text = _clean_text(heading.group(2))
                self._append_heading(headings, len(heading.group(1)), heading_text)
                chunks.extend(
                    self._text_chunks(
                        document,
                        heading_text,
                        ElementType.HEADING,
                        headings,
                        None,
                        None,
                        line_index,
                    )
                )
            elif "<table" in raw_line.lower():
                flush()
                table_lines = [raw_line]
                while "</table>" not in table_lines[-1].lower() and line_index + 1 < len(lines):
                    line_index += 1
                    table_lines.append(lines[line_index])
                table = self._parse_table("\n".join(table_lines))
                chunks.extend(
                    self._table_chunks(
                        document,
                        table,
                        headings,
                        headings[-1][1] if headings else None,
                        [],
                        None,
                        None,
                        ordinal,
                    )
                )
                ordinal += 1
            elif not raw_line.strip():
                flush()
            elif not raw_line.lstrip().startswith("!"):
                paragraphs.append(raw_line)
            line_index += 1
        flush()
        return chunks

    @staticmethod
    def _append_heading(headings: list[tuple[int, str]], level: int, text: str) -> None:
        while headings and headings[-1][0] >= level:
            headings.pop()
        headings.append((level, text))

    def _table_chunks(
        self,
        document: Document,
        table: list[list[str]],
        headings: list[tuple[int, str]],
        title: str | None,
        footnotes: list[str],
        page: int | None,
        bbox: BoundingBox | None,
        ordinal: int,
    ) -> list[Chunk]:
        if not table:
            return []
        headers, data_rows, conditions = self._table_header_and_rows(table)
        # The Columns context keeps only headers the parser actually read; the
        # synthetic column_N placeholders would bury them and bloat the chunk.
        context_headers = retrieval_column_headers(headers)
        result: list[Chunk] = []
        parent_id = self._section_id(document.document_id, headings, page)
        for row_index, row in enumerate(data_rows):
            row_text = clip_head_tail(
                " | ".join(
                    f"{headers[index] if index < len(headers) else f'column_{index + 1}'}: {value}"
                    for index, value in enumerate(row)
                    if value
                ),
                self.max_table_row_chars,
            )
            if not row_text:
                continue
            parts = [*self._heading_path(headings)]
            if title:
                parts.append(f"Table: {title}")
            if context_headers:
                columns = clip_head_tail(" | ".join(context_headers), self.max_columns_chars)
                parts.append("Columns: " + columns)
            # 保留原表说明及表行的顺序，检索和最终引用都能读到同一测试条件。
            source_text = "\n".join([*conditions, row_text])
            parts.append(source_text)
            if footnotes:
                parts.append("Notes: " + " ".join(footnotes))
            retrieval_text = enrich_retrieval_text("\n".join(parts))
            chunk_id = self._chunk_id(
                document.document_id, "table_row", page, headings, source_text, ordinal, row_index
            )
            result.append(
                Chunk(
                    chunk_id=chunk_id,
                    document_id=document.document_id,
                    parent_id=parent_id,
                    element_type=ElementType.TABLE_ROW,
                    heading_path=self._heading_path(headings),
                    table_title=title,
                    column_headers=headers,
                    row_text=row_text,
                    conditions=conditions,
                    footnotes=footnotes,
                    manufacturer=document.manufacturer,
                    mpn=document.mpn,
                    page=page,
                    bbox=bbox,
                    text=source_text,
                    retrieval_text=retrieval_text,
                )
            )
        return result

    def _text_chunks(
        self,
        document: Document,
        text: str,
        element_type: ElementType,
        headings: list[tuple[int, str]],
        page: int | None,
        bbox: BoundingBox | None,
        ordinal: int,
        *,
        source_prefix: str = "",
    ) -> list[Chunk]:
        parent_id = self._section_id(document.document_id, headings, page)
        result: list[Chunk] = []
        parts = (
            figure_text_parts(text, max(1, self.max_text_length - len(source_prefix)))
            if source_prefix
            else self._split_text(text)
        )
        for part_index, part in enumerate(parts):
            part = source_prefix + part
            path = self._heading_path(headings)
            retrieval_text = enrich_retrieval_text("\n".join([*path, part]) if path else part)
            result.append(
                Chunk(
                    chunk_id=self._chunk_id(
                        document.document_id,
                        element_type.value,
                        page,
                        headings,
                        part,
                        ordinal,
                        part_index,
                    ),
                    document_id=document.document_id,
                    parent_id=parent_id,
                    element_type=element_type,
                    heading_path=path,
                    manufacturer=document.manufacturer,
                    mpn=document.mpn,
                    page=page,
                    bbox=bbox,
                    text=part,
                    retrieval_text=retrieval_text,
                )
            )
        return result

    def _split_text(self, text: str) -> list[str]:
        text = _clean_text(text)
        if len(text) <= self.max_text_length:
            return [text]
        parts: list[str] = []
        current = ""
        for sentence in _SENTENCE_BREAK.split(text):
            if current and len(current) + len(sentence) + 1 > self.max_text_length:
                parts.append(current)
                current = sentence
            else:
                current = f"{current} {sentence}".strip()
        if current:
            parts.append(current)
        return parts

    @staticmethod
    def _record_text(record: dict[str, Any]) -> str:
        content = record.get("content", "")
        if not isinstance(content, str):
            raise ValueError("structured block content must be text")
        # Preserve newlines in tables until the table parser consumes them.
        return content.strip()

    @staticmethod
    def _element_type(raw_type: str, text: str) -> ElementType:
        if raw_type in {"list", "list_item"} or text.startswith(("-", "*", "•")):
            return ElementType.LIST
        if raw_type in {"figure", "image"}:
            return ElementType.FIGURE
        if raw_type in {"caption", "table_caption"}:
            return ElementType.CAPTION
        if raw_type in {"page_footnote", "footnote", "table_footnote"}:
            return ElementType.FOOTNOTE
        return ElementType.PARAGRAPH

    @staticmethod
    def _parse_table(html: str) -> list[list[str]]:
        return expand_html_table(html)

    @staticmethod
    def _parse_native_table(content: str) -> list[list[str]]:
        if "<table" in content.lower():
            html_rows = expand_html_table(content)
            if not html_rows:
                raise ValueError("structured table has no readable rows")
            return html_rows
        rows: list[list[str]] = []
        for line in content.splitlines():
            line = line.strip()
            if not line or "|" not in line:
                continue
            cells = [
                cell.replace(r"\|", "|").strip() for cell in re.split(r"(?<!\\)\|", line.strip("|"))
            ]
            if cells and all(re.fullmatch(r":?-{3,}:?", cell) for cell in cells):
                continue
            rows.append(cells)
        if not rows:
            raise ValueError("structured table has no readable rows")
        width = max(map(len, rows))
        return [row + [""] * (width - len(row)) for row in rows]

    @staticmethod
    def _table_header_and_rows(
        rows: list[list[str]],
    ) -> tuple[list[str], list[list[str]], list[str]]:
        if len(rows) == 1:
            return [], rows, []
        # 仅在连续全宽文字说明后找到明确的数值列和数据行时，才按整表条件处理。
        # 单列清单和重复的数值行沿用原先的表头判断，防止将第一行数据传播给整张表。
        banners: list[str] = []
        numeric_headers = {"min", "typ", "max", "minimum", "typical", "maximum"}
        for index, row in enumerate(rows[: min(4, len(rows) - 1)]):
            if index + 2 < len(rows) and _has_values_subheaders(row, rows[index + 1]):
                return rows[index + 1], rows[index + 2 :], banners
            if banners:
                labels = {cell.strip().casefold().rstrip(".") for cell in row}
                if len(labels & numeric_headers) >= 2:
                    return row, rows[index + 1 :], banners
            if len(row) < 2 or len(set(row)) != 1 or not _is_label_cell(row[0]):
                break
            banners.append(row[0])
        # MinerU often serializes every cell as <td>.  Treat the first row as a
        # header only when its labels look structural; otherwise retain it as data.
        if _looks_like_header_row(rows):
            headers = [value or f"column_{index + 1}" for index, value in enumerate(rows[0])]
            return headers, rows[1:], []
        return [f"column_{index + 1}" for index in range(len(rows[0]))], rows, []

    @staticmethod
    def _as_text_list(value: Any) -> list[str]:
        if isinstance(value, str):
            return [_clean_text(value)] if _clean_text(value) else []
        if not isinstance(value, list):
            return []
        result: list[str] = []
        for item in value:
            if isinstance(item, str):
                text = _clean_text(item)
            elif isinstance(item, dict):
                text = _clean_text(str(item.get("text") or item.get("content") or ""))
            else:
                text = ""
            if text:
                result.append(text)
        return result

    def _joined(self, value: Any) -> str | None:
        values = self._as_text_list(value)
        return " ".join(values) if values else None

    @staticmethod
    def _bbox(
        raw_bbox: Any, page_idx: Any, page_sizes: dict[int, tuple[float, float]]
    ) -> BoundingBox | None:
        if raw_bbox is None:
            return None
        if not _valid_bbox(raw_bbox) or page_idx not in page_sizes:
            raise ValueError("structured block has invalid bbox or missing page geometry")
        page_width, page_height = page_sizes[page_idx]
        # DocVortex 2.0 bbox coordinates are normalized to 0..1.
        x0, y0, x1, y1 = (float(value) for value in raw_bbox)
        if not all(math.isfinite(v) and 0 <= v <= 1 for v in (x0, y0, x1, y1)):
            raise ValueError("structured block bbox must be normalized to 0..1")
        return BoundingBox(
            x0=x0 * page_width,
            y0=y0 * page_height,
            x1=x1 * page_width,
            y1=y1 * page_height,
            page_width=page_width,
            page_height=page_height,
        )

    @staticmethod
    def _heading_path(headings: list[tuple[int, str]]) -> list[str]:
        return [text for _, text in headings]

    @staticmethod
    def _section_id(document_id: str, headings: list[tuple[int, str]], page: int | None) -> str:
        seed = "\x1f".join(
            [document_id, "section", str(page or 0), *DatasheetNormalizer._heading_path(headings)]
        )
        return "section-" + hashlib.sha256(seed.encode()).hexdigest()[:20]

    @staticmethod
    def _chunk_id(
        document_id: str,
        element_type: str,
        page: int | None,
        headings: list[tuple[int, str]],
        text: str,
        ordinal: int,
        part_index: int,
    ) -> str:
        seed = "\x1f".join(
            [
                document_id,
                element_type,
                str(page or 0),
                *DatasheetNormalizer._heading_path(headings),
                _clean_text(text),
                str(ordinal),
                str(part_index),
            ]
        )
        return "chunk-" + hashlib.sha256(seed.encode()).hexdigest()[:24]

    @staticmethod
    def _with_neighbors(chunks: list[Chunk]) -> list[Chunk]:
        result: list[Chunk] = []
        for index, chunk in enumerate(chunks):
            neighbors = [
                candidate.chunk_id
                for candidate in chunks[max(0, index - 1) : index + 2]
                if candidate.chunk_id != chunk.chunk_id
            ]
            result.append(chunk.model_copy(update={"neighbor_ids": neighbors}))
        return result

    @staticmethod
    def _to_node(chunk: Chunk) -> TextNode:
        metadata = {
            "chunk_id": chunk.chunk_id,
            "document_id": chunk.document_id,
            "parent_id": chunk.parent_id,
            "neighbor_ids": chunk.neighbor_ids,
            "element_type": chunk.element_type.value,
            "heading_path": chunk.heading_path,
            "page": chunk.page,
            "bbox": chunk.bbox.model_dump(mode="json") if chunk.bbox else None,
            "table_title": chunk.table_title,
            "column_headers": chunk.column_headers,
            "footnotes": chunk.footnotes,
            "mpn": chunk.mpn,
            "retrieval_text": chunk.retrieval_text,
        }
        return TextNode(id_=chunk.chunk_id, text=chunk.retrieval_text, metadata=metadata)


def _clean_text(text: str) -> str:
    return _WHITESPACE.sub(" ", _HTML_TAG.sub("", text)).strip()


def _valid_bbox(value: Any) -> bool:
    return (
        isinstance(value, list)
        and len(value) == 4
        and all(isinstance(item, (int, float)) for item in value)
        and value[2] > value[0]
        and value[3] > value[1]
    )


_NUMBER = r"\d+(?:[.,]\d+)?"
_NUMBER_RANGE = rf"{_NUMBER}\s*(?:to|~|～|–|—|-)\s*{_NUMBER}"
_SI_PREFIX = r"(?:p|n|µ|μ|u|m|c|k|M|G|T)"
_BASE_UNIT = r"(?:V|A|Ω|Ohm|W|Hz|F|H|s|S|°C|°F|%|dB|bit|bits|Byte|bytes|B)"
_UNIT = rf"(?:{_SI_PREFIX})?{_BASE_UNIT}"
_VALUE_ATOM = rf"(?:{_NUMBER}(?:\s*(?:to|~|～|–|—|-)\s*{_NUMBER})?)"
_VALUE_RE = re.compile(
    rf"^(?:\(?{_VALUE_ATOM}\s*{_UNIT}?\)?|\(?{_UNIT}\)?)$",
    re.IGNORECASE,
)
_PLACEHOLDER_CELLS = frozenset({"-", "–", "—", "n/a", "na", "nc", "n.c."})
_LABEL_LATEX = re.compile(r"[A-Za-z\u4e00-\u9fff\\${}]")


def _strip_math(value: str) -> str:
    """Strip LaTeX markers so "$3.3\\text{ V}$" reads as the plain cell "3.3 V"."""
    value = re.sub(r"\\[a-zA-Z]+\*?", "", value)
    value = value.replace("{", "").replace("}", "").replace("$", "")
    return _WHITESPACE.sub(" ", value).strip()


def _is_value_cell(cell: str) -> bool:
    """True when the whole cell is a number, range, placeholder, unit or value+unit."""
    value = _strip_math(cell)
    if not value:
        return False
    if value.casefold() in _PLACEHOLDER_CELLS:
        return True
    return bool(_VALUE_RE.match(value))


def _is_label_cell(cell: str) -> bool:
    """A cell is a label when it is not a whole-cell value and carries letter/CJK/LaTeX."""
    value = _strip_math(cell)
    if not value or _is_value_cell(value):
        return False
    return bool(_LABEL_LATEX.search(value))


def _has_values_subheaders(parent: list[str], child: list[str]) -> bool:
    """识别展开后的两层规格表头，保留数值以外的列及其位置。"""
    if len(parent) != len(child) or len(parent) <= 3:
        return False
    upper = [cell.strip().casefold() for cell in parent]
    if upper.count("values") != 3:
        return False
    start = upper.index("values")
    if upper[start : start + 3] != ["values"] * 3:
        return False
    lower = [cell.strip().casefold() for cell in child]
    # 只消耗明示 min / typ / max 的子表头；其余跨行单元格必须与父表头一致。
    return (
        lower[:start] == upper[:start]
        and [cell.rstrip(".") for cell in lower[start : start + 3]] == ["min", "typ", "max"]
        and lower[start + 3 :] == upper[start + 3 :]
    )


def _looks_like_header_row(rows: list[list[str]]) -> bool:
    first = [value.strip() for value in rows[0] if value.strip()]
    if len(first) < 2:
        return False
    # A leading value cell marks the row as data, e.g. pin numbers in [1, A1, input].
    if not _is_label_cell(first[0]):
        return False
    label_count = sum(1 for cell in first if _is_label_cell(cell))
    # A header's labels must strictly outnumber its value cells (which rejects the
    # timing symbol row [tPLH, 5, ns], where only one of three cells is a label).
    if label_count <= len(first) / 2:
        return False
    # An all-label row is a header even when the following row holds abbreviations
    # instead of numbers; otherwise a value-bearing data row must follow below.
    if label_count == len(first):
        return True
    return any(_is_value_cell(cell) for row in rows[1:] for cell in row if cell.strip())


class Normalizer:
    """Compatibility facade for direct legacy Markdown normalization.

    New pipeline code should call :class:`DatasheetNormalizer` with a Document.
    Keeping this small facade makes legacy corpus migration independently usable.
    """

    def __init__(self, document_id: str, sha256: str) -> None:
        self.document_id = document_id
        self.sha256 = sha256

    def normalize_legacy_markdown(self, markdown: str) -> list[TextNode]:
        document = Document(
            document_id=self.document_id,
            sha256=self.sha256,
            source_name="legacy.md",
            source_path=Path("legacy.md"),
            source_type="markdown",
            status=DocumentStatus.LEGACY,
            is_legacy=True,
            created_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
        )
        headings: list[tuple[int, str]] = []
        chunks: list[Chunk] = []
        paragraphs: list[str] = []
        ordinal = 0
        normalizer = DatasheetNormalizer()

        def flush() -> None:
            nonlocal ordinal
            text = _clean_text(" ".join(paragraphs))
            if text:
                chunks.extend(
                    normalizer._text_chunks(
                        document, text, ElementType.PARAGRAPH, headings, None, None, ordinal
                    )
                )
                ordinal += 1
            paragraphs.clear()

        for line in markdown.splitlines():
            heading = _MARKDOWN_HEADING.match(line)
            if heading:
                flush()
                normalizer._append_heading(
                    headings, len(heading.group(1)), _clean_text(heading.group(2))
                )
            elif not line.strip():
                flush()
            else:
                paragraphs.append(line)
        flush()
        return [normalizer._to_node(chunk) for chunk in normalizer._with_neighbors(chunks)]
