from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
from pydantic import HttpUrl, SecretStr


class MinerUError(RuntimeError):
    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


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
    def __init__(
        self,
        base_url: HttpUrl,
        *,
        timeout_seconds: float,
        api_key: SecretStr | None = None,
        backend: str = "hybrid-engine",
        parse_method: str = "auto",
        effort: str = "medium",
        language: str = "ch",
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        headers = {}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key.get_secret_value()}"
        self.client = httpx.AsyncClient(
            base_url=str(base_url).rstrip("/"),
            timeout=httpx.Timeout(timeout_seconds),
            headers=headers,
            transport=transport,
        )
        self.backend = backend
        self.parse_method = parse_method
        self.effort = effort
        self.language = language

    async def submit(self, pdf_path: Path) -> MinerUTask:
        data = {
            "lang_list": self.language,
            "backend": self.backend,
            "parse_method": self.parse_method,
            "effort": self.effort,
            "formula_enable": "true",
            "table_enable": "true",
            "image_analysis": "true",
            "return_md": "true",
            "return_middle_json": "true",
            "return_content_list": "true",
            "return_images": "true",
            "response_format_zip": "true",
            "return_original_file": "false",
        }
        try:
            with pdf_path.open("rb") as stream:
                response = await self.client.post(
                    "/tasks",
                    data=data,
                    files={"files": (pdf_path.name, stream, "application/pdf")},
                )
        except httpx.HTTPError as exc:
            raise MinerUError(f"submit MinerU task failed: {type(exc).__name__}") from exc
        payload = self._json_response(response, "submit MinerU task")
        task_id = payload.get("task_id")
        if not isinstance(task_id, str) or not task_id:
            raise MinerUError("MinerU submission response has no task_id")
        status = payload.get("status", "pending")
        return MinerUTask(task_id=task_id, status=str(status))

    async def get_task(self, task_id: str) -> MinerUTask:
        try:
            response = await self.client.get(f"/tasks/{task_id}")
        except httpx.HTTPError as exc:
            raise MinerUError(f"query MinerU task failed: {type(exc).__name__}") from exc
        payload = self._json_response(response, "query MinerU task")
        status = payload.get("status")
        if not isinstance(status, str):
            raise MinerUError("MinerU task response has no status")
        error = payload.get("error")
        return MinerUTask(task_id=task_id, status=status, error=str(error) if error else None)

    async def download_result(self, task_id: str) -> MinerUResult:
        try:
            response = await self.client.get(f"/tasks/{task_id}/result")
        except httpx.HTTPError as exc:
            raise MinerUError(f"download MinerU result failed: {type(exc).__name__}") from exc
        if response.is_error:
            raise MinerUError(
                f"download MinerU result returned HTTP {response.status_code}",
                status_code=response.status_code,
            )
        return MinerUResult(
            body=response.content,
            content_type=response.headers.get("content-type", "application/octet-stream"),
        )

    async def close(self) -> None:
        await self.client.aclose()

    @staticmethod
    def _json_response(response: httpx.Response, operation: str) -> dict[str, Any]:
        if response.is_error:
            raise MinerUError(
                f"{operation} returned HTTP {response.status_code}",
                status_code=response.status_code,
            )
        try:
            payload = response.json()
        except ValueError as exc:
            raise MinerUError(f"{operation} returned invalid JSON") from exc
        if not isinstance(payload, dict):
            raise MinerUError(f"{operation} returned a non-object response")
        return payload
