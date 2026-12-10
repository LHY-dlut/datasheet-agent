#!/usr/bin/env python3
"""表格列位审计（只读，不改解析结果）。

用 MinerU 的表格 bbox + poppler(pdftohtml) 的词坐标，检查四类异常：
1. header_merge：表头单元格里同时出现 MIN/TYP/MAX 两个以上标签；
2. same_column：同一行两个数值落在同一个 x 列；
3. order_inversion：按 HTML 判定的 MIN 值 x 坐标大于 TYP（或 TYP 大于 MAX）。
4. single_value_role_mismatch：单值行经原PDF的唯一行锚与表头定位后，列属性不符。
   仅报告可定位的疑点；定位不唯一时跳过，不代表该表已通过逐值核验，也不自动修复。

用法：
  python dataset/external/datasheet-rag/column_audit.py --datasheets dataset/datasheets \
      --out reports/agent/table-column-audit.jsonl
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from datasheet_agent.normalization.tables import expand_html_table  # noqa: E402

NUM = re.compile(r"^[±+\-]?\d+(?:\.\d+)?$|^[±+\-]?\d+(?:\.\d+)?[a-zA-Zμµ%/]+$")
LABELS = ("MIN", "TYP", "MAX")


def decrypted_copy(pdf: Path) -> Path | None:
    """部分厂商 PDF 禁止复制文本，poppler 会拒绝；用 pypdf 去掉限制后再读。"""
    try:
        from pypdf import PdfReader, PdfWriter

        reader = PdfReader(str(pdf))
        if not reader.is_encrypted:
            return None
        target = Path("runtime/audit-pdf") / pdf.name
        target.parent.mkdir(parents=True, exist_ok=True)
        writer = PdfWriter()
        for page in reader.pages:
            writer.add_page(page)
        with target.open("wb") as stream:
            writer.write(stream)
        return target
    except Exception:  # noqa: BLE001
        return None


def _run_pdftohtml(pdf: Path, page_no: int) -> tuple[str, str]:
    result = subprocess.run(
        ["pdftohtml", "-xml", "-f", str(page_no), "-l", str(page_no), "-stdout", str(pdf)],
        capture_output=True,
        text=False,
        check=False,
        timeout=180,
    )
    return (
        result.stdout.decode("utf-8", errors="replace"),
        result.stderr.decode("utf-8", errors="replace"),
    )


def page_words(pdf: Path, page_no: int) -> tuple[list[tuple[int, int, str, int]], int, int] | None:
    try:
        out, err = _run_pdftohtml(pdf, page_no)
        if "Permission Error" in err or "<pdf2xml" not in out:
            unlocked = decrypted_copy(pdf)
            if unlocked is None:
                return None
            out, err = _run_pdftohtml(unlocked, page_no)
        if "<pdf2xml" not in out:
            return None
        root = ET.fromstring(out[out.index("<pdf2xml") :])
        node = root.find("page")
        if node is None:
            return None
        width, height = int(node.get("width")), int(node.get("height"))
        words = [
            (
                int(item.get("left")),
                int(item.get("top")),
                "".join(item.itertext()),
                int(item.get("width") or 0),
            )
            for item in node.findall("text")
        ]
        return words, width, height
    except (OSError, subprocess.SubprocessError, ValueError, ET.ParseError):
        return None


def cluster(values: list[float], gap: float = 18.0) -> list[float]:
    values = sorted(values)
    groups: list[list[float]] = []
    for value in values:
        if groups and value - groups[-1][-1] <= gap:
            groups[-1].append(value)
        else:
            groups.append([value])
    return [sum(group) / len(group) for group in groups]


def column_of(x: float, centers: list[float]) -> int:
    return min(range(len(centers)), key=lambda i: abs(centers[i] - x))


def single_value_role_mismatches(rows, col_index, inside, height) -> list[dict]:
    """复用原PDF文字坐标，只查单值错列；不拿其他数值的聚类顺序猜MIN/TYP/MAX。"""
    tolerance = max(3.0, height * 0.003)
    headers = {
        label: [(x + w / 2, y) for x, y, text, w in inside if text.strip().upper() == label]
        for label in LABELS
    }
    if any(len(headers[label]) != 1 for label in LABELS):
        return []
    centers = [headers[label][0][0] for label in LABELS]
    if centers != sorted(centers) or min(
        b - a for a, b in zip(centers, centers[1:], strict=False)
    ) <= 0:
        return []
    if (
        max(headers[label][0][1] for label in LABELS)
        - min(headers[label][0][1] for label in LABELS)
        > tolerance
    ):
        return []

    def normalized(text):
        return " ".join(re.sub(r"\(\d+\)", "", text).split()).casefold()

    out = []
    for row in rows[1:]:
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
                    "html_role": assigned,
                    "pdf_role": actual,
                }
            )
    return out


def audit_table(
    doc_id: str, page_no: int, table_no: int, html: str, bbox: list[float], words, width, height
) -> list[dict]:
    rows = expand_html_table(html)
    if len(rows) < 2:
        return []
    header = [(cell or "").strip().upper() for cell in rows[0]]
    out: list[dict] = []

    merged = [
        cell
        for cell in header
        if sum(1 for label in LABELS if re.search(rf"\b{label}\b", cell)) >= 2
    ]
    if merged:
        out.append(
            {
                "doc": doc_id,
                "page": page_no,
                "table": table_no,
                "type": "header_merge",
                "detail": merged,
            }
        )

    col_index = {label: header.index(label) for label in LABELS if label in header}
    if not col_index:
        return out

    left, top, right, bottom = bbox
    inside = [
        (x, y, text, w)
        for x, y, text, w in words
        if left * width <= x <= right * width and top * height <= y <= bottom * height
    ]
    # 数值列按右边缘对齐（右对齐数字更稳定），用 right=x+width 聚类
    numbers = [(x + w, y, text.strip()) for x, y, text, w in inside if NUM.match(text.strip())]
    if not numbers:
        return out
    for detail in single_value_role_mismatches(rows, col_index, inside, height):
        out.append(
            {
                "doc": doc_id,
                "page": page_no,
                "table": table_no,
                "type": "single_value_role_mismatch",
                "detail": detail,
            }
        )
    centers = cluster([x for x, _, _ in numbers], gap=5.0)

    # same_column：同一 y 行内两个不同数值落在同一个列中心
    by_row: dict[int, list[tuple[float, str]]] = defaultdict(list)
    for x, y, text in numbers:
        by_row[round(y / 6)].append((x, text))
    for cells in by_row.values():
        cols = Counter(column_of(x, centers) for x, _ in cells)
        repeated = [col for col, count in cols.items() if count > 1]
        if repeated:
            out.append(
                {
                    "doc": doc_id,
                    "page": page_no,
                    "table": table_no,
                    "type": "same_column",
                    "detail": cells,
                }
            )
            break

    # order_inversion：MIN x 应 < TYP x < MAX x
    # 只在"同一 y 行且数值集合完全一致"时比较，避免同一数值在表内多次出现导致错配
    bands: dict[int, list[tuple[float, str]]] = defaultdict(list)
    for x, y, text in numbers:
        bands[round(y / 8)].append((x, text))
    # 同一组数值可能在多行重复出现（如两行条件不同的 0.2/0.4），
    # 按 y 顺序与 HTML 行的出现顺序一一对应，避免错配到别的行。
    bands_by_values: dict[tuple[str, ...], list[int]] = defaultdict(list)
    for key, cells in bands.items():
        bands_by_values[tuple(sorted(text for _, text in cells))].append(key)
    for keys in bands_by_values.values():
        keys.sort()
    cursor: dict[tuple[str, ...], int] = defaultdict(int)

    for row in rows[1:]:
        values = {
            label: row[index].strip()
            for label, index in col_index.items()
            if index < len(row) and row[index].strip()
        }
        if len(values) < 2:
            continue
        target = tuple(sorted(values.values()))
        keys = bands_by_values.get(target, [])
        if not keys:
            continue
        # 优先用条件文本的 y 定位到具体那一行（同一组数值可能在多行重复）
        row_texts = [
            cell.strip()
            for cell in row
            if cell.strip() and not NUM.match(cell.strip()) and len(cell.strip()) >= 4
        ]
        # 只用一个"最长、最具体"的单元格做锚（通常是条件），避免同名列文本重复导致取平均
        anchor_text = max(row_texts, key=len) if row_texts else ""
        row_ys = [
            y
            for x, y, text, w in inside
            if text.strip()
            and len(text.strip()) >= 3
            and (text.strip() in anchor_text or anchor_text in text.strip())
        ]
        if row_ys:
            row_ys.sort()
            anchor = row_ys[len(row_ys) // 2]
            band_key = min(keys, key=lambda key: abs(key * 8 - anchor))
        else:
            index = cursor[target]
            if index >= len(keys):
                continue
            band_key = keys[index]
            cursor[target] += 1
        positions = {}
        used: set[int] = set()
        for label in LABELS:
            if label not in values:
                continue
            for index, (x, text) in enumerate(bands[band_key]):
                if index not in used and text == values[label]:
                    positions[label] = x
                    used.add(index)
                    break
        order = [label for label in LABELS if label in positions]
        for first, second in zip(order, order[1:], strict=False):
            if positions[first] - positions[second] > 5:
                out.append(
                    {
                        "doc": doc_id,
                        "page": page_no,
                        "table": table_no,
                        "type": "order_inversion",
                        "detail": {
                            "row": [cell for cell in row if cell][:6],
                            "positions": positions,
                        },
                    }
                )
                return out
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--datasheets", type=Path, default=Path("dataset/datasheets"))
    parser.add_argument("--out", type=Path, default=Path("reports/agent/table-column-audit.jsonl"))
    parser.add_argument("--only", nargs="*")
    args = parser.parse_args()

    docs = sorted(
        p for p in args.datasheets.iterdir() if (p / "parse/structured_content.json").is_file()
    )
    if args.only:
        docs = [p for p in docs if p.name in args.only]

    stats = Counter()
    unreadable: list[str] = []
    tables_total = 0
    anomalies: list[dict] = []
    per_doc: dict[str, Counter] = defaultdict(Counter)

    for index, doc_dir in enumerate(docs, start=1):
        part = doc_dir.name
        content = json.loads(
            (doc_dir / "parse/structured_content.json").read_text(encoding="utf-8")
        )
        pdf = doc_dir / f"{part}.pdf"
        print(f"[{index}/{len(docs)}] {part}", flush=True)
        for page in content["pages"]:
            page_no = int(page.get("page_idx", 0)) + 1
            tables = [b for b in page.get("blocks", []) if b.get("type") == "table"]
            if not tables:
                continue
            loaded = page_words(pdf, page_no)
            if loaded is None:
                stats["page_unreadable"] += 1
                unreadable.append(f"{part}:p{page_no}")
                continue
            words, width, height = loaded
            for table_no, block in enumerate(tables):
                html = block.get("content")
                bbox = block.get("bbox")
                if not isinstance(html, str) or not bbox:
                    continue
                tables_total += 1
                found = audit_table(part, page_no, table_no, html, bbox, words, width, height)
                for item in found:
                    stats[item["type"]] += 1
                    per_doc[part][item["type"]] += 1
                    anomalies.append(item)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        "\n".join(json.dumps(item, ensure_ascii=False) for item in anomalies) + "\n",
        encoding="utf-8",
    )
    summary = {
        "documents": len(docs),
        "tables": tables_total,
        "anomalies": dict(stats),
        "per_doc": {doc: dict(counter) for doc, counter in per_doc.items() if counter},
        "unreadable_pages": unreadable,
    }
    (args.out.parent / "table-column-audit-summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(summary["anomalies"], ensure_ascii=False))
    print(f"tables={tables_total} docs={len(docs)} -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
