#!/usr/bin/env python3
"""离线核对：把关键表格行在 markdown（归一化输入）与 PDF 原文里并排摘出来。

只做证据呈现，不做自动判定；用于人工确认 Min/Typ/Max 是否被写错列。
"""

from __future__ import annotations

import subprocess
from pathlib import Path

CASES = [
    (48, "OPA188", ["2 MHz"], "GBW"),
    (51, "OPA188", ["8.8"], "noise density"),
    (34, "OPA2591", ["450", "550"], "quiescent"),
    (57, "OPA620", ["2.5", "5.5"], "supply voltage"),
    (28, "STM32C5A3ZG", ["256"], "SRAM"),
    (32, "OPA620", ["190"], "slew"),
    (33, "OPA2591", ["100"], "slew"),
    (62, "THVD1450", ["1"], "disabled"),
    (46, "TPS63020", ["2 A", "4 A"], "output current"),
]

ROOT = Path("dataset/datasheets")


def md_lines(part: str, needles: list[str]) -> list[str]:
    md = ROOT / part / "parse" / f"{part}.md"
    hits = []
    for line in md.read_text(encoding="utf-8").splitlines():
        if "<tr>" in line and any(n in line for n in needles):
            hits.append(line[:600])
    return hits[:3]


def pdf_lines(part: str, needles: list[str]) -> list[str]:
    pdf = ROOT / part / f"{part}.pdf"
    text = subprocess.run(
        ["pdftotext", "-layout", str(pdf), "-"], capture_output=True, text=True
    ).stdout
    lines = text.splitlines()
    hits = []
    for index, line in enumerate(lines):
        if any(n in line for n in needles):
            window = lines[max(0, index - 1) : index + 2]
            hits.extend(part_line for part_line in window if part_line.strip())
    seen: set[str] = set()
    unique = []
    for line in hits:
        key = line.strip()
        if key and key not in seen:
            seen.add(key)
            unique.append(line[:300])
    return unique[:8]


def main() -> None:
    out = ["# 表格列属性抽样核对\n"]
    for case_id, part, needles, label in CASES:
        out.append(f"\n## case {case_id} · {part} · {label}\n")
        out.append("**Markdown（归一化输入）**\n")
        for line in md_lines(part, needles) or ["（未命中表格行）"]:
            out.append(f"- `{line}`")
        out.append("\n**PDF 原文（pdftotext -layout）**\n")
        for line in pdf_lines(part, needles) or ["（未命中）"]:
            out.append(f"- `{line}`")
    Path("runtime/table-check.md").write_text("\n".join(out), encoding="utf-8")
    print("written runtime/table-check.md")


if __name__ == "__main__":
    main()
