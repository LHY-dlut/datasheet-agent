"""评测语料预检：运行前检测手册与解析产物，缺失时自动下载/解析。

数据源为 palginpav/datasheet-rag 的 manifest.json + golden.jsonl（单手册题所需的
37 份手册）。手册 PDF 与解析 Markdown 不入库，检出缺失即自动补齐：

1. PDF 缺失 -> 按 manifest 厂商 URL 下载（nxp.com 必须裸 curl；NXP 直链 404 时
   回退 archive.org），校验 sha256（与 pin 不一致记为漂移并保留文件）；
2. parse/<PART>.md 缺失 -> 先尝试 MinerU（健康时），失败/超时回退 pymupdf4llm。

用法:
  uv run python dataset/external/datasheet-rag/prepare_corpus.py [--only PART ...]
退出码 0 表示语料齐备，非 0 表示仍有缺失。
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import io
import json
import shutil
import sys
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path, PurePosixPath
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parent
DATASHEETS = ROOT.parent.parent / "datasheets"
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)
MINERU_DOC_DEADLINE_SECONDS = 1800


def load_expected() -> dict[str, dict]:
    """返回 golden 单手册题所需的 {part: manifest_entry}。"""
    entries = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))["entries"]
    by_sha: dict[str, dict] = {}
    for entry in entries:
        if entry["sha256"]:
            by_sha.setdefault(entry["sha256"][:12], entry)
    questions = [
        json.loads(line)
        for line in (ROOT / "golden.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("//")
    ]
    expected: dict[str, dict] = {}
    for question in questions:
        docs = {cid.split("-")[0] for cid in question.get("gold_chunk_ids", [])}
        if len(docs) > 1:
            continue
        prefixes = set(docs)
        if not prefixes and question.get("gold_parts"):
            part = question["gold_parts"][0]
            entry = next((e for e in entries if e["part"] == part), None)
            if entry and entry["sha256"]:
                prefixes.add(entry["sha256"][:12])
        for prefix in prefixes:
            expected[by_sha[prefix]["part"]] = by_sha[prefix]
    return expected


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def download_pdf(entry: dict, target: Path) -> str:
    """下载单份手册并校验；返回 ok|drift。"""
    target.parent.mkdir(parents=True, exist_ok=True)
    url = entry["url"]
    headers = {} if "nxp.com" in url else {"User-Agent": UA}
    candidates: list[tuple[dict, str]] = [(headers, url)]
    if "nxp.com" in url:
        candidates.append(({"User-Agent": UA}, f"https://web.archive.org/web/2024id_/{url}"))
    last_code: int | None = None
    for request_headers, candidate_url in candidates:
        try:
            response = httpx.get(
                candidate_url, headers=request_headers, follow_redirects=True, timeout=180
            )
        except httpx.HTTPError as exc:
            print(f"    download error {candidate_url}: {type(exc).__name__}", flush=True)
            continue
        last_code = response.status_code
        if response.status_code == 200 and response.content[:4] == b"%PDF":
            target.write_bytes(response.content)
            actual = sha256_of(target)
            if actual == entry["sha256"]:
                return "ok"
            print(
                f"    sha drift for {entry['part']}: pinned={entry['sha256'][:12]} "
                f"got={actual[:12]} (keep)",
                flush=True,
            )
            return "drift"
        print(f"    HTTP {response.status_code} for {candidate_url}", flush=True)
    raise RuntimeError(f"download failed for {entry['part']} (last HTTP {last_code})")


def extract_mineru_zip(body: bytes, part: str, out_parse: Path) -> int:
    out_parse.mkdir(parents=True, exist_ok=True)
    images_dir = out_parse / "images"
    images_dir.mkdir(parents=True, exist_ok=True)
    images = 0
    with zipfile.ZipFile(io.BytesIO(body)) as archive:
        files = [item for item in archive.infolist() if not item.is_dir()]
        markdown = max(
            (item for item in files if PurePosixPath(item.filename).name == "markdown.md"),
            key=lambda item: item.file_size,
            default=None,
        )
        if markdown is None:
            raise RuntimeError("archive has no markdown.md")
        for info in files:
            path = PurePosixPath(info.filename)
            if path.is_absolute() or ".." in path.parts:
                raise RuntimeError(f"unsafe path in archive: {info.filename}")
            lowered = [piece.lower() for piece in path.parts]
            if "images" in lowered:
                index = lowered.index("images")
                relative = Path(*path.parts[index + 1 :])
                if relative.parts:
                    target = images_dir / relative
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(archive.read(info))
                    images += 1
        (out_parse / f"{part}.md").write_bytes(archive.read(markdown))
        # 保留 MinerU 结构化产物：有了它们，入库可走 structured_content 分支（带页码/bbox），
        # 而不是 legacy markdown 分支（page=null）。
        for name in ("middle_json.json", "structured_content.json"):
            member = next(
                (item for item in files if PurePosixPath(item.filename).name == name), None
            )
            if member is not None:
                (out_parse / name).write_bytes(archive.read(member))
    return images


def parse_with_pymupdf(pdf: Path, out_parse: Path) -> None:
    """本地兜底解析（pymupdf4llm），图片写 images/ 并用相对链接。"""
    import os

    import pymupdf4llm

    out_parse.mkdir(parents=True, exist_ok=True)
    (out_parse / "images").mkdir(parents=True, exist_ok=True)
    cwd = os.getcwd()
    os.chdir(out_parse)
    try:
        markdown = pymupdf4llm.to_markdown(
            str(pdf), write_images=True, image_path="images"
        )
    finally:
        os.chdir(cwd)
    (out_parse / f"{part_name(out_parse)}.md").write_text(markdown, encoding="utf-8")


def part_name(out_parse: Path) -> str:
    return out_parse.parent.name


def pdf_page_count(pdf: Path) -> int:
    try:
        from pypdf import PdfReader

        return len(PdfReader(str(pdf)).pages)
    except Exception:  # noqa: BLE001
        return 0


def page_ranges(pages: int, chunk_pages: int) -> list[tuple[int, int]]:
    """1 基闭区间；chunk_pages<=0 或页数不足时返回整篇。"""
    if chunk_pages <= 0 or pages <= chunk_pages:
        return [(1, pages)] if pages else []
    ranges = []
    start = 1
    while start <= pages:
        end = min(start + chunk_pages - 1, pages)
        ranges.append((start, end))
        start = end + 1
    return ranges


async def _wait_job(client: Any, task_id: str, deadline: float) -> str:
    while True:
        await asyncio.sleep(10)
        current = await client.get_task(task_id)
        if current.status in {"completed", "partial", "failed", "canceled"}:
            return current.status
        if time.monotonic() > deadline:
            return "timeout"


def _merge_chunks(pieces: list[Path], out_parse: Path, part: str) -> int:
    """把分段 markdown 按页序合并，并汇总图片。"""
    merged = "\n\n".join(piece.read_text(encoding="utf-8") for piece in pieces)
    out_parse.mkdir(parents=True, exist_ok=True)
    (out_parse / f"{part}.md").write_text(merged, encoding="utf-8")
    images_dir = out_parse / "images"
    images_dir.mkdir(exist_ok=True)
    copied = 0
    for piece in pieces:
        source = piece.parent / "images"
        if not source.is_dir():
            continue
        for item in source.iterdir():
            target = images_dir / item.name
            if target.exists():
                target = images_dir / f"{piece.parent.name}-{item.name}"
            target.write_bytes(item.read_bytes())
            copied += 1
    return copied


async def parse_with_mineru(pdf: Path, out_parse: Path, chunk_pages: int = 100) -> bool:
    """MinerU 解析（>chunk_pages 页自动分段）；完成返回 True。"""
    from datasheet_agent.adapters.mineru import MinerUClient
    from datasheet_agent.config import get_settings

    settings = get_settings()
    client = MinerUClient(
        base_url=settings.mineru_url,
        api_key=settings.mineru_api_key,
        tier=settings.mineru_tier,
        ocr_mode=settings.mineru_ocr_mode,
        timeout_seconds=settings.mineru_request_timeout_seconds,
    )
    started = time.monotonic()
    part = pdf.parent.name
    pages = pdf_page_count(pdf)
    ranges = page_ranges(pages, chunk_pages)
    if not ranges:
        print(f"    cannot determine page count for {part}", flush=True)
        return False
    try:
        if len(ranges) == 1:
            task = await client.submit(pdf)
            status = await _wait_job(client, task.task_id, started + MINERU_DOC_DEADLINE_SECONDS)
            if status != "completed":
                print(f"    MinerU status {status} for {part}", flush=True)
                return False
            result = await client.download_result(task.task_id)
            images = extract_mineru_zip(result.body, part, out_parse)
            print(
                f"  parsed {part} via MinerU images={images} pages={pages} "
                f"seconds={round(time.monotonic() - started, 1)}",
                flush=True,
            )
            return True

        # 分段只合并 markdown/图片，无法合并 middle_json/structured_content；
        # 先清掉上一轮整篇解析留下的产物，避免页码/bbox 与正文错配。
        for stale in ("middle_json.json", "structured_content.json"):
            (out_parse / stale).unlink(missing_ok=True)

        pieces: list[Path] = []
        for index, (begin, end) in enumerate(ranges, start=1):
            task = await client.submit(pdf, page_range=f"{begin}-{end}")
            status = await _wait_job(client, task.task_id, time.monotonic() + 900)
            if status != "completed":
                print(f"    MinerU status {status} for {part} range {begin}-{end}", flush=True)
                return False
            result = await client.download_result(task.task_id)
            piece_dir = out_parse / f".chunk{index}"
            extract_mineru_zip(result.body, part, piece_dir)
            pieces.append(piece_dir / f"{part}.md")
            print(f"  chunk {part} {begin}-{end} ok", flush=True)
        images = _merge_chunks(pieces, out_parse, part)
        for piece in pieces:
            shutil.rmtree(piece.parent, ignore_errors=True)
        print(
            f"  parsed {part} via MinerU images={images} pages={pages} "
            f"chunks={len(ranges)} seconds={round(time.monotonic() - started, 1)}",
            flush=True,
        )
        return True
    finally:
        await client.close()


def _write_meta(out_parse: Path, part: str, parser: str, chunk_pages: int) -> None:
    """记录解析来源与产物指纹，供缓存校验和子集统计使用。"""
    markdown = out_parse / f"{part}.md"
    if not markdown.is_file():
        return
    meta = {
        "parser": parser,
        "tier": "advanced" if parser == "mineru" else None,
        "chunk_pages": chunk_pages,
        "markdown_sha256": sha256_of(markdown)[:16],
        "structured": (out_parse / "middle_json.json").is_file(),
        "parsed_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    (out_parse / f"{part}.meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def _meta(out_parse: Path, part: str) -> dict | None:
    path = out_parse / f"{part}.meta.json"
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def _meta_matches(meta: dict | None, chunk_pages: int) -> bool:
    return bool(meta and meta.get("parser") and meta.get("chunk_pages") == chunk_pages)


def parse_missing(
    pdf: Path, out_parse: Path, *, require_mineru: bool = False, chunk_pages: int = 100
) -> str:
    from datasheet_agent.config import get_settings

    settings = get_settings()
    url = str(settings.mineru_url).rstrip("/") + "/v1/health"
    healthy = False
    try:
        healthy = httpx.get(url, timeout=10).status_code == 200
    except httpx.HTTPError:
        healthy = False
    started = time.monotonic()
    if healthy:
        try:
            if asyncio.run(parse_with_mineru(pdf, out_parse, chunk_pages)):
                _write_meta(out_parse, pdf.parent.name, "mineru", chunk_pages)
                print(f"PARSE_RESULT part={pdf.parent.name} parser=mineru", flush=True)
                return "mineru"
        except Exception as exc:  # noqa: BLE001
            print(
                f"    MinerU error for {pdf.parent.name}: {type(exc).__name__}: {exc}", flush=True
            )
    if require_mineru:
        raise RuntimeError(
            f"MinerU unhealthy/failed for {pdf.parent.name}; strict mode refuses pymupdf fallback"
        )
    parse_with_pymupdf(pdf, out_parse)
    print(
        f"  parsed {pdf.parent.name} via pymupdf4llm "
        f"seconds={round(time.monotonic() - started, 1)}",
        flush=True,
    )
    _write_meta(out_parse, pdf.parent.name, "pymupdf", chunk_pages)
    print(f"PARSE_RESULT part={pdf.parent.name} parser=pymupdf", flush=True)
    return "local"


def process_part(
    part: str,
    entry: dict,
    *,
    skip_parse: bool,
    require_mineru: bool,
    chunk_pages: int,
    force_reparse: bool,
) -> tuple[str, bool]:
    """处理单份手册；返回 (状态, 是否 sha 漂移)。"""
    directory = DATASHEETS / part
    pdf = directory / f"{part}.pdf"
    out_parse = directory / "parse"
    drift = False
    if not pdf.exists():
        print(f"  downloading {part} <- {entry['url']}", flush=True)
        try:
            drift = download_pdf(entry, pdf) == "drift"
        except RuntimeError as exc:
            print(f"  FAIL {part}: {exc}", flush=True)
            return "missing_pdf", drift
    else:
        drift = sha256_of(pdf) != entry["sha256"]

    has_markdown = (out_parse / f"{part}.md").exists()
    meta = _meta(out_parse, part)
    if has_markdown and not force_reparse and not _meta_matches(meta, chunk_pages):
        print(
            f"  WARN {part}: 解析元数据缺失或参数不一致 "
            f"(parser={meta.get('parser') if meta else None}, "
            f"chunk_pages={meta.get('chunk_pages') if meta else None} -> {chunk_pages})",
            flush=True,
        )
    if not skip_parse and (force_reparse or not has_markdown):
        try:
            parse_missing(
                pdf,
                out_parse,
                require_mineru=require_mineru,
                chunk_pages=chunk_pages,
            )
        except RuntimeError as exc:
            print(f"  FAIL {part}: {exc}", flush=True)
            return "missing_parse", drift
        if not (out_parse / f"{part}.md").exists():
            return "missing_parse", drift
    return "ok", drift


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", nargs="*", help="只处理这些 PART")
    parser.add_argument("--skip-parse", action="store_true", help="只下载，不解析")
    parser.add_argument(
        "--require-mineru",
        action="store_true",
        help="MinerU 不可用或失败时直接报错，禁止静默降级到 pymupdf4llm",
    )
    parser.add_argument(
        "--chunk-pages",
        type=int,
        default=0,
        help="超过该页数按页段分段解析；0（默认）表示整篇提交，v4 单文件上限 1000 页",
    )
    parser.add_argument(
        "--force-reparse",
        action="store_true",
        help="即使已有 markdown 也重新解析（用于解析器/参数变更后）",
    )
    parser.add_argument(
        "--concurrency",
        type=int,
        default=0,
        help="统一并发数；0 表示按页数分流（小文档并发、大文档保守）",
    )
    parser.add_argument("--small-pages", type=int, default=35, help="分界页数")
    parser.add_argument("--small-concurrency", type=int, default=3, help="小文档并发")
    parser.add_argument("--large-concurrency", type=int, default=1, help="大文档并发")
    args = parser.parse_args()

    expected = load_expected()
    if args.only:
        expected = {part: entry for part, entry in expected.items() if part in args.only}
    print(f"expected documents: {len(expected)} concurrency={args.concurrency}", flush=True)

    missing_pdf: list[str] = []
    missing_parse: list[str] = []
    drift: list[str] = []
    def run_group(items: list[tuple[str, dict]], workers: int, label: str) -> None:
        if not items:
            return
        started = time.monotonic()
        print(f"== {label}: {len(items)} 份, 并发 {workers} ==", flush=True)
        futures = {}
        with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
            for part, entry in items:
                futures[pool.submit(
                    process_part,
                    part,
                    entry,
                    skip_parse=args.skip_parse,
                    require_mineru=args.require_mineru,
                    chunk_pages=args.chunk_pages,
                    force_reparse=args.force_reparse,
                )] = part
            for future in as_completed(futures):
                part = futures[future]
                try:
                    status, drifted = future.result()
                except Exception as exc:  # noqa: BLE001
                    print(f"  FAIL {part}: {type(exc).__name__}: {exc}", flush=True)
                    missing_parse.append(part)
                    continue
                if drifted:
                    drift.append(part)
                if status == "missing_pdf":
                    missing_pdf.append(part)
                elif status == "missing_parse":
                    missing_parse.append(part)
        print(f"== {label} 完成: {round(time.monotonic() - started, 1)}s ==", flush=True)

    ordered = sorted(expected.items())
    if args.concurrency > 0:
        run_group(ordered, args.concurrency, "统一并发")
    else:
        small = [
            (part, entry)
            for part, entry in ordered
            if (entry.get("pages") or 0) <= args.small_pages
        ]
        large = [
            (part, entry)
            for part, entry in ordered
            if (entry.get("pages") or 0) > args.small_pages
        ]
        run_group(small, args.small_concurrency, f"小文档 ≤{args.small_pages} 页")
        run_group(large, args.large_concurrency, f"大文档 >{args.small_pages} 页")

    if drift:
        print(f"sha drift (kept): {len(drift)} -> {', '.join(sorted(drift))}", flush=True)
    if missing_pdf or missing_parse:
        print(f"NOT READY: missing_pdf={missing_pdf} missing_parse={missing_parse}", flush=True)
        return 1
    print("corpus ready: all pdfs present and parsed", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
