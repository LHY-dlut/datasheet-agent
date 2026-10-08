import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

import httpx
from pydantic import HttpUrl

logger = logging.getLogger(__name__)

_SPEC_EXTENSIONS = {".pdf": "PDF", ".docx": "DOCX", ".doc": "DOC"}


class SRMError(RuntimeError):
    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class SRMDownloadTooLargeError(SRMError):
    """The downloaded datasheet exceeds the caller's byte limit."""


@dataclass(frozen=True)
class SRMAuth:
    employee_number: str
    token: str
    app_code: str = ""


@dataclass(frozen=True)
class SRMAttachment:
    material_code: str
    item_uuid: str
    brand_style: str
    item_name: str
    file_name: str
    file_url: str
    file_type: str
    file_size: int = 0


@dataclass(frozen=True)
class SRMDownload:
    file_name: str
    content_type: str
    body: bytes


class SRMClient:
    def __init__(
        self,
        material_split_url: HttpUrl,
        signature_url: HttpUrl,
        *,
        tenant_id: str,
        timeout_seconds: float,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.material_split_url = str(material_split_url)
        self.signature_url = str(signature_url)
        self.tenant_id = tenant_id
        self.client = httpx.AsyncClient(
            timeout=httpx.Timeout(timeout_seconds),
            follow_redirects=True,
            transport=transport,
        )

    async def query_documents(
        self, material_codes: list[str], auth: SRMAuth
    ) -> list[SRMAttachment]:
        request_body: dict[str, Any] = {
            "itemNo": ",".join(material_codes),
            "extraFields": ["specpdfFileName", "specwordFileName"],
            "pageNo": 1,
            "pageSize": 100,
        }
        headers = self._auth_headers(auth)
        headers.update(
            await self._signed_headers("POST", self.material_split_url, auth, request_body)
        )
        headers.update({"Content-Type": "application/json", "X-Isrm-TenantId": self.tenant_id})

        response = await self._request(
            "query SRM documents",
            "POST",
            self.material_split_url,
            json=request_body,
            headers=headers,
        )
        payload = self._json_object(response, "query SRM documents")
        code = payload.get("code", {})
        code_value = code.get("code") if isinstance(code, dict) else code
        if str(code_value) != "0000":
            message = code.get("msg") if isinstance(code, dict) else None
            raise SRMError(f"SRM query failed: {message or 'unknown response code'}")

        business_object = payload.get("bo")
        items = business_object.get("list", []) if isinstance(business_object, dict) else []
        if not isinstance(items, list):
            raise SRMError("SRM query returned an invalid item list")

        attachments: list[SRMAttachment] = []
        for item in items:
            if not isinstance(item, dict) or item.get("status") == "QX":
                continue
            metadata = {
                "material_code": str(item.get("itemNo") or ""),
                "item_uuid": str(item.get("itemUuid") or ""),
                "brand_style": str(item.get("brandStyle") or ""),
                "item_name": str(item.get("itemName") or ""),
            }
            attachment = self._attachment(item.get("specpdfFile"), metadata)
            if attachment is None:
                attachment = self._attachment(item.get("specwordFile"), metadata)
            if attachment is not None:
                attachments.append(attachment)

        order = {"PDF": 0, "DOCX": 1, "DOC": 2}
        attachments.sort(key=lambda item: (item.material_code, order.get(item.file_type, 99)))
        return keep_latest_specs(attachments)

    async def download(
        self, attachment: SRMAttachment, auth: SRMAuth, *, max_bytes: int
    ) -> SRMDownload:
        headers = self._auth_headers(auth)
        try:
            async with self.client.stream("GET", attachment.file_url, headers=headers) as response:
                if response.is_error:
                    raise SRMError(
                        f"download SRM document returned HTTP {response.status_code}",
                        status_code=response.status_code,
                    )
                content_length = response.headers.get("content-length")
                if content_length and int(content_length) > max_bytes:
                    raise SRMDownloadTooLargeError(
                        f"SRM document exceeds the {max_bytes}-byte download limit"
                    )
                chunks: list[bytes] = []
                size = 0
                async for chunk in response.aiter_bytes():
                    size += len(chunk)
                    if size > max_bytes:
                        raise SRMDownloadTooLargeError(
                            f"SRM document exceeds the {max_bytes}-byte download limit"
                        )
                    chunks.append(chunk)
                body = b"".join(chunks)
                if not body:
                    raise SRMError("SRM document download is empty")
                return SRMDownload(
                    file_name=attachment.file_name,
                    content_type=response.headers.get("content-type", "application/octet-stream")
                    .split(";", 1)[0]
                    .strip(),
                    body=body,
                )
        except (httpx.HTTPError, ValueError) as exc:
            raise SRMError(f"download SRM document failed: {type(exc).__name__}") from exc

    async def close(self) -> None:
        await self.client.aclose()

    async def _signed_headers(
        self,
        method: str,
        url: str,
        auth: SRMAuth,
        body: dict[str, Any] | None = None,
    ) -> dict[str, str]:
        timestamp = str(int(time.time() * 1000))
        payload: dict[str, Any] = {
            "method": method,
            "path": urlparse(url).path or "/",
            "timestamp": timestamp,
        }
        if body is not None:
            payload["body"] = body
        headers = {
            "X-Emp-No": auth.employee_number,
            "X-Auth-Value": auth.token,
            "X-Isrm-TenantId": self.tenant_id,
            "Content-Type": "application/json",
        }
        response = await self._request(
            "generate SRM signature", "POST", self.signature_url, json=payload, headers=headers
        )
        result = self._json_value(response, "generate SRM signature")
        signature = self._extract_signature(result)
        if signature is None:
            raise SRMError("SRM signature response contains no signature")
        return {"X-Auth-Timestamp": timestamp, "X-Auth-Signature": signature}

    async def _request(
        self, operation: str, method: str, url: str, **kwargs: Any
    ) -> httpx.Response:
        try:
            response = await self.client.request(method, url, **kwargs)
        except httpx.HTTPError as exc:
            raise SRMError(f"{operation} failed: {type(exc).__name__}") from exc
        if response.is_error:
            raise SRMError(
                f"{operation} returned HTTP {response.status_code}",
                status_code=response.status_code,
            )
        return response

    def _auth_headers(self, auth: SRMAuth) -> dict[str, str]:
        headers = {"X-Emp-No": auth.employee_number, "X-Auth-Value": auth.token}
        if auth.app_code:
            headers["appCode"] = auth.app_code
        return headers

    @staticmethod
    def _attachment(raw_url: Any, metadata: dict[str, str]) -> SRMAttachment | None:
        if not isinstance(raw_url, str) or not raw_url:
            return None
        parsed = urlparse(raw_url)
        file_name = Path(unquote(parsed.path)).name if parsed.path else ""
        file_type = _SPEC_EXTENSIONS.get(Path(file_name).suffix.lower())
        if not file_name or file_type is None:
            return None
        return SRMAttachment(
            material_code=metadata["material_code"],
            item_uuid=metadata["item_uuid"],
            brand_style=metadata["brand_style"],
            item_name=metadata["item_name"],
            file_name=file_name,
            file_url=raw_url,
            file_type=file_type,
        )

    @staticmethod
    def _json_value(response: httpx.Response, operation: str) -> Any:
        try:
            return response.json()
        except ValueError as exc:
            raise SRMError(f"{operation} returned invalid JSON") from exc

    @classmethod
    def _json_object(cls, response: httpx.Response, operation: str) -> dict[str, Any]:
        payload = cls._json_value(response, operation)
        if not isinstance(payload, dict):
            raise SRMError(f"{operation} returned a non-object response")
        return payload

    @staticmethod
    def _extract_signature(payload: Any) -> str | None:
        if isinstance(payload, str) and payload:
            return payload
        if not isinstance(payload, dict):
            return None
        for key in ("data", "signature", "result", "bo"):
            value = payload.get(key)
            if isinstance(value, str) and value:
                return value
        return next(
            (value for value in payload.values() if isinstance(value, str) and len(value) > 10),
            None,
        )


def keep_latest_specs(attachments: list[SRMAttachment]) -> list[SRMAttachment]:
    """For each material and alphabetic prefix, retain the newest numeric revision."""
    grouped: dict[tuple[str, str], list[tuple[int, str]]] = {}
    for index, attachment in enumerate(attachments):
        stem = Path(attachment.file_name).stem
        prefix_length = 0
        while prefix_length < len(stem) and stem[prefix_length].isalpha():
            prefix_length += 1
        if prefix_length < 3:
            continue
        suffix = stem[prefix_length:]
        grouped.setdefault((attachment.material_code, stem[:prefix_length].lower()), []).append(
            (index, suffix)
        )

    dropped: set[int] = set()
    for revisions in grouped.values():
        if len(revisions) < 2 or any(not suffix.isdigit() for _, suffix in revisions):
            continue
        latest_index, _ = max(revisions, key=lambda pair: pair[1])
        dropped.update(index for index, _ in revisions if index != latest_index)
    return [attachment for index, attachment in enumerate(attachments) if index not in dropped]
