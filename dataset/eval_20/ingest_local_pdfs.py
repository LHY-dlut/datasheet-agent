#!/usr/bin/env python3
"""Upload the local PDFs referenced by the Langfuse 20-question set.

The merged YAML stores ``answer_artifacts/documents/<sha256>/<file>`` paths.
The matching PDFs live under
``/home/10362846/下载/dataset1/sche_review_traj/``; every directory name was
verified to equal the PDF's SHA-256, so the knowledge-base id is
``doc-<sha256[:32]>``.

DOCX attachments are listed but cannot be ingested by the current PDF-only
pipeline (q009 is DOCX-only); they are reported as unsupported.

Usage:
    # Offline check only, no HTTP calls
    uv run --frozen python dataset/eval_20/ingest_local_pdfs.py --group single --dry-run

    # Upload the three single-manual PDFs and wait for ready
    uv run --frozen python dataset/eval_20/ingest_local_pdfs.py --group single
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import hashlib
import json
import time
import zipfile
from pathlib import Path
from typing import Any

import httpx
import yaml
from pypdf import PdfReader, PdfWriter

SOURCE = Path("/home/10362846/下载/langfuse_questions_selected_20_answers_merged.yaml")
PDF_ROOT = Path("/home/10362846/下载/dataset1/sche_review_traj")
DECRYPT_DIR = Path("runtime/decrypted")
DOCX_SANITIZE_DIR = Path("runtime/docx_sanitized")
EMPTY_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


def has_emf(path: Path) -> bool:
    with zipfile.ZipFile(path) as archive:
        return any(name.lower().endswith(".emf") for name in archive.namelist())


def sanitize_docx(source: Path, target: Path) -> str:
    """Replace EMF media with a 1x1 PNG so MinerU can parse the DOCX.

    MinerU 4.0.2 rejects DOCX packages containing image/x-emf. The text and
    tables are what the evaluation needs; the EMF drawings are replaced by a
    transparent placeholder and their relationships are repointed to PNG.
    """
    with zipfile.ZipFile(source) as archive:
        names = archive.namelist()
        emf_names = [name for name in names if name.lower().endswith(".emf")]
        if not emf_names:
            return hashlib.sha256(source.read_bytes()).hexdigest()
        replacements = {
            name: name[: -len(".emf")] + ".png"
            for name in emf_names
        }
        target.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as output:
            for info in archive.infolist():
                if info.is_dir() or info.filename in replacements:
                    continue
                data = archive.read(info.filename)
                if info.filename.endswith(".rels"):
                    text = data.decode("utf-8")
                    for old, new in replacements.items():
                        text = text.replace(Path(old).name, Path(new).name)
                    data = text.encode("utf-8")
                elif info.filename == "[Content_Types].xml":
                    text = data.decode("utf-8")
                    if 'Extension="png"' not in text:
                        text = text.replace(
                            "</Types>",
                            '<Default Extension="png" ContentType="image/png"/></Types>',
                        )
                    data = text.encode("utf-8")
                output.writestr(info, data)
            for new in replacements.values():
                output.writestr(new, EMPTY_PNG)
    return hashlib.sha256(target.read_bytes()).hexdigest()


def decrypt_pdf(source: Path, target: Path) -> str:
    """Decrypt an empty-password PDF and return the new file's SHA-256."""
    reader = PdfReader(str(source))
    if not reader.is_encrypted:
        return hashlib.sha256(source.read_bytes()).hexdigest()
    if reader.decrypt("") <= 0:
        raise ValueError("encrypted PDF requires a password")
    writer = PdfWriter()
    for page in reader.pages:
        writer.add_page(page)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("wb") as handle:
        writer.write(handle)
    return hashlib.sha256(target.read_bytes()).hexdigest()


def load_records() -> list[dict[str, Any]]:
    return yaml.safe_load(SOURCE.read_text(encoding="utf-8"))


def manual_count(record: dict[str, Any]) -> int:
    return len({item["attachment_path"] for item in record["document_answers"]})


def select_records(
    records: list[dict[str, Any]], group: str, question_ids: list[str]
) -> list[dict[str, Any]]:
    selected = []
    for record in records:
        count = manual_count(record)
        if group == "single" and count != 1:
            continue
        if group == "multi" and count < 2:
            continue
        if question_ids and record["question_id"] not in question_ids:
            continue
        selected.append(record)
    return selected


def collect(
    records: list[dict[str, Any]], *, decrypt_encrypted: bool
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, str]]:
    """Return unique PDF jobs, unsupported attachments and an id remap."""
    jobs: dict[str, dict[str, Any]] = {}
    unsupported: list[dict[str, Any]] = []
    remap: dict[str, str] = {}
    for record in records:
        for item in record["document_answers"]:
            rel = item["attachment_path"]
            path = PDF_ROOT / rel
            sha_dir = rel.split("/")[2]
            suffix = path.suffix.lower()
            if suffix not in {".pdf", ".docx"}:
                unsupported.append(
                    {
                        "question_id": record["question_id"],
                        "path": str(path),
                        "reason": "only PDF and DOCX can be ingested",
                    }
                )
                continue
            if not path.exists():
                unsupported.append(
                    {"question_id": record["question_id"], "path": str(path), "reason": "missing"}
                )
                continue
            original_id = "doc-" + sha_dir[:32]
            original_digest = hashlib.sha256(path.read_bytes()).hexdigest()
            if original_digest != sha_dir:
                raise SystemExit(f"SHA-256 mismatch for {path}: {original_digest} != {sha_dir}")
            source_path = path
            digest = original_digest
            decrypted = False
            sanitized = False
            if suffix == ".pdf" and decrypt_encrypted and PdfReader(str(path)).is_encrypted:
                target = DECRYPT_DIR / f"{sha_dir}.pdf"
                digest = decrypt_pdf(path, target)
                source_path = target
                decrypted = True
                remap[original_id] = "doc-" + digest[:32]
            elif suffix == ".docx" and has_emf(path):
                target = DOCX_SANITIZE_DIR / f"{sha_dir}.docx"
                digest = sanitize_docx(path, target)
                source_path = target
                sanitized = True
                remap[original_id] = "doc-" + digest[:32]
            doc_id = "doc-" + digest[:32]
            job = jobs.setdefault(
                doc_id,
                {
                    "document_id": doc_id,
                    "sha256": digest,
                    "path": str(source_path),
                    "original_document_id": original_id if (decrypted or sanitized) else None,
                    "decrypted": decrypted,
                    "sanitized": sanitized,
                    "mime_type": (
                        "application/pdf"
                        if suffix == ".pdf"
                        else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                    ),
                    "questions": [],
                },
            )
            if record["question_id"] not in job["questions"]:
                job["questions"].append(record["question_id"])
    return list(jobs.values()), unsupported, remap


async def wait_ready(
    client: httpx.AsyncClient, document_id: str, *, timeout: float, interval: float
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    while True:
        response = await client.get(f"/v1/documents/{document_id}")
        response.raise_for_status()
        payload = response.json()
        status = payload["status"]
        if status == "ready":
            return payload
        if status == "failed":
            raise RuntimeError(f"{document_id} failed: {payload.get('error')}")
        if time.monotonic() > deadline:
            raise TimeoutError(f"{document_id} not ready after {timeout}s (status={status})")
        await asyncio.sleep(interval)


async def ingest_one(
    client: httpx.AsyncClient,
    job: dict[str, Any],
    *,
    timeout: float,
    interval: float,
) -> dict[str, Any]:
    document_id = job["document_id"]
    response = await client.get(f"/v1/documents/{document_id}")
    if response.status_code == 404:
        path = Path(job["path"])
        with path.open("rb") as handle:
            response = await client.post(
                "/v1/documents",
                files={"file": (path.name, handle, job["mime_type"])},
            )
        if response.status_code >= 400:
            raise RuntimeError(
                f"upload {path.name} failed: HTTP {response.status_code} {response.text[:400]}"
            )
        payload = response.json()
        if payload["document_id"] != document_id or payload["sha256"] != job["sha256"]:
            raise RuntimeError(
                "server returned an unexpected document identity: "
                f"{payload['document_id']} / {payload['sha256']}"
            )
    else:
        if response.status_code >= 400:
            raise RuntimeError(
                f"status {document_id} failed: HTTP {response.status_code} {response.text[:400]}"
            )
        payload = response.json()
        if payload.get("status") == "failed":
            retry = await client.post(f"/v1/documents/{document_id}/retry")
            if retry.status_code >= 400:
                raise RuntimeError(
                    f"retry {document_id} failed: HTTP {retry.status_code} {retry.text[:400]}"
                )
    payload = await wait_ready(
        client, document_id, timeout=timeout, interval=interval
    )
    return {
        "document_id": document_id,
        "status": payload["status"],
        "chunk_count": payload.get("chunk_count"),
        "questions": job["questions"],
        "source": job["path"],
    }


async def run(args: argparse.Namespace) -> None:
    records = load_records()
    selected = select_records(records, args.group, args.question_ids)
    jobs, unsupported, remap = collect(selected, decrypt_encrypted=args.decrypt_encrypted)
    print(
        json.dumps(
            {
                "questions": len(selected),
                "unique_pdfs": len(jobs),
                "unsupported": unsupported,
                "decrypted": remap,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    if args.dry_run:
        for job in jobs:
            print(f"{job['document_id']}  {job['path']}  {','.join(job['questions'])}")
        return

    timeout = httpx.Timeout(args.timeout)
    results: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    async with httpx.AsyncClient(base_url=args.base_url.rstrip("/"), timeout=timeout) as client:
        semaphore = asyncio.Semaphore(args.concurrency)

        async def one(job: dict[str, Any]) -> None:
            async with semaphore:
                try:
                    result = await ingest_one(
                        client, job, timeout=args.timeout, interval=args.interval
                    )
                except Exception as exc:
                    failure = {
                        "document_id": job["document_id"],
                        "source": job["path"],
                        "questions": job["questions"],
                        "status": "failed",
                        "error": f"{type(exc).__name__}: {exc}",
                    }
                    failures.append(failure)
                    print(json.dumps(failure, ensure_ascii=False), flush=True)
                    return
                results.append(result)
                print(json.dumps(result, ensure_ascii=False), flush=True)

        await asyncio.gather(*(one(job) for job in jobs))

    mapping: dict[str, list[str]] = {}
    for result in results:
        for question_id in result["questions"]:
            mapping.setdefault(question_id, []).append(result["document_id"])
    payload = {
        "documents": results,
        "by_question": mapping,
        "unsupported": unsupported,
        "failures": failures,
        "remap": remap,
    }
    args.mapping_out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"mapping written to {args.mapping_out}")
    print(
        json.dumps(
            {"ready": len(results), "failed": len(failures), "unsupported": len(unsupported)},
            ensure_ascii=False,
        )
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Upload local PDFs for the eval_20 set")
    parser.add_argument("--group", choices=["single", "multi", "all"], default="single")
    parser.add_argument("--question-ids", nargs="+", default=[])
    parser.add_argument("--base-url", default="http://127.0.0.1:8001")
    parser.add_argument("--concurrency", type=int, default=1)
    parser.add_argument("--timeout", type=float, default=1800)
    parser.add_argument("--interval", type=float, default=3)
    parser.add_argument(
        "--mapping-out", type=Path, default=Path("dataset/eval_20/local_document_ids.json")
    )
    parser.add_argument(
        "--decrypt-encrypted",
        action="store_true",
        default=True,
        help="decrypt empty-password PDFs into runtime/decrypted before upload",
    )
    parser.add_argument("--no-decrypt-encrypted", dest="decrypt_encrypted", action="store_false")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.concurrency < 1 or args.timeout <= 0 or args.interval <= 0:
        parser.error("concurrency, timeout and interval must be positive")
    asyncio.run(run(args))


if __name__ == "__main__":
    main()
