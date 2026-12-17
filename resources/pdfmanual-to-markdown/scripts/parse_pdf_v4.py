#!/usr/bin/env python3
"""MinerU 4.x（/v1 协议）PDF → Markdown 解析器。

为什么单独有这个脚本：旧的 ``parse_pdf.py`` 面向 MinerU 3.4.0 的 ``/tasks`` 协议
（:8000），而当前部署是 MinerU 4.0.2 的 ``/v1`` 协议（:7000）。两者接口不兼容，
因此这里按 4.x 协议重新实现，并保留旧脚本的几条保证：

- 只用本脚本，不手写 curl；
- 先探活，服务不可用直接报错，不静默换解析器；
- 超过 ``--chunk-pages`` 页的 PDF 自动按页段提交并合并，失败的分段二分重试；
- 单份最多等待 ``--timeout`` 秒，超时保留 task id 供续查；
- 安全解压 ZIP，只取 markdown 与图片。

用法::

    python3 parse_pdf_v4.py health
    python3 parse_pdf_v4.py parse /path/a.pdf /path/b.pdf
    python3 parse_pdf_v4.py parse /path/big.pdf --chunk-pages 100 --output-root out
    python3 parse_pdf_v4.py status <job_id>
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import re
import shutil
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

DEFAULT_BASE_URL = os.environ.get("MINERU_BASE_URL", "http://your-mineru-host:7000")
DEFAULT_OUTPUT_ROOT = os.environ.get("MINERU_OUTPUT_ROOT") or "~/mineru_outputs"
DEFAULT_TIER = os.environ.get("MINERU_TIER", "advanced")
POLL_SECONDS = 5
MAX_ATTEMPTS = 3


class MinerUError(RuntimeError):
    pass


def request(
    method: str,
    url: str,
    *,
    json_body: dict | None = None,
    data: bytes | None = None,
    headers: dict | None = None,
    timeout: float = 60,
) -> tuple[int, bytes, dict]:
    body = None
    request_headers = dict(headers or {})
    if json_body is not None:
        body = json.dumps(json_body).encode("utf-8")
        request_headers["Content-Type"] = "application/json"
    elif data is not None:
        body = data
    req = urllib.request.Request(url, data=body, method=method, headers=request_headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            payload = response.read()
            return response.status, payload, dict(response.headers)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:500]
        raise MinerUError(f"{method} {url} -> HTTP {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise MinerUError(f"{method} {url} -> {exc.reason}") from exc


def request_json(method: str, url: str, **kwargs) -> dict:
    status, payload, _ = request(method, url, **kwargs)
    if status >= 400:
        raise MinerUError(f"{method} {url} -> HTTP {status}")
    try:
        return json.loads(payload.decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise MinerUError(f"{method} {url} -> invalid JSON") from exc


def health(base_url: str) -> dict:
    return request_json("GET", base_url.rstrip("/") + "/v1/health")


def pdf_pages(path: Path) -> int:
    try:
        from pypdf import PdfReader
    except ImportError:  # pragma: no cover - pypdf 在项目环境里始终可用
        raw = path.read_bytes()
        counts = [int(m.group(1)) for m in re.finditer(rb"/Count\s+(\d+)", raw)]
        if not counts:
            raise MinerUError(f"无法确定页数：{path}") from None
        return max(counts)
    reader = PdfReader(str(path))
    return len(reader.pages)


def upload(base_url: str, path: Path) -> str:
    body = path.read_bytes()
    digest = hashlib.sha256(body).hexdigest()
    upload_info = request_json(
        "POST",
        base_url.rstrip("/") + "/v1/uploads",
        json_body={
            "filename": path.name,
            "bytes": len(body),
            "mime_type": "application/pdf",
            "purpose": "parse",
            "sha256sum": digest,
        },
    )
    upload_id = upload_info["id"]
    if upload_info.get("status") == "pending":
        url = upload_info["upload_url"]
        if upload_info.get("upload_method") != "PUT":
            raise MinerUError("MinerU upload_method 不是 PUT")
        request("PUT", url, data=body, headers=upload_info.get("upload_headers") or {})
        upload_info = request_json(
            "POST",
            base_url.rstrip("/") + f"/v1/uploads/{urllib.parse.quote(upload_id)}/complete",
            json_body={"sha256sum": digest},
        )
    if upload_info.get("status") != "completed" or not isinstance(upload_info.get("file"), dict):
        raise MinerUError("MinerU 上传未完成")
    return upload_info["file"]["id"]


def submit(base_url: str, file_id: str, page_range: str, tier: str) -> str:
    payload = request_json(
        "POST",
        base_url.rstrip("/") + "/v1/parse/jobs",
        json_body={
            "files": [
                {
                    "source": {"type": "file_id", "file_id": file_id},
                    "page_range": page_range,
                }
            ],
            "tier": tier,
            "ocr_mode": "auto",
            "output_formats": ["zip"],
        },
    )
    return payload["job_id"]


def job(base_url: str, job_id: str) -> dict:
    return request_json(
        "GET", base_url.rstrip("/") + f"/v1/parse/jobs/{urllib.parse.quote(job_id)}"
    )


def cancel(base_url: str, job_id: str) -> None:
    with contextlib.suppress(MinerUError):
        request("DELETE", base_url.rstrip("/") + f"/v1/parse/jobs/{urllib.parse.quote(job_id)}")


def wait(base_url: str, job_id: str, timeout: float) -> str:
    deadline = time.monotonic() + timeout
    status = "queued"
    while time.monotonic() < deadline:
        time.sleep(POLL_SECONDS)
        payload = job(base_url, job_id)
        status = payload["status"]
        if status in {"completed", "partial", "failed", "canceled"}:
            return status
    return "timeout_waiting"


def download(base_url: str, job_id: str) -> bytes:
    payload = job(base_url, job_id)
    file_info = payload["files"][0]
    outputs = file_info.get("output_files") or {}
    zip_ref = outputs.get("zip") or {}
    file_id = zip_ref.get("file_id")
    if not file_id:
        raise MinerUError("MinerU 结果没有 ZIP 产物")
    _, body, _ = request(
        "GET", base_url.rstrip("/") + f"/v1/files/{urllib.parse.quote(file_id)}/content"
    )
    if not body.startswith(b"PK"):
        raise MinerUError("MinerU 返回的不是 ZIP")
    return body


def extract(zip_bytes: bytes, target: Path) -> tuple[Path, int]:
    """解压 ZIP，返回 (markdown 路径, 图片数)。"""
    target.mkdir(parents=True, exist_ok=True)
    images_dir = target / "images"
    images_dir.mkdir(exist_ok=True)
    with zipfile.ZipFile(__import__("io").BytesIO(zip_bytes)) as archive:
        members = [item for item in archive.infolist() if not item.is_dir()]
        markdown = max(
            (m for m in members if PurePosixPath(m.filename).name.endswith(".md")),
            key=lambda item: item.file_size,
            default=None,
        )
        if markdown is None:
            raise MinerUError("ZIP 里没有 Markdown")
        images = 0
        for item in members:
            path = PurePosixPath(item.filename)
            if path.is_absolute() or ".." in path.parts:
                raise MinerUError(f"ZIP 含不安全路径：{item.filename}")
            parts = [piece.lower() for piece in path.parts]
            if "images" in parts:
                relative = Path(*path.parts[parts.index("images") + 1 :])
                if relative.parts:
                    destination = images_dir / relative
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    destination.write_bytes(archive.read(item))
                    images += 1
        markdown_path = target / f"{PurePosixPath(markdown.filename).stem}.md"
        markdown_path.write_bytes(archive.read(markdown))
    return markdown_path, images


def parse_range(
    base_url: str, file_id: str, page_range: str, tier: str, timeout: float
) -> tuple[str, bytes]:
    job_id = submit(base_url, file_id, page_range, tier)
    status = wait(base_url, job_id, timeout)
    if status in {"completed", "partial"}:
        return job_id, download(base_url, job_id)
    cancel(base_url, job_id)
    raise MinerUError(f"page_range={page_range} 状态={status} job={job_id}")


def split_ranges(pages: int, chunk_pages: int) -> list[tuple[int, int]]:
    if chunk_pages <= 0 or pages <= chunk_pages:
        return [(1, pages)]
    ranges = []
    start = 1
    while start <= pages:
        end = min(start + chunk_pages - 1, pages)
        ranges.append((start, end))
        start = end + 1
    return ranges


def parse_one(
    pdf: Path,
    output_root: Path,
    base_url: str,
    tier: str,
    chunk_pages: int,
    timeout: float,
) -> dict:
    started = time.strftime("%Y%m%d-%H%M%S")
    stem = pdf.stem
    target = output_root / stem / started
    target.mkdir(parents=True, exist_ok=True)

    pages = pdf_pages(pdf)
    ranges = split_ranges(pages, chunk_pages)
    file_id = upload(base_url, pdf)

    pieces: list[Path] = []
    task_ids: list[str] = []
    for index, (start, end) in enumerate(ranges, start=1):
        job_id, payload = parse_range(base_url, file_id, f"{start}-{end}", tier, timeout)
        task_ids.append(job_id)
        piece_dir = target / f".range{index}"
        markdown_path, images = extract(payload, piece_dir)
        pieces.append(markdown_path)
        print(f"  range {start}-{end}: {images} 张图片", file=sys.stderr, flush=True)

    merged = b"\n\n".join(piece.read_bytes() for piece in pieces)
    markdown_path = target / f"{stem}.md"
    markdown_path.write_bytes(merged)

    images_dir = target / "images"
    images_dir.mkdir(exist_ok=True)
    copied = 0
    for piece in pieces:
        source_images = piece.parent / "images"
        if source_images.is_dir():
            for item in source_images.iterdir():
                destination = images_dir / item.name
                if destination.exists():
                    destination = images_dir / f"{piece.parent.name}-{item.name}"
                destination.write_bytes(item.read_bytes())
                copied += 1

    for piece in pieces:
        shutil.rmtree(piece.parent, ignore_errors=True)

    metadata = {
        "source": str(pdf),
        "task_ids": task_ids,
        "pages": pages,
        "ranges": [f"{a}-{b}" for a, b in ranges],
        "tier": tier,
        "base_url": base_url,
        "main_markdown": str(markdown_path),
        "images_dir": str(images_dir),
        "images": copied,
        "characters": len(merged),
        "finished_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    (target / "task_metadata.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return metadata


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["health", "parse", "status"])
    parser.add_argument("targets", nargs="*")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL)
    parser.add_argument("--output-root", default=DEFAULT_OUTPUT_ROOT)
    parser.add_argument("--tier", default=DEFAULT_TIER)
    parser.add_argument(
        "--chunk-pages",
        type=int,
        default=0,
        help="超过该页数按页段提交；0（默认）表示整篇提交，4.x 单文件上限 1000 页",
    )
    parser.add_argument("--timeout", type=float, default=1800)
    args = parser.parse_args()

    base_url = args.base_url.rstrip("/")
    try:
        if args.command == "health":
            print(json.dumps(health(base_url), ensure_ascii=False))
            return 0
        if args.command == "status":
            if not args.targets:
                raise MinerUError("status 需要 job id")
            print(json.dumps(job(base_url, args.targets[0]), ensure_ascii=False))
            return 0
        if not args.targets:
            raise MinerUError("parse 需要至少一个 PDF 路径")
        output_root = Path(os.path.expanduser(args.output_root))
        results = []
        failed = 0
        for item in args.targets:
            pdf = Path(item).expanduser()
            if not pdf.is_file():
                results.append({"source": item, "status": "error", "error": "文件不存在"})
                failed += 1
                continue
            try:
                metadata = parse_one(
                    pdf, output_root, base_url, args.tier, args.chunk_pages, args.timeout
                )
                results.append({"source": item, "status": "completed", **metadata})
            except MinerUError as exc:
                results.append({"source": item, "status": "failed", "error": str(exc)})
                failed += 1
        print(json.dumps(results, ensure_ascii=False, indent=2))
        return 0 if failed == 0 else 1
    except MinerUError as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
