#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Submit PDFs to MinerU and persist Markdown, images, and result packages."""

from __future__ import print_function

import argparse
import base64
import datetime
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path, PurePosixPath

import requests


DEFAULT_BASE_URL = "http://your-mineru-host:8000"
DEFAULT_OUTPUT_ROOT = os.environ.get("MINERU_OUTPUT_ROOT") or "~/mineru_outputs"
DEFAULT_TIMEOUT_SECONDS = 30 * 60
DEFAULT_POLL_INTERVAL = 3.0
DEFAULT_HTTP_TIMEOUT = 120
DEFAULT_BACKEND = "hybrid-engine"
DEFAULT_PARSE_METHOD = "auto"
DEFAULT_EFFORT = "medium"
DEFAULT_LANGUAGE = "ch"
DEFAULT_CHUNK_PAGES = 100
DEFAULT_CHUNK_THRESHOLD_PAGES = 100
MAX_ARCHIVE_FILES = 200000
MAX_ARCHIVE_BYTES = 20 * 1024 * 1024 * 1024
TERMINAL_STATUSES = {"completed", "failed"}
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}
METADATA_SCHEMA_VERSION = 2

# Identifies one CLI invocation. Two operation_history entries carrying
# different invocation ids prove the work spanned separate process runs,
# which is the auditable difference between submit-then-resume and a
# single synchronous conversion.
INVOCATION_ID = "%d-%s" % (
    os.getpid(),
    datetime.datetime.now().strftime("%Y%m%d%H%M%S%f"),
)

# Command summary for the invocation currently running. Set once in main()
# so operations appended to metadata written by an earlier run are attributed
# to the command that actually performed them, not the stored original.
CURRENT_COMMAND = None


class SkillError(Exception):
    pass


class ApiError(SkillError):
    def __init__(self, message, status_code=None, response_body=None):
        super(ApiError, self).__init__(message)
        self.status_code = status_code
        self.response_body = response_body


class ValidationError(SkillError):
    pass


def now_iso():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def timestamp_slug():
    return datetime.datetime.now().strftime("%Y%m%d-%H%M%S")


def clean_name(value):
    value = re.sub(r"[^\w.\-]+", "_", value, flags=re.UNICODE).strip("._")
    return value or "document"


def atomic_write_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_name(path.name + ".tmp")
    temp_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    os.replace(str(temp_path), str(path))


def create_unique_dir(output_root, document_name, prefix=None):
    root = Path(output_root).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    document_dir = root / clean_name(document_name)
    document_dir.mkdir(parents=True, exist_ok=True)
    base = prefix or timestamp_slug()
    candidate = document_dir / base
    index = 2
    while candidate.exists():
        candidate = document_dir / (base + "-" + str(index))
        index += 1
    candidate.mkdir(parents=True)
    return candidate


def validate_pdf(path):
    pdf_path = Path(path).expanduser().resolve()
    if not pdf_path.is_file():
        raise ValidationError("PDF file does not exist: %s" % pdf_path)
    if pdf_path.suffix.lower() != ".pdf":
        raise ValidationError("Input is not a .pdf file: %s" % pdf_path)
    if pdf_path.stat().st_size < 8:
        raise ValidationError("PDF file is too small to be valid: %s" % pdf_path)
    with pdf_path.open("rb") as handle:
        header = handle.read(8)
    if not header.startswith(b"%PDF-"):
        raise ValidationError("File does not have a PDF header: %s" % pdf_path)
    return pdf_path


def resolve_inputs(raw_inputs):
    resolved = []
    errors = []
    seen = set()
    for raw in raw_inputs:
        expanded = os.path.expanduser(raw)
        matches = glob.glob(expanded)
        if not matches:
            matches = [expanded]
        for match in matches:
            path = Path(match).expanduser()
            if path.is_dir():
                candidates = sorted(path.glob("*.pdf")) + sorted(path.glob("*.PDF"))
                if not candidates:
                    errors.append({
                        "source_input": raw,
                        "status": "error",
                        "error": {
                            "type": "ValidationError",
                            "message": "Directory contains no PDF files: %s" % path.resolve(),
                        },
                    })
                    continue
            else:
                candidates = [path]
            for candidate in candidates:
                try:
                    pdf_path = validate_pdf(candidate)
                except ValidationError as exc:
                    errors.append({
                        "source_input": raw,
                        "status": "error",
                        "error": serialize_error(exc),
                    })
                    continue
                key = str(pdf_path)
                if key not in seen:
                    seen.add(key)
                    resolved.append(pdf_path)
    return resolved, errors


def build_session(token_env):
    session = requests.Session()
    session.trust_env = False
    session.headers.update({"Accept": "application/json, application/zip"})
    if token_env:
        token = os.environ.get(token_env)
        if not token:
            raise ValidationError("Authentication environment variable is empty: %s" % token_env)
        session.headers.update({"Authorization": "Bearer " + token})
    return session


def normalize_base_url(value):
    value = value.strip().rstrip("/")
    if not value.startswith(("http://", "https://")):
        raise ValidationError("MinerU base URL must start with http:// or https://")
    return value


def response_excerpt(response, limit=2000):
    try:
        text = response.text
    except Exception:
        return ""
    return text[:limit]


def request_json(session, method, url, timeout, **kwargs):
    try:
        response = session.request(method, url, timeout=timeout, **kwargs)
    except requests.RequestException as exc:
        raise ApiError("MinerU request failed: %s" % exc)
    if response.status_code >= 400:
        raise ApiError(
            "MinerU returned HTTP %s for %s" % (response.status_code, url),
            status_code=response.status_code,
            response_body=response_excerpt(response),
        )
    try:
        return response.json()
    except ValueError:
        raise ApiError(
            "MinerU returned a non-JSON response for %s" % url,
            status_code=response.status_code,
            response_body=response_excerpt(response),
        )


def get_health(session, base_url, timeout):
    return request_json(session, "GET", base_url + "/health", timeout)


def request_form(args, start_page_id=None, end_page_id=None):
    fields = [
        ("lang_list", args.lang),
        ("backend", args.backend),
        ("parse_method", args.parse_method),
        ("effort", args.effort),
        ("formula_enable", str(args.formula_enable).lower()),
        ("table_enable", str(args.table_enable).lower()),
        ("image_analysis", str(args.image_analysis).lower()),
        ("return_md", "true"),
        ("return_middle_json", "true"),
        ("return_model_output", "false"),
        ("return_content_list", "true"),
        ("return_images", "true"),
        ("response_format_zip", "true"),
        ("return_original_file", "false"),
    ]
    if start_page_id is not None:
        fields.append(("start_page_id", str(start_page_id)))
    if end_page_id is not None:
        fields.append(("end_page_id", str(end_page_id)))
    return fields


def get_pdf_page_count(pdf_path):
    """Return (page_count, warning). Keep parsing usable if page counting fails."""
    try:
        output = subprocess.check_output(
            ["pdfinfo", str(pdf_path)],
            stderr=subprocess.STDOUT,
            universal_newlines=True,
        )
    except Exception as exc:
        return None, "Unable to determine page count with pdfinfo: %s" % exc
    for line in output.splitlines():
        if line.startswith("Pages:"):
            value = line.split(":", 1)[1].strip()
            try:
                count = int(value)
            except ValueError:
                return None, "pdfinfo returned an invalid Pages value: %s" % value
            if count <= 0:
                return None, "pdfinfo returned a non-positive Pages value: %s" % value
            return count, None
    return None, "pdfinfo output did not contain a Pages line"


def should_chunk(args, page_count):
    return (
        getattr(args, "auto_chunk", False)
        and page_count is not None
        and page_count > args.chunk_threshold_pages
    )


def iter_page_chunks(page_count, chunk_pages):
    index = 1
    start = 1
    while start <= page_count:
        end = min(page_count, start + chunk_pages - 1)
        yield index, start, end, start - 1, end - 1
        index += 1
        start = end + 1


def chunk_label(start_page, end_page):
    return "chunk_%04d_%04d" % (start_page, end_page)


def cli_command_summary(args):
    """Describe the invoking command without echoing credential material."""
    parts = [getattr(args, "command", "unknown")]
    if getattr(args, "no_wait", False):
        parts.append("--no-wait")
    if getattr(args, "wait", False):
        parts.append("--wait")
    if getattr(args, "download", True) is False:
        parts.append("--no-download")
    if getattr(args, "keep_raw", False):
        parts.append("--keep-raw")
    return " ".join(parts)


def initial_metadata(pdf_path, output_dir, args):
    return {
        "schema_version": METADATA_SCHEMA_VERSION,
        "operation": "parse",
        "cli_command": cli_command_summary(args),
        "status": "preparing",
        "created_at": now_iso(),
        "updated_at": now_iso(),
        "source_pdf": str(pdf_path),
        "source_size_bytes": pdf_path.stat().st_size,
        "output_dir": str(output_dir),
        "base_url": normalize_base_url(args.base_url),
        "task_id": None,
        "request": {
            "backend": args.backend,
            "parse_method": args.parse_method,
            "effort": args.effort,
            "language": args.lang,
            "formula_enable": args.formula_enable,
            "table_enable": args.table_enable,
            "image_analysis": args.image_analysis,
            "response_format_zip": True,
            "keep_raw": getattr(args, "keep_raw", False),
        },
        "status_history": [],
        "operation_history": [],
        "result": {},
        "error": None,
    }


def update_metadata(metadata_path, metadata, **changes):
    metadata.update(changes)
    metadata["updated_at"] = now_iso()
    atomic_write_json(metadata_path, metadata)


def append_status(metadata_path, metadata, status_payload):
    status = status_payload.get("status", "unknown")
    history = metadata.setdefault("status_history", [])
    if not history or history[-1].get("status") != status:
        entry = {
            "checked_at": now_iso(),
            "status": status,
        }
        for key in ("queued_ahead", "created_at", "started_at", "completed_at", "error"):
            if key in status_payload and status_payload[key] is not None:
                entry[key] = status_payload[key]
        history.append(entry)
    metadata["status"] = status
    metadata["last_status_payload"] = status_payload
    update_metadata(metadata_path, metadata)


def append_operation(metadata_path, metadata, operation, **fields):
    """Record one auditable client operation against this task.

    The history distinguishes an asynchronous submit followed by a later
    status query from a single synchronous conversion, without relying on
    prose in a report.
    """
    history = metadata.setdefault("operation_history", [])
    entry = {
        "sequence": len(history) + 1,
        "operation": operation,
        "at": now_iso(),
        "invocation_id": INVOCATION_ID,
        "command": CURRENT_COMMAND or metadata.get("cli_command"),
    }
    for key, value in sorted(fields.items()):
        entry[key] = value
    history.append(entry)
    update_metadata(metadata_path, metadata)
    return entry


def submit_task(session, base_url, pdf_path, args, start_page_id=None, end_page_id=None):
    with pdf_path.open("rb") as handle:
        files = {"files": (pdf_path.name, handle, "application/pdf")}
        return request_json(
            session,
            "POST",
            base_url + "/tasks",
            args.http_timeout,
            data=request_form(args, start_page_id=start_page_id, end_page_id=end_page_id),
            files=files,
        )


def get_task_status(session, base_url, task_id, timeout):
    return request_json(session, "GET", base_url + "/tasks/" + task_id, timeout)


def wait_for_task(session, base_url, task_id, timeout_seconds, poll_interval, http_timeout, metadata_path, metadata):
    deadline = time.monotonic() + timeout_seconds
    while True:
        status_payload = get_task_status(session, base_url, task_id, http_timeout)
        append_status(metadata_path, metadata, status_payload)
        status = status_payload.get("status", "unknown")
        if status in TERMINAL_STATUSES:
            return status_payload, False
        if time.monotonic() >= deadline:
            return status_payload, True
        remaining = deadline - time.monotonic()
        time.sleep(max(0.1, min(poll_interval, remaining)))


def safe_extract_zip(zip_path, destination):
    destination = Path(destination).resolve()
    destination.mkdir(parents=True, exist_ok=True)
    total_files = 0
    total_bytes = 0
    with zipfile.ZipFile(str(zip_path)) as archive:
        for info in archive.infolist():
            total_files += 1
            total_bytes += info.file_size
            if total_files > MAX_ARCHIVE_FILES or total_bytes > MAX_ARCHIVE_BYTES:
                raise ValidationError("MinerU result archive exceeds safety limits")
            path = PurePosixPath(info.filename)
            if path.is_absolute() or ".." in path.parts:
                raise ValidationError("Unsafe path in MinerU result archive: %s" % info.filename)
            unix_mode = (info.external_attr >> 16) & 0o170000
            if unix_mode == 0o120000:
                raise ValidationError("Symlink is not allowed in MinerU result archive: %s" % info.filename)
        archive.extractall(str(destination))


def copy_unique(source, destination_dir):
    destination_dir.mkdir(parents=True, exist_ok=True)
    candidate = destination_dir / source.name
    index = 2
    while candidate.exists():
        candidate = destination_dir / (source.stem + "__" + str(index) + source.suffix)
        index += 1
    shutil.copy2(str(source), str(candidate))
    return candidate


def normalize_extracted_result(raw_dir, output_dir, document_stem):
    markdown_files = sorted(raw_dir.rglob("*.md"), key=lambda item: (-item.stat().st_size, str(item)))
    if not markdown_files:
        raise ValidationError("MinerU result archive does not contain Markdown")
    source_markdown = markdown_files[0]
    main_markdown = output_dir / (clean_name(document_stem) + ".md")
    shutil.copy2(str(source_markdown), str(main_markdown))

    images_dir = output_dir / "images"
    images_dir.mkdir(exist_ok=True)
    preferred_images = source_markdown.parent / "images"
    image_files = []
    if preferred_images.is_dir():
        image_files = [path for path in preferred_images.rglob("*") if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES]
    if not image_files:
        image_files = [path for path in raw_dir.rglob("*") if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES]
    copied_images = [copy_unique(path, images_dir) for path in sorted(image_files)]

    return {
        "main_markdown": str(main_markdown),
        "main_markdown_bytes": main_markdown.stat().st_size,
        "source_markdown_in_archive": str(source_markdown.relative_to(raw_dir)),
        "images_dir": str(images_dir),
        "image_count": len(copied_images),
        "raw_dir": str(raw_dir),
    }


def decode_data_url(value):
    if not isinstance(value, str) or not value.startswith("data:") or ";base64," not in value:
        raise ValidationError("Unsupported image value in MinerU JSON response")
    encoded = value.split(";base64,", 1)[1]
    try:
        return base64.b64decode(encoded, validate=True)
    except Exception as exc:
        raise ValidationError("Invalid base64 image in MinerU response: %s" % exc)


def materialize_json_result(payload, output_dir, document_stem):
    raw_json = output_dir / "mineru_response.json"
    atomic_write_json(raw_json, payload)
    results = payload.get("results", payload)
    if not isinstance(results, dict) or not results:
        raise ValidationError("MinerU JSON response does not contain results")
    selected = results.get(document_stem)
    if not isinstance(selected, dict):
        selected = next((value for value in results.values() if isinstance(value, dict)), None)
    if not selected:
        raise ValidationError("MinerU JSON response has no document result")
    markdown = selected.get("md_content") or selected.get("markdown") or selected.get("md")
    if markdown is None:
        raise ValidationError("MinerU JSON response does not contain Markdown content")
    main_markdown = output_dir / (clean_name(document_stem) + ".md")
    main_markdown.write_text(markdown, encoding="utf-8")
    images_dir = output_dir / "images"
    images_dir.mkdir(exist_ok=True)
    image_count = 0
    images = selected.get("images") or {}
    if isinstance(images, dict):
        for raw_name, data_url in images.items():
            name = clean_name(Path(raw_name).name)
            if not Path(name).suffix:
                name += ".png"
            path = images_dir / name
            path.write_bytes(decode_data_url(data_url))
            image_count += 1
    return {
        "main_markdown": str(main_markdown),
        "main_markdown_bytes": main_markdown.stat().st_size,
        "images_dir": str(images_dir),
        "image_count": image_count,
        "raw_json": str(raw_json),
    }


def validate_result_artifacts(result):
    markdown_path = Path(result["main_markdown"])
    text = markdown_path.read_text(encoding="utf-8")
    if not text.strip():
        raise ValidationError("MinerU completed but produced empty Markdown")

    base64_images = len(re.findall(r"data:image/[^;\s]+;base64,", text, flags=re.IGNORECASE))
    long_lines = sum(1 for line in text.splitlines() if len(line) > 10000)
    image_targets = re.findall(r"!\[[^\]]*\]\(([^)]+)\)", text)
    image_targets.extend(re.findall(r"<img\b[^>]*\bsrc=[\"']([^\"']+)[\"']", text, flags=re.IGNORECASE))
    missing_references = []
    for target in image_targets:
        target = target.strip().split("#", 1)[0].split("?", 1)[0]
        if not target or target.startswith(("http://", "https://", "data:", "#")):
            continue
        relative = Path(target)
        if relative.is_absolute() or not (markdown_path.parent / relative).is_file():
            missing_references.append(target)

    quality = {
        "markdown_chars": len(text),
        "markdown_lines": len(text.splitlines()),
        "base64_image_count": base64_images,
        "overlong_line_count": long_lines,
        "image_reference_count": len(image_targets),
        "missing_image_references": missing_references,
    }
    if base64_images:
        raise ValidationError("Markdown contains embedded base64 images")
    if missing_references:
        raise ValidationError(
            "Markdown contains missing image references: %s" % ", ".join(missing_references[:10])
        )
    result["quality"] = quality
    return result


def cleanup_raw_result(result, keep_raw):
    if keep_raw:
        return result
    raw_dir = result.get("raw_dir")
    if raw_dir:
        shutil.rmtree(str(raw_dir), ignore_errors=True)
        result["raw_dir_removed"] = True
        result.pop("raw_dir", None)
    raw_json = result.get("raw_json")
    if raw_json:
        try:
            Path(raw_json).unlink()
        except OSError:
            pass
        result["raw_json_removed"] = True
        result.pop("raw_json", None)
    return result


def create_local_package(output_dir, package_path):
    with zipfile.ZipFile(str(package_path), "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(output_dir.rglob("*")):
            if not path.is_file() or path == package_path:
                continue
            archive.write(str(path), str(path.relative_to(output_dir)))


def download_result(session, base_url, task_id, output_dir, document_stem, http_timeout, keep_raw=False):
    url = base_url + "/tasks/" + task_id + "/result"
    try:
        response = session.get(url, timeout=http_timeout, stream=True)
    except requests.RequestException as exc:
        raise ApiError("Failed to download MinerU task result: %s" % exc)
    if response.status_code >= 400:
        raise ApiError(
            "MinerU returned HTTP %s while downloading task result" % response.status_code,
            status_code=response.status_code,
            response_body=response_excerpt(response),
        )
    content_type = (response.headers.get("Content-Type") or "").lower()
    prefix = b""
    iterator = response.iter_content(chunk_size=1024 * 1024)
    try:
        prefix = next(iterator)
    except StopIteration:
        prefix = b""

    if "application/zip" in content_type or prefix.startswith(b"PK"):
        package_path = output_dir / "mineru_result.zip"
        with package_path.open("wb") as handle:
            handle.write(prefix)
            for chunk in iterator:
                if chunk:
                    handle.write(chunk)
        raw_dir = output_dir / "raw"
        safe_extract_zip(package_path, raw_dir)
        result = normalize_extracted_result(raw_dir, output_dir, document_stem)
        result["result_package"] = str(package_path)
        result["package_source"] = "mineru"
        result["package_bytes"] = package_path.stat().st_size
        result = validate_result_artifacts(result)
        cleanup_raw_result(result, keep_raw)
        return result

    body = prefix + b"".join(iterator)
    try:
        payload = json.loads(body.decode("utf-8"))
    except Exception:
        raise ApiError(
            "MinerU task result is neither ZIP nor JSON",
            status_code=response.status_code,
            response_body=body[:2000].decode("utf-8", "replace"),
        )
    result = materialize_json_result(payload, output_dir, document_stem)
    package_path = output_dir / "mineru_result.zip"
    result["result_package"] = str(package_path)
    result["package_source"] = "local"
    cleanup_raw_result(result, keep_raw)
    create_local_package(output_dir, package_path)
    result["package_bytes"] = package_path.stat().st_size
    return validate_result_artifacts(result)


def serialize_error(exc):
    payload = {"type": exc.__class__.__name__, "message": str(exc)}
    if isinstance(exc, ApiError):
        payload["http_status"] = exc.status_code
        payload["response_body"] = exc.response_body
    return payload


def copy_chunk_images(chunk_dir, parent_images_dir, label):
    chunk_images = chunk_dir / "images"
    copied = []
    if not chunk_images.is_dir():
        return copied
    for path in sorted(chunk_images.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in IMAGE_SUFFIXES:
            continue
        rel = path.relative_to(chunk_images)
        dest = parent_images_dir / label / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(str(path), str(dest))
        copied.append(dest)
    return copied


def rewrite_markdown_image_links(text, chunk_dir, label):
    def rewrite_target(target):
        raw = target.strip()
        if not raw or raw.startswith(("http://", "https://", "data:", "#")):
            return target
        base = raw.split("#", 1)[0].split("?", 1)[0]
        suffix = raw[len(base):]
        if not base or Path(base).is_absolute():
            return target
        posix = PurePosixPath(base)
        parts = posix.parts
        if parts and parts[0] == "images":
            rest = PurePosixPath(*parts[1:]) if len(parts) > 1 else PurePosixPath(Path(base).name)
            return str(PurePosixPath("images", label, rest)) + suffix
        if (chunk_dir / base).is_file():
            return str(PurePosixPath("images", label, Path(base).name)) + suffix
        return target

    def markdown_repl(match):
        return match.group(1) + rewrite_target(match.group(2)) + match.group(3)

    def html_repl(match):
        return match.group(1) + rewrite_target(match.group(2)) + match.group(3)

    text = re.sub(r"(!\[[^\]]*\]\()([^\)]+)(\))", markdown_repl, text)
    text = re.sub(r"(<img\b[^>]*\bsrc=[\"'])([^\"']+)([\"'])", html_repl, text, flags=re.IGNORECASE)
    return text


def merge_chunk_results(output_dir, pdf_path, chunks, keep_raw=False):
    main_markdown = output_dir / (clean_name(pdf_path.stem) + ".md")
    parent_images_dir = output_dir / "images"
    parent_images_dir.mkdir(exist_ok=True)
    merged_parts = []
    copied_images = []
    for chunk in chunks:
        label = chunk["label"]
        result = chunk.get("result") or {}
        markdown_path = Path(result.get("main_markdown", ""))
        if not markdown_path.is_file():
            raise ValidationError("Chunk %s has no Markdown to merge" % label)
        copied_images.extend(copy_chunk_images(markdown_path.parent, parent_images_dir, label))
        text = markdown_path.read_text(encoding="utf-8")
        text = rewrite_markdown_image_links(text, markdown_path.parent, label).strip()
        merged_parts.append(
            "<!-- MinerU chunk %s: pages %s-%s, task_id=%s -->\n\n%s\n" % (
                label,
                chunk.get("page_start"),
                chunk.get("page_end"),
                chunk.get("task_id"),
                text,
            )
        )
    main_markdown.write_text("\n\n".join(merged_parts).strip() + "\n", encoding="utf-8")
    result = {
        "main_markdown": str(main_markdown),
        "main_markdown_bytes": main_markdown.stat().st_size,
        "images_dir": str(parent_images_dir),
        "image_count": len(copied_images),
        "raw_dir": str(output_dir / "chunks"),
        "merged_chunk_count": len(chunks),
    }
    package_path = output_dir / "mineru_result.zip"
    result["result_package"] = str(package_path)
    result["package_source"] = "local_chunked"
    result = validate_result_artifacts(result)
    cleanup_raw_result(result, keep_raw)
    return result


def chunk_entry_base(index, page_start, page_end):
    return {
        "chunk_index": index,
        "label": chunk_label(page_start, page_end),
        "page_start": page_start,
        "page_end": page_end,
        "start_page_id": page_start - 1,
        "end_page_id": page_end - 1,
    }


def submit_chunk_attempt(session, base_url, pdf_path, args, output_dir, metadata_path, metadata, attempt):
    label = attempt["label"]
    chunk_dir = output_dir / "chunks" / label
    suffix = 2
    while chunk_dir.exists() and any(chunk_dir.iterdir()):
        label = attempt["label"] + "__retry_%02d" % suffix
        chunk_dir = output_dir / "chunks" / label
        suffix += 1
    chunk_dir.mkdir(parents=True, exist_ok=True)
    attempt["label"] = label
    attempt["output_dir"] = str(chunk_dir)
    attempt["metadata_path"] = str(chunk_dir / "task_metadata.json")

    chunk_metadata_path = Path(attempt["metadata_path"])
    chunk_metadata = initial_metadata(pdf_path, chunk_dir, args)
    chunk_metadata.update({
        "mode": "chunk",
        "parent_metadata_path": str(metadata_path),
        "chunk_index": attempt["chunk_index"],
        "chunk_label": attempt["label"],
        "page_start": attempt["page_start"],
        "page_end": attempt["page_end"],
        "start_page_id": attempt["start_page_id"],
        "end_page_id": attempt["end_page_id"],
        "retry_depth": attempt.get("retry_depth", 0),
        "retry_parent": attempt.get("retry_parent"),
    })
    chunk_metadata["request"].update({
        "start_page_id": attempt["start_page_id"],
        "end_page_id": attempt["end_page_id"],
    })
    atomic_write_json(chunk_metadata_path, chunk_metadata)

    submission = submit_task(
        session,
        base_url,
        pdf_path,
        args,
        start_page_id=attempt["start_page_id"],
        end_page_id=attempt["end_page_id"],
    )
    task_id = submission.get("task_id")
    if not task_id:
        raise ApiError("MinerU chunk submission did not return task_id", response_body=json.dumps(submission))
    attempt["task_id"] = task_id
    attempt["status"] = submission.get("status", "pending")
    update_metadata(
        chunk_metadata_path,
        chunk_metadata,
        task_id=task_id,
        submission=submission,
        status=attempt["status"],
    )
    append_status(chunk_metadata_path, chunk_metadata, submission)
    append_operation(
        chunk_metadata_path,
        chunk_metadata,
        "submit",
        task_id=task_id,
        wait_requested=not args.no_wait,
        submitted_status=attempt["status"],
        page_start=attempt["page_start"],
        page_end=attempt["page_end"],
        start_page_id=attempt["start_page_id"],
        end_page_id=attempt["end_page_id"],
        retry_depth=attempt.get("retry_depth", 0),
        retry_parent=attempt.get("retry_parent"),
    )
    append_operation(
        metadata_path,
        metadata,
        "submit_chunk",
        chunk_index=attempt["chunk_index"],
        task_id=task_id,
        wait_requested=not args.no_wait,
        submitted_status=attempt["status"],
        page_start=attempt["page_start"],
        page_end=attempt["page_end"],
        start_page_id=attempt["start_page_id"],
        end_page_id=attempt["end_page_id"],
        retry_depth=attempt.get("retry_depth", 0),
        retry_parent=attempt.get("retry_parent"),
    )
    return chunk_metadata_path, chunk_metadata


def wait_and_download_chunk(session, base_url, pdf_path, args, metadata_path, metadata, attempt):
    chunk_metadata_path = Path(attempt["metadata_path"])
    chunk_metadata = json.loads(chunk_metadata_path.read_text(encoding="utf-8"))
    final_status, timed_out = wait_for_task(
        session,
        base_url,
        attempt["task_id"],
        args.timeout_seconds,
        args.poll_interval,
        args.http_timeout,
        chunk_metadata_path,
        chunk_metadata,
    )
    if timed_out:
        attempt["status"] = "timeout_waiting"
        attempt["remote_status"] = final_status.get("status")
        update_metadata(chunk_metadata_path, chunk_metadata, status="timeout_waiting")
        return attempt
    if final_status.get("status") == "failed":
        attempt["status"] = "failed"
        attempt["error"] = final_status.get("error") or "unknown error"
        update_metadata(chunk_metadata_path, chunk_metadata, status="failed", error=attempt["error"])
        return attempt
    result = download_result(
        session,
        base_url,
        attempt["task_id"],
        Path(attempt["output_dir"]),
        attempt["label"],
        args.http_timeout,
        keep_raw=args.keep_raw,
    )
    attempt["status"] = "completed"
    attempt["result"] = result
    update_metadata(chunk_metadata_path, chunk_metadata, status="completed", result=result, completed_at=now_iso())
    append_operation(
        chunk_metadata_path,
        chunk_metadata,
        "download_result",
        task_id=attempt["task_id"],
        markdown=result.get("main_markdown"),
        result_package=result.get("result_package"),
    )
    append_operation(
        metadata_path,
        metadata,
        "download_chunk",
        chunk_index=attempt["chunk_index"],
        task_id=attempt["task_id"],
        markdown=result.get("main_markdown"),
        result_package=result.get("result_package"),
    )
    return attempt


def split_failed_attempt(attempt, next_index):
    page_start = attempt["page_start"]
    page_end = attempt["page_end"]
    if page_start >= page_end:
        return [], next_index
    midpoint = (page_start + page_end) // 2
    children = []
    for child_start, child_end in ((page_start, midpoint), (midpoint + 1, page_end)):
        child = chunk_entry_base(next_index, child_start, child_end)
        child["retry_depth"] = attempt.get("retry_depth", 0) + 1
        child["retry_parent"] = attempt.get("label")
        child["split_from_task_id"] = attempt.get("task_id")
        children.append(child)
        next_index += 1
    return children, next_index


def parse_chunked(pdf_path, args, page_count, page_count_warning=None):
    base_url = normalize_base_url(args.base_url)
    output_dir = create_unique_dir(args.output_root, pdf_path.stem)
    metadata_path = output_dir / "task_metadata.json"
    initial_ranges = list(iter_page_chunks(page_count, args.chunk_pages))
    metadata = initial_metadata(pdf_path, output_dir, args)
    metadata.update({
        "mode": "chunked",
        "page_count": page_count,
        "page_count_warning": page_count_warning,
        "chunk_pages": args.chunk_pages,
        "chunk_threshold_pages": args.chunk_threshold_pages,
        "initial_chunk_count": len(initial_ranges),
        "chunk_count": len(initial_ranges),
        "chunks": [],
        "completed_chunks": [],
    })
    atomic_write_json(metadata_path, metadata)
    session = build_session(args.token_env)
    attempts = []
    completed_chunks = []
    try:
        health = get_health(session, base_url, args.http_timeout)
        if health.get("status") != "healthy":
            raise ApiError("MinerU health endpoint is not healthy: %r" % health)
        update_metadata(metadata_path, metadata, health=health, status="submitting_chunks")

        queue = []
        next_index = 1
        for _index, page_start, page_end, _start_id, _end_id in initial_ranges:
            queue.append(chunk_entry_base(next_index, page_start, page_end))
            next_index += 1

        for attempt in queue:
            submit_chunk_attempt(session, base_url, pdf_path, args, output_dir, metadata_path, metadata, attempt)
            attempts.append(attempt)
            metadata["chunks"] = attempts
            update_metadata(
                metadata_path,
                metadata,
                status="chunks_submitted" if args.no_wait else "processing_chunks",
                chunks=attempts,
                chunk_count=len(attempts),
            )

        if args.no_wait:
            return {
                "source_pdf": str(pdf_path),
                "status": "chunks_submitted",
                "mode": "chunked",
                "page_count": page_count,
                "chunk_pages": args.chunk_pages,
                "chunk_count": len(attempts),
                "output_dir": str(output_dir),
                "metadata_path": str(metadata_path),
                "chunks": attempts,
                "message": "Chunk tasks submitted; query each task_id. Run a waiting parse for automatic merge.",
            }, 2

        update_metadata(metadata_path, metadata, status="processing_chunks")
        wait_queue = list(attempts)
        any_timeout = False
        hard_failed = []
        while wait_queue:
            attempt = wait_queue.pop(0)
            if not attempt.get("task_id"):
                submit_chunk_attempt(session, base_url, pdf_path, args, output_dir, metadata_path, metadata, attempt)
                attempts.append(attempt)
                update_metadata(metadata_path, metadata, chunks=attempts, chunk_count=len(attempts), status="processing_chunks")
            wait_and_download_chunk(session, base_url, pdf_path, args, metadata_path, metadata, attempt)
            if attempt["status"] == "completed":
                completed_chunks.append(attempt)
            elif attempt["status"] == "failed":
                children, next_index = split_failed_attempt(attempt, next_index)
                if children:
                    attempt["remote_status"] = "failed"
                    attempt["status"] = "split_retry"
                    attempt["retry_action"] = "split"
                    attempt["split_into"] = [child["label"] for child in children]
                    parent_chunk_metadata_path = Path(attempt["metadata_path"])
                    parent_chunk_metadata = json.loads(parent_chunk_metadata_path.read_text(encoding="utf-8"))
                    update_metadata(
                        parent_chunk_metadata_path,
                        parent_chunk_metadata,
                        status="split_retry",
                        remote_status="failed",
                        retry_action="split",
                        split_into=attempt["split_into"],
                    )
                    append_operation(
                        metadata_path,
                        metadata,
                        "split_failed_chunk",
                        chunk_index=attempt["chunk_index"],
                        task_id=attempt.get("task_id"),
                        page_start=attempt["page_start"],
                        page_end=attempt["page_end"],
                        child_ranges=["%s-%s" % (child["page_start"], child["page_end"]) for child in children],
                        error=attempt.get("error"),
                    )
                    wait_queue = children + wait_queue
                else:
                    hard_failed.append(attempt)
            elif attempt["status"] == "timeout_waiting":
                any_timeout = True
            metadata["chunks"] = attempts
            metadata["completed_chunks"] = completed_chunks
            update_metadata(
                metadata_path,
                metadata,
                chunks=attempts,
                completed_chunks=completed_chunks,
                chunk_count=len(attempts),
                completed_chunk_count=len(completed_chunks),
            )

        completed_chunks.sort(key=lambda item: (item["page_start"], item["page_end"], item.get("retry_depth", 0)))
        if hard_failed:
            update_metadata(metadata_path, metadata, status="failed", chunks=attempts, completed_chunks=completed_chunks)
            return {
                "source_pdf": str(pdf_path),
                "status": "failed",
                "mode": "chunked",
                "page_count": page_count,
                "chunk_count": len(attempts),
                "completed_chunk_count": len(completed_chunks),
                "output_dir": str(output_dir),
                "metadata_path": str(metadata_path),
                "chunks": attempts,
                "completed_chunks": completed_chunks,
                "error": {"type": "ChunkFailed", "message": "One or more chunks failed even after bisection"},
            }, 1
        if any_timeout:
            update_metadata(metadata_path, metadata, status="timeout_waiting", chunks=attempts, completed_chunks=completed_chunks)
            return {
                "source_pdf": str(pdf_path),
                "status": "timeout_waiting",
                "mode": "chunked",
                "page_count": page_count,
                "chunk_count": len(attempts),
                "completed_chunk_count": len(completed_chunks),
                "output_dir": str(output_dir),
                "metadata_path": str(metadata_path),
                "chunks": attempts,
                "completed_chunks": completed_chunks,
                "message": "At least one chunk is still running remotely; query chunk task_ids and merge after completion",
            }, 2

        merged = merge_chunk_results(output_dir, pdf_path, completed_chunks, keep_raw=args.keep_raw)
        update_metadata(
            metadata_path,
            metadata,
            status="completed",
            chunks=attempts,
            completed_chunks=completed_chunks,
            result=merged,
            completed_at=now_iso(),
            chunk_count=len(attempts),
            completed_chunk_count=len(completed_chunks),
        )
        append_operation(
            metadata_path,
            metadata,
            "merge_chunks",
            chunk_count=len(completed_chunks),
            markdown=merged.get("main_markdown"),
            result_package=merged.get("result_package"),
        )
        create_local_package(output_dir, Path(merged["result_package"]))
        merged["package_bytes"] = Path(merged["result_package"]).stat().st_size
        update_metadata(metadata_path, metadata, result=merged)
        payload = {
            "source_pdf": str(pdf_path),
            "status": "completed",
            "mode": "chunked",
            "page_count": page_count,
            "chunk_pages": args.chunk_pages,
            "initial_chunk_count": len(initial_ranges),
            "chunk_count": len(attempts),
            "completed_chunk_count": len(completed_chunks),
            "output_dir": str(output_dir),
            "metadata_path": str(metadata_path),
            "chunks": attempts,
            "completed_chunks": completed_chunks,
        }
        payload.update(merged)
        return payload, 0
    except Exception as exc:
        error = serialize_error(exc)
        update_metadata(metadata_path, metadata, status="error", error=error, chunks=attempts, completed_chunks=completed_chunks)
        return {
            "source_pdf": str(pdf_path),
            "status": "error",
            "mode": "chunked",
            "page_count": page_count,
            "output_dir": str(output_dir),
            "metadata_path": str(metadata_path),
            "chunks": attempts,
            "completed_chunks": completed_chunks,
            "error": error,
        }, 1
    finally:
        session.close()


def parse_one(pdf_path, args):
    page_count, page_count_warning = get_pdf_page_count(pdf_path)
    if should_chunk(args, page_count):
        return parse_chunked(pdf_path, args, page_count, page_count_warning=page_count_warning)

    base_url = normalize_base_url(args.base_url)
    output_dir = create_unique_dir(args.output_root, pdf_path.stem)
    metadata_path = output_dir / "task_metadata.json"
    metadata = initial_metadata(pdf_path, output_dir, args)
    metadata["mode"] = "single"
    metadata["page_count"] = page_count
    metadata["page_count_warning"] = page_count_warning
    atomic_write_json(metadata_path, metadata)
    session = build_session(args.token_env)

    try:
        health = get_health(session, base_url, args.http_timeout)
        if health.get("status") != "healthy":
            raise ApiError("MinerU health endpoint is not healthy: %r" % health)
        update_metadata(metadata_path, metadata, health=health, status="submitting")
        submission = submit_task(session, base_url, pdf_path, args)
        task_id = submission.get("task_id")
        if not task_id:
            raise ApiError("MinerU task submission did not return task_id", response_body=json.dumps(submission))
        update_metadata(
            metadata_path,
            metadata,
            task_id=task_id,
            submission=submission,
            status=submission.get("status", "pending"),
        )
        append_status(metadata_path, metadata, submission)
        append_operation(
            metadata_path,
            metadata,
            "submit",
            task_id=task_id,
            wait_requested=not args.no_wait,
            submitted_status=submission.get("status", "pending"),
        )

        if args.no_wait:
            return {
                "source_pdf": str(pdf_path),
                "status": metadata["status"],
                "mode": "single",
                "page_count": page_count,
                "task_id": task_id,
                "output_dir": str(output_dir),
                "metadata_path": str(metadata_path),
                "message": "Task submitted; use the status command to continue",
            }, 2

        final_status, timed_out = wait_for_task(
            session,
            base_url,
            task_id,
            args.timeout_seconds,
            args.poll_interval,
            args.http_timeout,
            metadata_path,
            metadata,
        )
        if timed_out:
            update_metadata(metadata_path, metadata, status="timeout_waiting")
            return {
                "source_pdf": str(pdf_path),
                "status": "timeout_waiting",
                "mode": "single",
                "page_count": page_count,
                "remote_status": final_status.get("status"),
                "task_id": task_id,
                "output_dir": str(output_dir),
                "metadata_path": str(metadata_path),
                "message": "Local wait timed out; the remote task was not cancelled",
            }, 2
        if final_status.get("status") == "failed":
            raise ApiError("MinerU task failed: %s" % (final_status.get("error") or "unknown error"))

        result = download_result(
            session,
            base_url,
            task_id,
            output_dir,
            pdf_path.stem,
            args.http_timeout,
            keep_raw=args.keep_raw,
        )
        update_metadata(metadata_path, metadata, status="completed", result=result, completed_at=now_iso())
        append_operation(
            metadata_path,
            metadata,
            "download_result",
            task_id=task_id,
            markdown=result.get("main_markdown"),
            result_package=result.get("result_package"),
        )
        result_payload = {
            "source_pdf": str(pdf_path),
            "status": "completed",
            "mode": "single",
            "page_count": page_count,
            "task_id": task_id,
            "output_dir": str(output_dir),
            "metadata_path": str(metadata_path),
        }
        result_payload.update(result)
        return result_payload, 0
    except Exception as exc:
        error = serialize_error(exc)
        update_metadata(metadata_path, metadata, status="error", error=error)
        return {
            "source_pdf": str(pdf_path),
            "status": "error",
            "mode": "single",
            "page_count": page_count,
            "task_id": metadata.get("task_id"),
            "output_dir": str(output_dir),
            "metadata_path": str(metadata_path),
            "error": error,
        }, 1
    finally:
        session.close()


def find_task_metadata(output_root, task_id):
    root = Path(output_root).expanduser()
    if not root.is_dir():
        return None
    for path in root.rglob("task_metadata.json"):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if payload.get("task_id") == task_id:
            return path, payload
    return None


def resume_task(args):
    base_url = normalize_base_url(args.base_url)
    session = build_session(args.token_env)
    located = find_task_metadata(args.output_root, args.task_id)
    metadata_path = None
    metadata = None
    try:
        status_payload = get_task_status(session, base_url, args.task_id, args.http_timeout)
        if located:
            metadata_path, metadata = located
            output_dir = metadata_path.parent
        else:
            names = status_payload.get("file_names") or ["resumed_task"]
            output_dir = create_unique_dir(args.output_root, names[0], prefix="resumed-" + timestamp_slug())
            metadata_path = output_dir / "task_metadata.json"
            metadata = {
                "schema_version": METADATA_SCHEMA_VERSION,
                "operation": "resume",
                "cli_command": cli_command_summary(args),
                "status": status_payload.get("status", "unknown"),
                "created_at": now_iso(),
                "updated_at": now_iso(),
                "source_pdf": None,
                "output_dir": str(output_dir),
                "base_url": base_url,
                "task_id": args.task_id,
                "request": {},
                "status_history": [],
                "operation_history": [],
                "result": {},
                "error": None,
            }
            atomic_write_json(metadata_path, metadata)
        append_status(metadata_path, metadata, status_payload)
        append_operation(
            metadata_path,
            metadata,
            "status_query",
            task_id=args.task_id,
            observed_status=status_payload.get("status", "unknown"),
            reused_existing_metadata=bool(located),
            wait_requested=bool(args.wait),
        )

        timed_out = False
        if args.wait and status_payload.get("status") not in TERMINAL_STATUSES:
            status_payload, timed_out = wait_for_task(
                session,
                base_url,
                args.task_id,
                args.timeout_seconds,
                args.poll_interval,
                args.http_timeout,
                metadata_path,
                metadata,
            )
        if timed_out:
            update_metadata(metadata_path, metadata, status="timeout_waiting")
            return {
                "status": "timeout_waiting",
                "remote_status": status_payload.get("status"),
                "task_id": args.task_id,
                "output_dir": str(output_dir),
                "metadata_path": str(metadata_path),
                "message": "Local wait timed out; the remote task was not cancelled",
            }, 2
        status = status_payload.get("status", "unknown")
        if status == "failed":
            error = {"type": "RemoteTaskFailed", "message": status_payload.get("error") or "unknown error"}
            update_metadata(metadata_path, metadata, status="failed", error=error)
            return {
                "status": "failed",
                "task_id": args.task_id,
                "output_dir": str(output_dir),
                "metadata_path": str(metadata_path),
                "error": error,
            }, 1
        if status != "completed" or not args.download:
            return {
                "status": status,
                "task_id": args.task_id,
                "output_dir": str(output_dir),
                "metadata_path": str(metadata_path),
                "remote": status_payload,
            }, 0 if status == "completed" else 2

        existing_result = metadata.get("result") or {}
        existing_markdown = existing_result.get("main_markdown")
        if existing_markdown and Path(existing_markdown).is_file():
            result = existing_result
            append_operation(
                metadata_path,
                metadata,
                "reuse_existing_result",
                task_id=args.task_id,
                markdown=existing_markdown,
            )
        else:
            names = status_payload.get("file_names") or ["mineru_result"]
            result = download_result(
                session,
                base_url,
                args.task_id,
                output_dir,
                names[0],
                args.http_timeout,
                keep_raw=getattr(args, "keep_raw", False),
            )
            update_metadata(metadata_path, metadata, status="completed", result=result, completed_at=now_iso())
            append_operation(
                metadata_path,
                metadata,
                "download_result",
                task_id=args.task_id,
                markdown=result.get("main_markdown"),
                result_package=result.get("result_package"),
            )
        payload = {
            "status": "completed",
            "task_id": args.task_id,
            "output_dir": str(output_dir),
            "metadata_path": str(metadata_path),
        }
        payload.update(result)
        return payload, 0
    except Exception as exc:
        error = serialize_error(exc)
        if metadata_path and metadata:
            update_metadata(metadata_path, metadata, status="error", error=error)
        return {"status": "error", "task_id": args.task_id, "error": error}, 1
    finally:
        session.close()


def add_service_arguments(parser):
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL)
    parser.add_argument("--output-root", default=DEFAULT_OUTPUT_ROOT)
    parser.add_argument("--token-env", help="Environment variable containing a Bearer token")
    parser.add_argument("--http-timeout", type=int, default=DEFAULT_HTTP_TIMEOUT)


def add_wait_arguments(parser):
    parser.add_argument("--timeout-seconds", type=int, default=DEFAULT_TIMEOUT_SECONDS)
    parser.add_argument("--poll-interval", type=float, default=DEFAULT_POLL_INTERVAL)


def add_boolean_toggle(parser, name, default, help_text):
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--" + name, dest=name.replace("-", "_"), action="store_true", help=help_text)
    group.add_argument("--no-" + name, dest=name.replace("-", "_"), action="store_false")
    parser.set_defaults(**{name.replace("-", "_"): default})


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command")
    subparsers.required = True

    health = subparsers.add_parser("health", help="Check the MinerU API")
    add_service_arguments(health)

    parse = subparsers.add_parser("parse", help="Submit one or more PDFs sequentially")
    parse.add_argument("inputs", nargs="+", help="PDF paths, directories, or glob patterns")
    add_service_arguments(parse)
    add_wait_arguments(parse)
    parse.add_argument("--no-wait", action="store_true", help="Return after task submission")
    parse.add_argument("--chunk-pages", type=int, default=DEFAULT_CHUNK_PAGES, help="Pages per automatic chunk for large PDFs")
    parse.add_argument("--chunk-threshold-pages", type=int, default=DEFAULT_CHUNK_THRESHOLD_PAGES, help="Auto-chunk PDFs with more than this many pages")
    parse.add_argument("--no-auto-chunk", dest="auto_chunk", action="store_false", help="Disable automatic chunking for large PDFs")
    parse.add_argument("--keep-raw", action="store_true", help="Keep extracted raw MinerU files for troubleshooting")
    parse.set_defaults(auto_chunk=True)
    parse.add_argument("--backend", default=DEFAULT_BACKEND)
    parse.add_argument("--parse-method", choices=("auto", "txt", "ocr"), default=DEFAULT_PARSE_METHOD)
    parse.add_argument("--effort", choices=("low", "medium", "high"), default=DEFAULT_EFFORT)
    parse.add_argument("--lang", default=DEFAULT_LANGUAGE)
    add_boolean_toggle(parse, "formula-enable", True, "Enable formula recognition")
    add_boolean_toggle(parse, "table-enable", True, "Enable table recognition")
    add_boolean_toggle(parse, "image-analysis", True, "Enable image analysis")

    status = subparsers.add_parser("status", help="Query or resume a MinerU task")
    status.add_argument("task_id")
    add_service_arguments(status)
    add_wait_arguments(status)
    status.add_argument("--wait", action="store_true", help="Wait until the task finishes or times out")
    status.add_argument("--keep-raw", action="store_true", help="Keep extracted raw MinerU files for troubleshooting")
    status.add_argument("--no-download", dest="download", action="store_false")
    status.set_defaults(download=True)

    return parser


def main(argv=None):
    global CURRENT_COMMAND
    parser = build_parser()
    args = parser.parse_args(argv)
    CURRENT_COMMAND = cli_command_summary(args)
    try:
        if args.command == "health":
            session = build_session(args.token_env)
            try:
                payload = {
                    "checked_at": now_iso(),
                    "base_url": normalize_base_url(args.base_url),
                    "health": get_health(session, normalize_base_url(args.base_url), args.http_timeout),
                }
                print(json.dumps(payload, ensure_ascii=False, indent=2))
                return 0 if payload["health"].get("status") == "healthy" else 1
            finally:
                session.close()

        if args.timeout_seconds < 0:
            raise ValidationError("timeout-seconds must be non-negative")
        if args.poll_interval <= 0:
            raise ValidationError("poll-interval must be greater than zero")
        if args.http_timeout <= 0:
            raise ValidationError("http-timeout must be greater than zero")
        if getattr(args, "chunk_pages", 1) <= 0:
            raise ValidationError("chunk-pages must be greater than zero")
        if getattr(args, "chunk_threshold_pages", 0) < 0:
            raise ValidationError("chunk-threshold-pages must be non-negative")

        if args.command == "status":
            payload, exit_code = resume_task(args)
            print(json.dumps(payload, ensure_ascii=False, indent=2))
            return exit_code

        pdf_paths, input_errors = resolve_inputs(args.inputs)
        if not pdf_paths and not input_errors:
            raise ValidationError("No PDF files matched the supplied inputs")
        results = list(input_errors)
        exit_codes = [1] * len(input_errors)
        for pdf_path in pdf_paths:
            result, exit_code = parse_one(pdf_path, args)
            results.append(result)
            exit_codes.append(exit_code)
        payload = {
            "checked_at": now_iso(),
            "base_url": normalize_base_url(args.base_url),
            "count": len(results),
            "results": results,
            "summary": {
                "completed": sum(1 for item in results if item.get("status") == "completed"),
                "pending": sum(1 for item in results if item.get("status") in ("pending", "processing", "timeout_waiting", "chunks_submitted")),
                "errors": sum(1 for item in results if item.get("status") in ("error", "failed")),
            },
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        if any(code == 1 for code in exit_codes):
            return 1
        if any(code == 2 for code in exit_codes):
            return 2
        return 0
    except Exception as exc:
        print(json.dumps({"checked_at": now_iso(), "error": serialize_error(exc)}, ensure_ascii=False, indent=2))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
