"""把 dataset/datasheets 下的外部 PDF 通过 MinerU v4 批量解析为 parse/<PART>.md。

非主线数据处理脚本：复用项目 MinerUClient，顺序/并发提交，支持中断续跑。
用法: uv run python dataset/external/datasheet-rag/parse_external_pdfs.py [--concurrency N]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
import zipfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parent
DATASHEETS = ROOT.parent.parent / "datasheets"
STATE_PATH = ROOT / "parse_state.json"


def load_state() -> dict:
    if STATE_PATH.exists():
        return json.loads(STATE_PATH.read_text(encoding="utf-8"))
    return {"tasks": {}, "done": {}}


def save_state(state: dict) -> None:
    STATE_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")


def extract_zip(body: bytes, part: str, out_parse: Path) -> int:
    out_parse.mkdir(parents=True, exist_ok=True)
    images_dir = out_parse / "images"
    images_dir.mkdir(parents=True, exist_ok=True)
    images = 0
    with zipfile.ZipFile(__import__("io").BytesIO(body)) as archive:
        files = [i for i in archive.infolist() if not i.is_dir()]
        markdown = max(
            (i for i in files if PurePosixPath(i.filename).name == "markdown.md"),
            key=lambda i: i.file_size,
            default=None,
        )
        if markdown is None:
            raise RuntimeError("archive has no markdown.md")
        for info in files:
            path = PurePosixPath(info.filename)
            if path.is_absolute() or ".." in path.parts:
                raise RuntimeError(f"unsafe path in archive: {info.filename}")
            lowered = [p.lower() for p in path.parts]
            if "images" in lowered:
                idx = lowered.index("images")
                rel = Path(*path.parts[idx + 1 :])
                if rel.parts:
                    target = images_dir / rel
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(archive.read(info))
                    images += 1
        (out_parse / f"{part}.md").write_bytes(archive.read(markdown))
    return images


async def process_one(client, part: str, pdf: Path, state: dict, poll: float) -> str:
    if part in state["done"]:
        return "skip-done"
    out_parse = pdf.parent / "parse"
    if (out_parse / f"{part}.md").exists():
        state["done"][part] = "existing"
        return "skip-existing"
    task = await client.submit(pdf)
    state["tasks"][part] = task.task_id
    save_state(state)
    deadline = time.monotonic() + 3600
    while True:
        await asyncio.sleep(poll)
        current = await client.get_task(task.task_id)
        if current.status in {"completed", "partial", "failed", "canceled"}:
            break
        if time.monotonic() > deadline:
            return f"timeout:{task.task_id}"
    if current.status != "completed":
        state["tasks"][f"{part}:error"] = current.error
        save_state(state)
        return f"failed:{current.status}:{current.error}"
    result = await client.download_result(task.task_id)
    images = extract_zip(result.body, part, out_parse)
    state["done"][part] = {"task_id": task.task_id, "images": images}
    save_state(state)
    return f"ok images={images}"


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--concurrency", type=int, default=3)
    parser.add_argument("--poll", type=float, default=5.0)
    parser.add_argument("--only", nargs="*", help="limit to these parts")
    args = parser.parse_args()

    pdfs = sorted(p for p in DATASHEETS.glob("*/*.pdf"))
    jobs = [(p.parent.name, p) for p in pdfs if not args.only or p.parent.name in args.only]
    print(f"plans: {len(jobs)} pdfs", flush=True)

    from datasheet_agent.adapters.mineru import MinerUClient
    from datasheet_agent.config import get_settings

    settings = get_settings()
    state = load_state()
    queue = list(jobs)
    failures: list[str] = []

    client = MinerUClient(
        base_url=settings.mineru_url,
        api_key=settings.mineru_api_key,
        tier=settings.mineru_tier,
        ocr_mode=settings.mineru_ocr_mode,
        timeout_seconds=settings.mineru_request_timeout_seconds,
    )
    try:

        async def worker() -> None:
            while queue:
                part, pdf = queue.pop(0)
                started = time.monotonic()
                try:
                    outcome = await process_one(client, part, pdf, state, args.poll)
                except Exception as exc:  # noqa: BLE001
                    outcome = f"error:{type(exc).__name__}:{exc}"
                    state["tasks"][f"{part}:error"] = outcome
                    save_state(state)
                if outcome.startswith(("failed", "error", "timeout")):
                    failures.append(f"{part}: {outcome}")
                print(
                    json.dumps(
                        {
                            "part": part,
                            "result": outcome,
                            "seconds": round(time.monotonic() - started, 1),
                        },
                        ensure_ascii=False,
                    ),
                    flush=True,
                )

        await asyncio.gather(*(worker() for _ in range(max(1, args.concurrency))))
    finally:
        await client.close()

    print(f"summary: done={len(state['done'])} failures={len(failures)}", flush=True)
    for line in failures:
        print("FAILURE", line, flush=True)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
