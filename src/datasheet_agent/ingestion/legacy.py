import argparse
import hashlib
import json
import mimetypes
import re
import subprocess
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from pypdf import PdfReader
from pypdf.errors import PyPdfError

from datasheet_agent.config import get_settings
from datasheet_agent.database import Database
from datasheet_agent.domain import Document, DocumentStatus
from datasheet_agent.ingestion.repository import DocumentRepository


def hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def docx_page_count(path: Path) -> int | None:
    try:
        with zipfile.ZipFile(path) as archive:
            root = ET.fromstring(archive.read("docProps/app.xml"))
    except (KeyError, OSError, ET.ParseError, zipfile.BadZipFile):
        return None
    pages = root.find(
        "{http://schemas.openxmlformats.org/officeDocument/2006/extended-properties}Pages"
    )
    return int(pages.text) if pages is not None and pages.text and pages.text.isdigit() else None


def pdf_page_count(path: Path) -> int | None:
    try:
        output = subprocess.check_output(
            ["pdfinfo", str(path)], text=True, stderr=subprocess.STDOUT, errors="replace"
        )
    except (OSError, subprocess.CalledProcessError):
        try:
            reader = PdfReader(path)
            if reader.is_encrypted:
                result = reader.decrypt("")
                if not result or result < 1:
                    return None
            return len(reader.pages)
        except (OSError, PyPdfError):
            return None
    else:
        match = re.search(r"^Pages:\s+(\d+)\s*$", output, flags=re.MULTILINE)
        return int(match.group(1)) if match else None


def _structured_artifacts(parse_dir: Path) -> tuple[Path | None, Path | None]:
    """返回 (middle_json, structured_content) 路径；缺失或格式不对则返回 (None, None)。"""
    middle = parse_dir / "middle_json.json"
    structured = parse_dir / "structured_content.json"
    if not (middle.is_file() and structured.is_file()):
        return None, None
    try:
        payload = json.loads(structured.read_text(encoding="utf-8"))
        if not isinstance(payload, dict) or not isinstance(payload.get("pages"), list):
            return None, None
    except (OSError, json.JSONDecodeError):
        return None, None
    return middle.resolve(), structured.resolve()


def import_legacy(
    dataset_root: Path, repository: DocumentRepository, *, ignore_structured: bool = False
) -> tuple[int, int]:
    repository.initialize()
    imported = 0
    reused = 0
    for directory in sorted(path for path in dataset_root.iterdir() if path.is_dir()):
        markdown_files = sorted((directory / "parse").glob("*.md"))
        if not markdown_files:
            continue
        source_files = sorted(
            path
            for path in directory.iterdir()
            if path.is_file() and path.suffix.lower() in {".pdf", ".docx"}
        )
        source_path = source_files[0] if source_files else markdown_files[0]
        source_type = mimetypes.guess_type(source_path.name)[0] or "application/octet-stream"
        if source_path.suffix.lower() == ".docx":
            source_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        middle_json_path, structured_content_path = (
            (None, None)
            if ignore_structured
            else _structured_artifacts(markdown_files[0].parent)
        )
        page_count = None
        if source_path.suffix.lower() == ".pdf":
            page_count = pdf_page_count(source_path)
        elif source_path.suffix.lower() == ".docx":
            page_count = docx_page_count(source_path)
        now = datetime.now(timezone.utc)
        document = Document(
            document_id=f"legacy:{directory.name}",
            sha256=hash_file(source_path),
            source_name=source_path.name,
            source_path=source_path.resolve(),
            source_type=source_type,
            page_count=page_count,
            status=DocumentStatus.LEGACY,
            markdown_path=markdown_files[0].resolve(),
            middle_json_path=middle_json_path,
            structured_content_path=structured_content_path,
            is_legacy=True,
            created_at=now,
            updated_at=now,
        )
        existing = repository.get_document(document.document_id)
        if existing is not None:
            canonical = repository.get_by_sha256(document.sha256)
            is_alias = canonical is not None and canonical.document_id != document.document_id
            if existing.is_legacy and not is_alias:
                repository.update_document(
                    document.document_id,
                    source_name=document.source_name,
                    source_path=document.source_path,
                    source_type=document.source_type,
                    page_count=document.page_count,
                    status=DocumentStatus.LEGACY,
                    markdown_path=document.markdown_path,
                    middle_json_path=document.middle_json_path,
                    structured_content_path=document.structured_content_path,
                    is_legacy=True,
                )
            reused += 1
        else:
            stored, created = repository.create_document(document)
            if not created and stored.document_id != document.document_id:
                alias_created = repository.create_alias(document.document_id, stored.document_id)
                imported += int(alias_created)
                reused += int(not alias_created)
            else:
                imported += int(created)
                reused += int(not created)
    return imported, reused


def run() -> None:
    parser = argparse.ArgumentParser(
        description="Register existing parsed datasheets in PostgreSQL"
    )
    parser.add_argument(
        "--dataset-root", type=Path, default=Path("dataset/datasheets"), help="Datasheet root"
    )
    parser.add_argument(
        "--ignore-structured",
        action="store_true",
        help="忽略 middle_json/structured_content，强制走 legacy markdown 分支",
    )
    args = parser.parse_args()
    settings = get_settings()
    database = Database.from_settings(settings)
    try:
        database.open()
        imported, reused = import_legacy(
            args.dataset_root,
            DocumentRepository(database),
            ignore_structured=args.ignore_structured,
        )
    finally:
        database.close()
    print(f"legacy import complete: imported={imported}, reused={reused}")
