"""Discover SRM datasheets and submit a selected PDF to the existing ingestion pipeline.

Callers supply request-scoped credentials and dependencies. Results contain no
download URLs and do not wait for parsing; transport adapters own serialization.
"""

import io
from dataclasses import asdict, dataclass, replace
from typing import BinaryIO, NoReturn, Protocol

from pydantic import BaseModel, ConfigDict, Field

from datasheet_agent.adapters.srm import (
    SRMAttachment,
    SRMAuth,
    SRMDownload,
    SRMDownloadTooLargeError,
    SRMError,
)
from datasheet_agent.domain import Document, SRMSource
from datasheet_agent.domain.srm import merge_srm_sources
from datasheet_agent.errors import AppError, ErrorCode
from datasheet_agent.ingestion.repository import IngestionJob
from datasheet_agent.ingestion.storage import UploadLimitExceededError, UploadValidationError


class SRMGateway(Protocol):
    async def query_documents(
        self, material_codes: list[str], auth: SRMAuth
    ) -> list[SRMAttachment]: ...

    async def download(
        self, attachment: SRMAttachment, auth: SRMAuth, *, max_bytes: int
    ) -> SRMDownload: ...


class IngestionGateway(Protocol):
    async def ingest_pdf(
        self,
        source_name: str,
        content_type: str | None,
        stream: BinaryIO,
        *,
        component_code: str | None = None,
        srm_sources: list[SRMSource] | None = None,
        force_reparse: bool = False,
    ) -> tuple[Document, bool]: ...

    async def get_job(self, document_id: str) -> IngestionJob | None: ...


class CandidateModelSource(BaseModel):
    """供展示的厂家与完整型号配对，不携带下载地址或SRM认证信息。"""

    model_config = ConfigDict(extra="forbid")
    brand_name: str = ""
    brand_style: str = ""


class CandidateDocument(BaseModel):
    model_config = ConfigDict(extra="forbid")

    material_code: str
    item_uuid: str
    brand_style: str
    brand_name: str = ""
    model_sources: list[CandidateModelSource] = Field(default_factory=list)
    item_name: str
    file_name: str
    file_type: str
    file_size: int = Field(ge=0)
    ingestible: bool


@dataclass(frozen=True)
class DatasheetIntakeResult:
    document: Document
    reused: bool
    job: IngestionJob | None


def _raise_srm_error(exc: SRMError) -> NoReturn:
    if isinstance(exc, SRMDownloadTooLargeError):
        raise AppError(code=ErrorCode.PAYLOAD_TOO_LARGE, message=str(exc), status_code=413) from exc
    if exc.status_code in {401, 403}:
        raise AppError(
            code=ErrorCode.UNAUTHORIZED,
            message="SRM authentication or authorization failed",
            status_code=exc.status_code,
        ) from exc
    raise AppError(
        code=ErrorCode.DEPENDENCY_UNAVAILABLE, message=str(exc), status_code=502
    ) from exc


async def _query(component_code: str, client: SRMGateway, auth: SRMAuth) -> list[SRMAttachment]:
    try:
        attachments = await client.query_documents([component_code], auth)
    except SRMError as exc:
        _raise_srm_error(exc)
    return _dedupe_attachments(attachments)


def _dedupe_attachments(attachments: list[SRMAttachment]) -> list[SRMAttachment]:
    """Collapse SRM records that repeat the same item attachment.

    SRM may return one attachment for multiple suppliers (identical item_uuid,
    file_name and file_url). Keep one candidate and merge its source records
    so duplicates do not trigger ambiguity or discard supplier metadata.
    """
    seen: dict[tuple[str, str, str], int] = {}
    unique: list[SRMAttachment] = []
    for item in attachments:
        key = (item.item_uuid, item.file_name, item.file_url)
        if key not in seen:
            seen[key] = len(unique)
            unique.append(item)
        else:
            index = seen[key]
            unique[index] = replace(
                unique[index],
                srm_sources=merge_srm_sources(unique[index].srm_sources, item.srm_sources),
            )
    return unique


async def resolve_datasheet(
    component_code: str, *, client: SRMGateway, auth: SRMAuth
) -> list[CandidateDocument]:
    attachments = await _query(component_code, client, auth)
    candidates = []
    for attachment in attachments:
        values = asdict(attachment)
        values.pop("file_url")
        values.pop("srm_sources")
        identities = dict.fromkeys(
            (source.brand_name.strip(), (source.brand_style or attachment.brand_style).strip())
            for source in attachment.srm_sources
        )
        if not identities:
            identities[("", attachment.brand_style)] = None
        values["model_sources"] = [
            CandidateModelSource(brand_name=brand, brand_style=model) for brand, model in identities
        ]
        values["brand_name"] = next(
            (brand for brand, model in identities if model == attachment.brand_style and brand), ""
        )
        candidates.append(CandidateDocument(**values, ingestible=attachment.file_type == "PDF"))
    return candidates


async def ingest_datasheet(
    component_code: str,
    *,
    file_name: str | None = None,
    client: SRMGateway,
    ingestion: IngestionGateway,
    auth: SRMAuth,
    max_bytes: int,
    force_reparse: bool = False,
) -> DatasheetIntakeResult:
    attachments = await _query(component_code, client, auth)
    candidates = [
        item
        for item in attachments
        if item.file_type == "PDF" and (file_name is None or item.file_name == file_name)
    ]
    if not candidates:
        raise AppError(
            code=ErrorCode.NOT_FOUND,
            message="no matching PDF datasheet was found in SRM",
            status_code=404,
            details={"component_code": component_code, "file_name": file_name},
        )
    if len(candidates) > 1:
        raise AppError(
            code=ErrorCode.CONFLICT,
            message="multiple PDF datasheets matched; file_name is required",
            status_code=409,
            details={"file_names": [item.file_name for item in candidates]},
        )

    try:
        downloaded = await client.download(candidates[0], auth, max_bytes=max_bytes)
        with io.BytesIO(downloaded.body) as stream:
            document, reused = await ingestion.ingest_pdf(
                downloaded.file_name,
                "application/pdf",
                stream,
                component_code=component_code,
                srm_sources=candidates[0].srm_sources,
                force_reparse=force_reparse,
            )
    except SRMError as exc:
        _raise_srm_error(exc)
    except UploadValidationError as exc:
        too_large = isinstance(exc, UploadLimitExceededError)
        raise AppError(
            code=ErrorCode.PAYLOAD_TOO_LARGE if too_large else ErrorCode.INVALID_REQUEST,
            message=str(exc),
            status_code=413 if too_large else 422,
        ) from exc

    job = await ingestion.get_job(document.document_id)
    return DatasheetIntakeResult(document=document, reused=reused, job=job)
