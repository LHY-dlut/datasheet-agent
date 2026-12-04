"""把 dataset/datasheets 下的手册导入 PostgreSQL 并通过 /v1 reindex 建立检索索引。

前置：parse_external_pdfs.py 已完成、FastAPI 服务已在 8001 运行。
用法: uv run python dataset/external/datasheet-rag/import_and_index.py
"""
from __future__ import annotations

import argparse
import asyncio
import subprocess
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent
DATASHEETS = ROOT.parent.parent / "datasheets"
BASE = "http://127.0.0.1:8001"


def import_legacy() -> None:
    # 优先用当前解释器同目录的 console script：无 uv 或 uv 缓存不可写时也能跑
    script = Path(sys.executable).with_name("datasheet-agent-import-legacy")
    command = (
        [str(script), "--dataset-root", "dataset/datasheets"]
        if script.exists()
        else ["uv", "run", "datasheet-agent-import-legacy", "--dataset-root", "dataset/datasheets"]
    )
    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        cwd=ROOT.parent.parent.parent,
    )
    print(result.stdout.strip() or result.stderr.strip(), flush=True)
    if result.returncode != 0:
        raise SystemExit(result.returncode)


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-import", action="store_true")
    parser.add_argument("--timeout", type=float, default=3600)
    args = parser.parse_args()

    parts = sorted(p.name for p in DATASHEETS.iterdir() if (p / "parse").is_dir())
    print(f"documents: {len(parts)}", flush=True)
    async with httpx.AsyncClient(base_url=BASE, timeout=30) as client:
        # 先探测：全部 ready 则不做导入（import 会把已有文档状态重置为 legacy）
        stale: list[str] = []
        for part in parts:
            probe = await client.get(f"/v1/documents/legacy:{part}")
            if probe.status_code == 200 and probe.json().get("status") == "ready":
                print(f"SKIP {part} (already ready)", flush=True)
            else:
                stale.append(part)
        if not stale:
            print("all documents ready; nothing to do", flush=True)
            return 0
        if not args.skip_import:
            import_legacy()

        to_index: list[str] = []
        for part in stale:
            response = await client.post(f"/v1/documents/legacy:{part}/reindex")
            if response.status_code != 202:
                print(
                    f"REINDEX-REJECT {part}: {response.status_code} {response.text[:200]}",
                    flush=True,
                )
                continue
            to_index.append(part)
            print(f"REINDEX-ACCEPT {part}", flush=True)

        deadline = time.monotonic() + args.timeout
        pending = set(to_index)
        while pending and time.monotonic() < deadline:
            await asyncio.sleep(5)
            for part in sorted(pending):
                response = await client.get(f"/v1/documents/legacy:{part}")
                if response.status_code != 200:
                    continue
                status = response.json()["status"]
                if status == "ready":
                    pending.discard(part)
                    print(f"READY {part} chunks={response.json().get('chunk_count')}", flush=True)
                elif status == "failed":
                    pending.discard(part)
                    print(f"FAILED {part} error={response.json().get('error')}", flush=True)
        if pending:
            for part in sorted(pending):
                print(f"TIMEOUT {part}", flush=True)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
