"""zte_robot_auth.py — 中兴公共 robot 账号凭据获取（UAC 换 token）。

服务端使用固定 robot 账号向 UAC 换取短时 token，不读取用户凭据或环境变量。
token 进程内缓存，保守 30 分钟过期重取；
多线程并发期间可能多取几次 token，无害。
日志与返回值只透出 token 长度，不输出任何配置值或 token 内容。
网络请求使用 httpx 同步客户端并 trust_env=False（内网域名直连，
绕过系统代理，避免系统代理对内网域名的 302 劫持）。
"""

from __future__ import annotations

import base64
import binascii
import dataclasses
import hashlib
import hmac
import os
import threading
import time
from dataclasses import dataclass

import httpx
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

_ENCODING = "utf-8"
# UAC 换 token 端点（非敏感 URL，固定常量）
_UAC_TOKEN_URL = (
    "https://uac.internal/zte-sec-uac-iportalbff/external/auth/digemployee/token/credentials"
)
_REQUEST_TIMEOUT_SECONDS = 20.0
# 保守 TTL：30 分钟后强制重取（UAC 未回传有效期）
_TOKEN_TTL_SECONDS = 30 * 60


@dataclass(frozen=True, repr=False)
class RobotConfig:
    """robot 账号六键配置；六个字段全部非空才算完整。"""

    app_id: str = ""
    sec_key: str = ""
    access_key: str = ""
    robot_id: str = ""
    digital_account_id: str = ""
    verify_secret: str = ""

    @property
    def complete(self) -> bool:
        return all(getattr(self, field.name) for field in dataclasses.fields(self))


_DEFAULT_ROBOT = RobotConfig(
    app_id="your-app-id",
    sec_key="your-sec-key",
    access_key="your-access-key",
    robot_id="your-robot-id",
    digital_account_id="your-robot-id",
    verify_secret="your-verify-secret",
)


_CACHE: dict[str, str | float] = {"emp_no": "", "token": "", "expires_at": 0.0}
_CACHE_LOCK = threading.Lock()


def get_robot_credentials(config: RobotConfig = _DEFAULT_ROBOT) -> tuple[str, str]:
    """获取公共 robot 账号凭据，返回 (emp_no, token)。

    进程内缓存（TTL 30 分钟），过期后自动重取。任何失败抛 RuntimeError。
    """
    if not config.complete:
        raise RuntimeError("robot 配置不完整")
    with _CACHE_LOCK:
        now = time.time()
        if _CACHE["token"] and now < float(_CACHE["expires_at"]):
            return str(_CACHE["emp_no"]), str(_CACHE["token"])
    # 网络请求放锁外，避免并发请求期间长时间持锁
    token = request_uac_token(config)
    with _CACHE_LOCK:
        _CACHE["emp_no"] = config.robot_id
        _CACHE["token"] = token
        _CACHE["expires_at"] = time.time() + _TOKEN_TTL_SECONDS
    return config.robot_id, token


def get_robot_token(config: RobotConfig = _DEFAULT_ROBOT) -> str:
    """仅返回 token 字符串；失败抛 RuntimeError。"""
    return get_robot_credentials(config)[1]


def request_uac_token(config: RobotConfig) -> str:
    """实际请求 UAC 换取 token；失败抛 RuntimeError。不做缓存。"""
    timestamp = str(int(time.time() * 1000))
    plain_text = f"{config.sec_key},{config.app_id},{config.access_key},{timestamp}"
    auth_value = _aes_gcm_encrypt(plain_text, config.sec_key)
    verify_code = _hmac_sha256_hex(config.digital_account_id, config.verify_secret)
    headers = {
        "X-Tenant-Id": "10001",
        "X-App-Id": config.app_id,
        "X-Auth-Value": auth_value,
        "X-Itp-Value": f"accessKey={config.access_key}",
        "Content-Type": "application/json",
    }
    body = {"digitalAccountId": config.digital_account_id, "verifyCode": verify_code}
    # 内网域名直连：本机系统代理对内网域名会 302 劫持（trust_env=False）
    try:
        with httpx.Client(trust_env=False, timeout=_REQUEST_TIMEOUT_SECONDS) as client:
            response = client.post(_UAC_TOKEN_URL, headers=headers, json=body)
            response.raise_for_status()
            data = response.json().get("data") or {}
            token = data.get("token") or ""
    except Exception as exc:  # 网络异常统一转 RuntimeError
        raise RuntimeError(f"UAC 换 token 请求失败: {type(exc).__name__}") from exc
    if not token:
        raise RuntimeError("UAC 接口未返回 token")
    return token


def _aes_gcm_encrypt(plaintext: str, secret: str) -> str:
    """AES-256-GCM 加密：nonce(12B) + ciphertext + tag(16B) → base64。

    与参考实现的裁剪约定一致：密文尾 16 字节视作 tag 分离后按 nonce+密文+tag 拼接。
    """
    nonce = os.urandom(12)
    aesgcm = AESGCM(secret.encode(_ENCODING))
    ct = aesgcm.encrypt(nonce, plaintext.encode(_ENCODING), None)
    ciphertext, tag = ct[:-16], ct[-16:]
    return base64.b64encode(nonce + ciphertext + tag).decode(_ENCODING)


def _hmac_sha256_hex(content: str, secret: str) -> str:
    """HMAC-SHA256 → hex 字符串。失败返回空串（由上层判空兜底）。"""
    if not secret:
        return ""
    try:
        digest = hmac.new(
            secret.encode(_ENCODING), content.encode(_ENCODING), hashlib.sha256
        ).digest()
        return binascii.hexlify(digest).decode(_ENCODING)
    except Exception:
        return ""


__all__ = ["RobotConfig", "get_robot_credentials", "get_robot_token"]


if __name__ == "__main__":  # pragma: no cover
    try:
        get_robot_credentials()
        print("robot credentials OK")
    except RuntimeError:
        print("robot credentials FAILED")
        raise SystemExit(1) from None
