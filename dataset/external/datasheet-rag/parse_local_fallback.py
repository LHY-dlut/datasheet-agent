"""MinerU 服务不可用时的本地解析兜底：pymupdf4llm 生成 parse/<PART>.md。

仅处理尚无 parse/<PART>.md 的手册；图片写入 parse/images/ 并使用相对链接。
用法: uv run python dataset/external/datasheet-rag/parse_local_fallback.py [--only PART ...]
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATASHEETS = ROOT.parent.parent / "datasheets"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", nargs="*")
    args = parser.parse_args()
    import pymupdf4llm

    dirs = sorted(p for p in DATASHEETS.iterdir() if p.is_dir())
    if args.only:
        dirs = [d for d in dirs if d.name in args.only]
    failures = []
    for directory in dirs:
        part = directory.name
        out_parse = directory / "parse"
        target = out_parse / f"{part}.md"
        if target.exists():
            continue
        pdf = directory / f"{part}.pdf"
        if not pdf.exists():
            print(f"NO-PDF {part}", flush=True)
            failures.append(part)
            continue
        out_parse.mkdir(parents=True, exist_ok=True)
        (out_parse / "images").mkdir(parents=True, exist_ok=True)
        started = time.monotonic()
        try:
            cwd = os.getcwd()
            os.chdir(out_parse)  # 让 markdown 内图片链接保持相对路径 images/
            md = pymupdf4llm.to_markdown(str(pdf), write_images=True, image_path="images")
            os.chdir(cwd)
            target.write_text(md, encoding="utf-8")
            images = len(list((out_parse / "images").iterdir()))
            print(
                f"OK {part} seconds={round(time.monotonic() - started, 1)} "
                f"chars={len(md)} images={images}",
                flush=True,
            )
        except Exception as exc:  # noqa: BLE001
            if "cwd" in dir():
                os.chdir(cwd)
            failures.append(part)
            print(f"FAIL {part}: {type(exc).__name__}: {exc}", flush=True)
    print(f"summary: failures={len(failures)} {failures}", flush=True)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
