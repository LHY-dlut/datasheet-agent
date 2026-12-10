"""复用只读表格审计的原PDF列定位；仅唯一行锚/表头匹配时恢复合并数值列。"""

import re
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from datasheet_agent.normalization.tables import expand_html_table

NUM = re.compile(r"^[±+\-]?\d+(?:\.\d+)?$|^[±+\-]?\d+(?:\.\d+)?[a-zA-Zμµ%/]+$")
LABELS = ("MIN", "TYP", "MAX")

PageWords = tuple[list[tuple[int, int, str, int]], int, int]


def pdf_page_words(pdf: Path, page: int) -> PageWords | None:
    """使用既有审计所用Poppler，按物理页读取；不可读/缺工具时不猜列。"""
    try:
        result = subprocess.run(
            ["pdftohtml", "-xml", "-i", "-f", str(page), "-l", str(page), "-stdout", str(pdf)],
            capture_output=True,
            check=False,
            timeout=15,
        )
        output = result.stdout.decode("utf-8", errors="replace")
        if result.returncode or "Permission Error" in result.stderr.decode(errors="replace"):
            return None
        node = ET.fromstring(output[output.index("<pdf2xml") :]).find("page")
        if node is None:
            return None
        width, height = int(node.get("width") or 0), int(node.get("height") or 0)
        if min(width, height) <= 0:
            return None
        words = [
            (
                int(x.get("left") or 0),
                int(x.get("top") or 0),
                "".join(x.itertext()),
                int(x.get("width") or 0),
            )
            for x in node.findall("text")
        ]
        return words, width, height
    except (OSError, subprocess.SubprocessError, ValueError, ET.ParseError):
        return None


def recover_table_columns(
    html: str, rows: list[list[str]], bbox: list[float], page: PageWords
) -> list[list[str]]:
    """保留原HTML，仅对可定位的单值跨列做二次展开；表头、真Min=Typ和条件不改。"""
    if not rows:
        return rows
    header = [value.strip().upper() for value in rows[0]]
    columns = {label: header.index(label) for label in LABELS if label in header}
    words, width, height = page
    left, top, right, bottom = bbox
    inside = [
        (x, y, text, w)
        for x, y, text, w in words
        if left * width <= x <= right * width and top * height <= y <= bottom * height
    ]
    mismatches = single_value_role_mismatches(rows, columns, inside, height)
    if not mismatches:
        return rows
    targets = {(item["row_index"], item["value"]): columns[item["pdf_role"]] for item in mismatches}
    return expand_html_table(html, column_targets=targets)


def column_of(x: float, centers: list[float]) -> int:
    return min(range(len(centers)), key=lambda i: abs(centers[i] - x))


def single_value_role_mismatches(
    rows: list[list[str]],
    col_index: dict[str, int],
    inside: list[tuple[int, int, str, int]],
    height: int,
) -> list[dict[str, Any]]:
    """复用原PDF文字坐标，只查单值错列；不拿其他数值的聚类顺序猜MIN/TYP/MAX。"""
    tolerance = max(3.0, height * 0.003)
    headers = {
        label: [(x + w / 2, y) for x, y, text, w in inside if text.strip().upper() == label]
        for label in LABELS
    }
    if any(len(headers[label]) != 1 for label in LABELS):
        return []
    centers = [headers[label][0][0] for label in LABELS]
    if (
        centers != sorted(centers)
        or min(b - a for a, b in zip(centers, centers[1:], strict=False)) <= 0
    ):
        return []
    if (
        max(headers[label][0][1] for label in LABELS)
        - min(headers[label][0][1] for label in LABELS)
        > tolerance
    ):
        return []

    def normalized(text: str) -> str:
        return " ".join(re.sub(r"\(\d+\)", "", text).split()).casefold()

    out = []
    for row_index, row in enumerate(rows[1:], 1):
        values = {
            label: row[index].strip()
            for label, index in col_index.items()
            if index < len(row) and row[index].strip()
        }
        if len(values) != 1:
            continue
        assigned, value = next(iter(values.items()))
        if not NUM.fullmatch(value):
            continue
        # 同值可能出现在条件列或其他行，必须先由本行的独特文本定位，不能全页搜数值。
        anchors = []
        for cell in row:
            anchor = normalized(cell)
            if len(anchor) < 6 or not re.search(r"[a-z]{3}", anchor):
                continue
            ys = {y for _, y, text, _ in inside if normalized(text) == anchor}
            if len(ys) == 1:
                anchors.append(next(iter(ys)))
        if not anchors or max(anchors) - min(anchors) > tolerance:
            continue
        anchor_y = sum(anchors) / len(anchors)
        candidates = []
        for x, y, text, w in inside:
            if text.strip() != value or abs(y - anchor_y) > tolerance:
                continue
            center = x + w / 2
            index = column_of(center, centers)
            gap = min(abs(centers[index] - other) for other in centers if other != centers[index])
            if abs(center - centers[index]) <= gap * 0.4:
                candidates.append((LABELS[index], x, y))
        if len(set(candidates)) != 1:
            continue
        actual = candidates[0][0]
        if actual != assigned:
            out.append(
                {
                    "row": [cell for cell in row if cell][:6],
                    "value": value,
                    "row_index": row_index,
                    "html_role": assigned,
                    "pdf_role": actual,
                }
            )
    return out
