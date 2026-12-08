import asyncio
import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx
from pydantic import HttpUrl, SecretStr


class MinerUError(RuntimeError):
    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        submission_outcome_unknown: bool = False,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.submission_outcome_unknown = submission_outcome_unknown


@dataclass(frozen=True)
class MinerUTask:
    task_id: str
    status: str
    error: str | None = None


@dataclass(frozen=True)
class MinerUResult:
    body: bytes
    content_type: str


class MinerUClient:
    """MinerU 4.x V1 upload, parse-job and output-file protocol."""

    def __init__(
        self,
        base_url: HttpUrl,
        *,
        timeout_seconds: float,
        api_key: SecretStr | None = None,
        tier: str = "advanced",
        ocr_mode: str = "auto",
        transport: httpx.AsyncBaseTransport | None = None,
        retry_base_seconds: float = 0.5,
    ) -> None:
        self.client = httpx.AsyncClient(
            base_url=str(base_url).rstrip("/"),
            timeout=httpx.Timeout(timeout_seconds),
            transport=transport,
        )
        self.api_headers = (
            {"Authorization": f"Bearer {api_key.get_secret_value()}"}
            if api_key and api_key.get_secret_value()
            else {}
        )
        self.tier = tier
        self.ocr_mode = ocr_mode
        self.retry_base_seconds = retry_base_seconds

    async def _request(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        # Explicitly check every redirect: httpx retains Authorization across a
        # same-host HTTP -> HTTPS upgrade, whereas MinerU keys are same-origin only.
        target = self.client.base_url.join(url)
        supplied_headers = kwargs.pop("headers", {})
        for _ in range(11):
            headers = dict(supplied_headers)
            if self._same_origin(target):
                headers.update(self.api_headers)
            # 仅重试幂等 GET；查询失败不能触发重新创建解析作业。
            for attempt in range(3):
                try:
                    response = await self.client.request(method, target, headers=headers, **kwargs)
                except httpx.TransportError as exc:
                    if method == "GET" and attempt < 2:
                        await asyncio.sleep(self.retry_base_seconds * 2**attempt)
                        continue
                    # 已发送 create 但响应丢失时，无法判断远端是否已创建；禁止盲目重提。
                    unknown = (
                        method == "POST"
                        and target.path == "/v1/parse/jobs"
                        and not isinstance(
                            exc, (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout)
                        )
                    )
                    raise MinerUError(
                        f"MinerU request failed: {type(exc).__name__}",
                        submission_outcome_unknown=unknown,
                    ) from exc
                if (
                    method == "GET"
                    and response.status_code in {408, 429, 500, 502, 503, 504}
                    and attempt < 2
                ):
                    await response.aclose()
                    await asyncio.sleep(self.retry_base_seconds * 2**attempt)
                    continue
                break
            if response.is_error:
                raise MinerUError(
                    f"MinerU request returned HTTP {response.status_code}",
                    status_code=response.status_code,
                )
            if response.is_redirect and method == "GET":
                location = response.headers.get("location")
                if not location:
                    raise MinerUError("MinerU redirect has no location")
                target = target.join(location)
                continue
            if response.is_redirect:
                raise MinerUError("unexpected MinerU upload/API redirect")
            return response
        raise MinerUError("too many MinerU download redirects")

    def _same_origin(self, url: httpx.URL) -> bool:
        base = self.client.base_url
        return (url.scheme, url.host, url.port) == (base.scheme, base.host, base.port)

    async def _json(self, method: str, url: str, **kwargs: Any) -> dict[str, Any]:
        response = await self._request(method, url, **kwargs)
        try:
            payload = response.json()
        except ValueError as exc:
            raise MinerUError("MinerU returned invalid JSON") from exc
        if not isinstance(payload, dict):
            raise MinerUError("MinerU returned a non-object response")
        return payload

    @staticmethod
    def _id(payload: dict[str, Any], field: str) -> str:
        value = payload.get(field)
        if not isinstance(value, str) or not value.strip():
            raise MinerUError(f"MinerU response has no valid {field}")
        return value

    async def submit(self, source_path: Path, *, page_range: str = "all") -> MinerUTask:
        suffix = source_path.suffix.lower()
        if suffix == ".pdf":
            mime_type = "application/pdf"
        elif suffix == ".docx":
            mime_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        else:
            raise MinerUError(f"unsupported document type: {source_path.suffix}")
        body = await asyncio.to_thread(source_path.read_bytes)
        digest = hashlib.sha256(body).hexdigest()
        upload = await self._json(
            "POST",
            "/v1/uploads",
            json={
                "filename": source_path.name,
                "bytes": len(body),
                "mime_type": mime_type,
                "purpose": "parse",
                "sha256sum": digest,
            },
        )
        upload_id = self._id(upload, "id")
        if upload.get("status") == "pending":
            url = self._id(upload, "upload_url")
            if upload.get("upload_method") != "PUT":
                raise MinerUError("MinerU upload_method must be PUT")
            headers = upload.get("upload_headers") or {}
            if not isinstance(headers, dict) or not all(
                isinstance(k, str) and isinstance(v, str) for k, v in headers.items()
            ):
                raise MinerUError("MinerU upload_headers must be a string mapping")
            await self._request("PUT", url, content=body, headers=headers)
            upload = await self._json(
                "POST",
                f"/v1/uploads/{quote(upload_id, safe='')}/complete",
                json={"sha256sum": digest},
            )
        if upload.get("status") != "completed" or not isinstance(upload.get("file"), dict):
            raise MinerUError("MinerU upload did not complete with a file")
        file_id = self._id(upload["file"], "id")
        entry: dict[str, Any] = {"source": {"type": "file_id", "file_id": file_id}}
        if suffix == ".pdf":
            entry["page_range"] = page_range
        payload = await self._json(
            "POST",
            "/v1/parse/jobs",
            json={
                "files": [entry],
                "tier": self.tier,
                "ocr_mode": self.ocr_mode,
                "output_formats": ["zip"],
            },
        )
        return self._task(payload)

    async def _job(self, task_id: str) -> dict[str, Any]:
        payload = await self._json("GET", f"/v1/parse/jobs/{quote(task_id, safe='')}")
        if self._id(payload, "job_id") != task_id:
            raise MinerUError("MinerU returned a different job_id")
        self._task(payload)
        return payload

    @classmethod
    def _task(cls, payload: dict[str, Any]) -> MinerUTask:
        task_id = cls._id(payload, "job_id")
        status = payload.get("status")
        if not isinstance(status, str) or status not in {
            "queued",
            "running",
            "completed",
            "partial",
            "failed",
            "canceled",
        }:
            raise MinerUError("MinerU returned an invalid job status")
        files = payload.get("files")
        if not isinstance(files, list) or len(files) != 1 or not isinstance(files[0], dict):
            raise MinerUError("MinerU single-file job must contain one file result")
        error = files[0].get("error")
        message = error.get("message") if isinstance(error, dict) else None
        return MinerUTask(task_id=task_id, status=status, error=str(message) if message else None)

    async def get_task(self, task_id: str) -> MinerUTask:
        return self._task(await self._job(task_id))

    async def download_result(self, task_id: str) -> MinerUResult:
        payload = await self._job(task_id)
        file = payload["files"][0]
        if payload["status"] != "completed" or file.get("status") != "completed":
            raise MinerUError("MinerU job/file has not completed")
        outputs = file.get("output_files")
        zip_ref = outputs.get("zip") if isinstance(outputs, dict) else None
        if not isinstance(zip_ref, dict):
            raise MinerUError("MinerU result has no ZIP artifact")
        file_id = self._id(zip_ref, "file_id")
        response = await self._request("GET", f"/v1/files/{quote(file_id, safe='')}/content")
        if not response.content.startswith(b"PK"):
            raise MinerUError("MinerU ZIP artifact is not a ZIP file")
        return MinerUResult(body=response.content, content_type="application/zip")

    async def close(self) -> None:
        await self.client.aclose()
