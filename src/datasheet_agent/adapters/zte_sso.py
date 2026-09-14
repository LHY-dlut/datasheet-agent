import json
import os
from dataclasses import dataclass
from typing import Protocol

import httpx
from pydantic import HttpUrl


class LocalSSOError(RuntimeError):
    pass


@dataclass(frozen=True)
class LocalSSOCredentials:
    employee_number: str
    token: str
    app_code: str = ""


class LocalSSOProvider(Protocol):
    async def get_credentials(self) -> LocalSSOCredentials: ...


def credentials_from_environment() -> LocalSSOCredentials | None:
    employee_number = os.getenv("coclaw_empno", "")  # noqa: SIM112
    token = os.getenv("coclaw_token", "")  # noqa: SIM112
    if not employee_number or not token:
        return None
    return LocalSSOCredentials(
        employee_number=employee_number,
        token=token,
        app_code=os.getenv("coclaw_appcode", ""),  # noqa: SIM112
    )


class LocalUDSSSOClient:
    def __init__(
        self,
        url: HttpUrl,
        *,
        timeout_seconds: float,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.url = str(url)
        self.client = httpx.AsyncClient(
            timeout=httpx.Timeout(timeout_seconds),
            verify=False,
            transport=transport,
        )

    async def get_credentials(self) -> LocalSSOCredentials:
        try:
            response = await self.client.get(
                self.url,
                headers={
                    "Referer": "http://127.0.0.1",
                    "User-Agent": (
                        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                        "AppleWebKit/537.36 (KHTML, like Gecko) "
                        "Chrome/123.0.0.0 Safari/537.36"
                    ),
                },
            )
        except httpx.HTTPError as exc:
            raise LocalSSOError(f"local SSO request failed: {type(exc).__name__}") from exc
        if response.is_error:
            raise LocalSSOError(f"local SSO returned HTTP {response.status_code}")
        try:
            payload = json.loads(response.text.strip().strip("()"))
        except json.JSONDecodeError as exc:
            raise LocalSSOError("local SSO returned invalid JSON") from exc
        if not isinstance(payload, dict):
            raise LocalSSOError("local SSO returned a non-object response")

        employee_number = payload.get("ZTEDPGSSOUser")
        token = payload.get("ZTEDPGSSOCookie")
        if not isinstance(employee_number, str) or not employee_number:
            raise LocalSSOError("local SSO response has no employee number")
        if not isinstance(token, str) or not token:
            raise LocalSSOError("local SSO response has no token")
        app_code = payload.get("coclaw_appcode", "")
        return LocalSSOCredentials(
            employee_number=employee_number,
            token=token,
            app_code=app_code if isinstance(app_code, str) else "",
        )

    async def close(self) -> None:
        await self.client.aclose()
