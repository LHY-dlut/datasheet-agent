#!/usr/bin/env python3
"""从 Langfuse 导出的 dataset items JSONL 中提取 material_codes / query / expectedOutput，写入 CSV。

用法:
    python extract_langfuse_dataset.py <input.jsonl> [output.csv]
"""

import csv
import json
import sys
from pathlib import Path

# CSV 中列表字段的多值分隔符
LIST_SEP = ";"


def extract_material_codes(item: dict) -> str:
    codes = (item.get("input") or {}).get("material_codes") or []
    return LIST_SEP.join(str(c) for c in codes)


def extract_query(item: dict) -> str:
    return str((item.get("input") or {}).get("query") or "")


def extract_expected_output(item: dict) -> str:
    content = (item.get("expectedOutput") or {}).get("content") or []
    parts = [blk.get("text", "") for blk in content if isinstance(blk, dict)]
    return "\n".join(p for p in parts if p)


def main() -> None:
    if len(sys.argv) < 2:
        sys.exit(f"用法: {sys.argv[0]} <input.jsonl> [output.csv]")

    src = Path(sys.argv[1])
    dst = Path(sys.argv[2]) if len(sys.argv) > 2 else src.with_suffix(".csv")

    rows = []
    with src.open(encoding="utf-8") as f:
        for lineno, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError as e:
                print(f"[警告] 第 {lineno} 行 JSON 解析失败，已跳过: {e}", file=sys.stderr)
                continue
            rows.append(
                {
                    "material_codes": extract_material_codes(item),
                    "query": extract_query(item),
                    "expectedOutput": extract_expected_output(item),
                }
            )

    with dst.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["material_codes", "query", "expectedOutput"])
        writer.writeheader()
        writer.writerows(rows)

    print(f"完成: 共 {len(rows)} 条 -> {dst}")


if __name__ == "__main__":
    main()
