import hashlib
import json
import os
import shutil
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, BinaryIO

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from datasheet_agent.normalization.artifacts import validate_artifacts


class UploadValidationError(ValueError):
    pass


class UploadLimitExceededError(UploadValidationError):
    """A PDF exceeds an upload byte or page limit."""


class ArtifactValidationError(ValueError):
    pass


@dataclass(frozen=True)
class StagedUpload:
    path: Path
    sha256: str
    size_bytes: int
    page_count: int


@dataclass(frozen=True)
class ArtifactPaths:
    markdown_path: Path
    artifact_path: Path
    middle_json_path: Path
    structured_content_path: Path
    images_path: Path


class DocumentStorage:
    def __init__(
        self,
        root: Path,
        *,
        max_upload_bytes: int,
        max_pages: int,
        max_archive_files: int = 20_000,
        max_archive_bytes: int = 4 * 1024 * 1024 * 1024,
    ) -> None:
        self.root = root
        self.max_upload_bytes = max_upload_bytes
        self.max_pages = max_pages
        self.max_archive_files = max_archive_files
        self.max_archive_bytes = max_archive_bytes

    def initialize(self) -> None:
        (self.root / "objects").mkdir(parents=True, exist_ok=True)
        (self.root / "tmp").mkdir(parents=True, exist_ok=True)

    def stage_pdf(self, stream: BinaryIO) -> StagedUpload:
        self.initialize()
        digest = hashlib.sha256()
        size = 0
        descriptor, raw_path = tempfile.mkstemp(
            prefix="upload-", suffix=".pdf", dir=self.root / "tmp"
        )
        staged_path = Path(raw_path)
        try:
            with os.fdopen(descriptor, "wb") as target:
                while chunk := stream.read(1024 * 1024):
                    size += len(chunk)
                    if size > self.max_upload_bytes:
                        raise UploadLimitExceededError(
                            f"PDF exceeds the {self.max_upload_bytes}-byte upload limit"
                        )
                    digest.update(chunk)
                    target.write(chunk)
            if size == 0:
                raise UploadValidationError("uploaded PDF is empty")
            with staged_path.open("rb") as staged_stream:
                signature = staged_stream.read(5)
            if signature != b"%PDF-":
                raise UploadValidationError("file signature is not PDF")
            reader = PdfReader(staged_path)
            if reader.is_encrypted:
                raise UploadValidationError("encrypted PDFs are not supported")
            page_count = len(reader.pages)
            if page_count == 0:
                raise UploadValidationError("PDF contains no pages")
            if page_count > self.max_pages:
                raise UploadLimitExceededError(
                    f"PDF has {page_count} pages; limit is {self.max_pages}"
                )
            return StagedUpload(staged_path, digest.hexdigest(), size, page_count)
        except PdfReadError as exc:
            staged_path.unlink(missing_ok=True)
            raise UploadValidationError("invalid PDF structure") from exc
        except Exception:
            staged_path.unlink(missing_ok=True)
            raise

    def discard_staged(self, staged: StagedUpload) -> None:
        staged.path.unlink(missing_ok=True)

    def commit_source(self, staged: StagedUpload) -> Path:
        source_path = self.document_dir(staged.sha256) / "source.pdf"
        source_path.parent.mkdir(parents=True, exist_ok=True)
        if source_path.exists():
            self.discard_staged(staged)
        else:
            os.replace(staged.path, source_path)
        return source_path

    def document_dir(self, sha256: str) -> Path:
        return self.root / "objects" / sha256[:2] / sha256

    def materialize_result(self, sha256: str, body: bytes, content_type: str) -> ArtifactPaths:
        if "zip" in content_type.lower() or body.startswith(b"PK"):
            return self._materialize_zip(sha256, body)
        raise ArtifactValidationError("MinerU result must be a ZIP archive")

    def _materialize_zip(self, sha256: str, body: bytes) -> ArtifactPaths:
        document_dir = self.document_dir(sha256)
        artifact_path = document_dir / "mineru-result.zip"
        self._atomic_write(artifact_path, body)
        output_dir = document_dir / "parsed"
        images_path = output_dir / "images"
        images_path.mkdir(parents=True, exist_ok=True)

        with zipfile.ZipFile(artifact_path) as archive:
            files = [info for info in archive.infolist() if not info.is_dir()]
            self._validate_archive(files)
            markdown = self._largest(
                files, lambda item: PurePosixPath(item.filename).name == "markdown.md"
            )
            middle = self._largest(
                files, lambda item: PurePosixPath(item.filename).name == "middle_json.json"
            )
            structured_content = self._largest(
                files, lambda item: PurePosixPath(item.filename).name == "structured_content.json"
            )
            if not markdown or not middle or not structured_content:
                raise ArtifactValidationError(
                    "MinerU archive must contain markdown.md, middle_json.json "
                    "and structured_content.json"
                )

            markdown_path = output_dir / "markdown.md"
            middle_path = output_dir / "middle_json.json"
            structured_content_path = output_dir / "structured_content.json"
            self._copy_member(archive, markdown, markdown_path)
            self._copy_member(archive, middle, middle_path)
            self._copy_member(archive, structured_content, structured_content_path)

            for info in files:
                path = PurePosixPath(info.filename)
                if "images" not in {part.lower() for part in path.parts}:
                    continue
                relative_name = Path(
                    *path.parts[
                        path.parts.index(
                            next(part for part in path.parts if part.lower() == "images")
                        )
                        + 1 :
                    ]
                )
                if not relative_name.parts:
                    continue
                self._copy_member(archive, info, images_path / relative_name)

        self._validate_materialized(markdown_path, middle_path, structured_content_path)
        return ArtifactPaths(
            markdown_path, artifact_path, middle_path, structured_content_path, images_path
        )

    def _validate_archive(self, files: list[zipfile.ZipInfo]) -> None:
        if len(files) > self.max_archive_files:
            raise ArtifactValidationError("MinerU archive contains too many files")
        if sum(info.file_size for info in files) > self.max_archive_bytes:
            raise ArtifactValidationError("MinerU archive exceeds the extraction limit")
        for info in files:
            path = PurePosixPath(info.filename)
            if path.is_absolute() or ".." in path.parts:
                raise ArtifactValidationError(f"unsafe path in MinerU archive: {info.filename}")
            if (info.external_attr >> 16) & 0o170000 == 0o120000:
                raise ArtifactValidationError(f"symlink in MinerU archive: {info.filename}")

    @staticmethod
    def _largest(files: list[zipfile.ZipInfo], predicate: Any) -> zipfile.ZipInfo | None:
        matches = [info for info in files if predicate(info)]
        return max(matches, key=lambda item: item.file_size) if matches else None

    @staticmethod
    def _copy_member(archive: zipfile.ZipFile, info: zipfile.ZipInfo, target: Path) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        with archive.open(info) as source, target.open("wb") as destination:
            shutil.copyfileobj(source, destination)

    @staticmethod
    def _validate_materialized(markdown: Path, middle: Path, structured_content: Path) -> None:
        if not markdown.exists() or not markdown.read_text(encoding="utf-8").strip():
            raise ArtifactValidationError("materialized Markdown is empty")
        payloads = []
        for path in (middle, structured_content):
            try:
                payloads.append(json.loads(path.read_text(encoding="utf-8")))
            except (OSError, json.JSONDecodeError) as exc:
                raise ArtifactValidationError(f"invalid structured artifact: {path.name}") from exc

        try:
            validate_artifacts(*payloads)
        except ValueError as exc:
            raise ArtifactValidationError(str(exc)) from exc

    @staticmethod
    def _atomic_write(path: Path, data: bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_bytes(data)
        os.replace(temporary, path)
