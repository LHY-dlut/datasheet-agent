"""可随Skill复制的REST客户端；仅使用Python标准库，提交不自动重放。"""

import argparse
import json
import math
import mimetypes
import os
import re
import sys
import time
import uuid
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

ROUTES = {
    "GET": [
        r"/health/(live|ready)",
        r"/openapi.json",
        r"/v1/components/[0-9]{12}/documents",
        r"/v1/documents/[^/]+",
        r"/v1/documents/[^/]+/(outline|parameters)",
        r"/v1/evidence/[^/]+",
        r"/v1/parameter-profiles",
        r"/v1/parameter-extractions/[^/]+",
    ],
    "POST": [
        r"/v1/documents",
        r"/v1/srm/documents:ingest",
        r"/v1/search(?::batch)?",
        r"/v1/documents/[^/]+/retry",
        r"/v1/documents/[^/]+/sections:read",
        r"/v1/parameter-extractions",
        r"/v1/parameters:compare",
        r"/v1/ask",
    ],
}


class ClientError(Exception):
    def __init__(self, code, message, *, status=None, submitted=False, payload=None):
        super().__init__(message)
        self.code, self.status, self.submitted, self.payload = code, status, submitted, payload


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None  # 不把鉴权头转发给重定向地址。


DEFAULT_BASE_URL = "http://your-datasheet-host:8001"
DEFAULT_MAX_UPLOAD_MB = 100


class Client:
    def __init__(self, env=None, *, timeout=30):
        self.env = os.environ if env is None else env
        # 未显式配置时使用默认服务地址；部署在其他地址时用环境变量覆盖。
        self.base = (self.env.get("DATASHEET_API_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")
        parsed = urlsplit(self.base)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.netloc
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
        ):
            raise ClientError("configuration", "DATASHEET_API_BASE_URL不是有效的应用服务根地址")
        if timeout <= 0 or not math.isfinite(timeout):
            raise ClientError("configuration", "请求超时必须是有限正数")
        self.timeout = timeout
        self.opener = build_opener(NoRedirect())

    def headers(self):
        headers = {"Accept": "application/json", "X-Request-ID": uuid.uuid4().hex}
        token = self.env.get("DATASHEET_API_TOKEN")
        if token:
            headers["Authorization"] = "Bearer " + token
        return headers

    def send(self, method, path, *, data=None, query=None, content_type=None, timeout=None):
        if (
            not path.startswith("/")
            or any(x in path for x in ["?", "#", "..", "\\", "%"])
            or not any(re.fullmatch(p, path) for p in ROUTES.get(method, []))
        ):
            raise ClientError("invalid_route", "该路径不在本Skill的REST接口清单内")
        headers = self.headers()
        if content_type:
            headers["Content-Type"] = content_type
        url = self.base + path + ("?" + urlencode(query) if query else "")
        started = time.monotonic()
        try:
            with self.opener.open(
                Request(url, data=data, headers=headers, method=method),
                timeout=timeout or self.timeout,
            ) as response:
                payload = json.load(response)
                return {
                    "http_status": response.status,
                    "elapsed_seconds": round(time.monotonic() - started, 3),
                    "request_id": response.headers.get("X-Request-ID", headers["X-Request-ID"]),
                    "payload": payload,
                }
        except HTTPError as exc:
            try:
                payload = json.loads(exc.read())
            except (ValueError, UnicodeError):
                payload = None
            raise ClientError(
                "http_error",
                f"REST请求失败：HTTP {exc.code}",
                status=exc.code,
                submitted=method == "POST" and exc.code >= 500,
                payload=payload,
            ) from None
        except (URLError, TimeoutError, ConnectionError, OSError):
            raise ClientError(
                "transport_error",
                "服务不可达：无法连接应用服务；先用GET {base}/health确认存活，"
                "并核对DATASHEET_API_BASE_URL；此为基础设施问题，不得当作查无参数。"
                "提交类请求请先核查，勿自动重传",
                submitted=method == "POST",
            ) from None
        except (ValueError, UnicodeError):
            raise ClientError(
                "invalid_response", "服务未返回有效JSON", submitted=method == "POST"
            ) from None

    def request(self, method, path, body=None, query=None, *, timeout=None):
        data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf8")
        return self.send(
            method,
            path,
            data=data,
            query=query,
            content_type="application/json" if body is not None else None,
            timeout=timeout,
        )

    def upload(self, file, *, force_reparse=False):
        path = Path(file)
        if not path.is_file() or path.suffix.lower() not in {".pdf", ".docx"}:
            raise ClientError("invalid_file", "请提供Harness可读取的PDF或DOCX文件路径")
        maximum_mb = int(self.env.get("DATASHEET_SKILL_MAX_UPLOAD_MB") or DEFAULT_MAX_UPLOAD_MB)
        maximum = maximum_mb * 1024 * 1024
        if not 0 < path.stat().st_size <= maximum:
            raise ClientError("invalid_file", "文件为空或超过客户端上传上限")
        boundary = "datasheet-" + uuid.uuid4().hex
        filename = path.name.replace('"', "_").replace("\r", "_").replace("\n", "_")
        mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        prefix = (
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; '
            f'filename="{filename}"\r\nContent-Type: {mime}\r\n\r\n'
        ).encode()
        content = prefix + path.read_bytes()
        if force_reparse:
            content += (
                f"\r\n--{boundary}\r\nContent-Disposition: form-data; "
                f'name="force_reparse"\r\n\r\ntrue'
            ).encode()
        content += f"\r\n--{boundary}--\r\n".encode()
        # 上传路由与JSON路由分开处理，但仍使用同一HTTP边界和错误协议。
        return self._upload(content, boundary)

    def _upload(self, content, boundary):
        return self.send(
            "POST",
            "/v1/documents",
            data=content,
            content_type="multipart/form-data; boundary=" + boundary,
        )

    def wait(self, kind, ident, *, timeout=600, interval=3):
        if timeout <= 0 or interval <= 0 or not all(map(math.isfinite, [timeout, interval])):
            raise ClientError("invalid_wait", "等待时间和轮询间隔必须是有限正数")
        if not re.fullmatch(r"[A-Za-z0-9_:-]+", ident):
            raise ClientError("invalid_id", "ID格式不正确")
        path = "/v1/" + ("documents/" if kind == "document" else "parameter-extractions/") + ident
        started = time.monotonic()
        deadline = started + timeout
        failures, polls = 0, 0
        last = None
        terminal = {"ready", "failed"} if kind == "document" else {"completed", "partial", "failed"}
        while time.monotonic() < deadline:
            try:
                last = self.request(
                    "GET", path, timeout=min(self.timeout, max(0.001, deadline - time.monotonic()))
                )
                failures = 0
                polls += 1
            except ClientError as exc:
                failures += 1
                if (
                    exc.code != "transport_error" and exc.status not in {429, 500, 502, 503, 504}
                ) or failures > 2:
                    raise
            else:
                if last["payload"].get("status") in terminal:
                    return {
                        "wait_status": "finished",
                        "kind": kind,
                        "id": ident,
                        "polls": polls,
                        "elapsed_seconds": round(time.monotonic() - started, 3),
                        "response": last,
                    }
            time.sleep(min(interval, max(0, deadline - time.monotonic())))
        return {
            "wait_status": "timeout_waiting",
            "kind": kind,
            "id": ident,
            "polls": polls,
            "elapsed_seconds": round(time.monotonic() - started, 3),
            "response": last,
        }


def redact(value):
    text = json.dumps(value, ensure_ascii=False, indent=2)
    if token := os.environ.get("DATASHEET_API_TOKEN"):
        text = text.replace(token, "[redacted]")
    return text


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="保存原始响应；拒绝覆盖旧记录")
    parser.add_argument("--request-timeout", type=float, default=30)
    sub = parser.add_subparsers(dest="command", required=True)
    request = sub.add_parser("request")
    request.add_argument("method", choices=["GET", "POST"])
    request.add_argument("path")
    request.add_argument("--body", help="内联JSON请求体（短请求可直接传入，无需先写临时文件）")
    request.add_argument("--body-file", type=Path, help="JSON请求文件，避免复杂JSON的shell转义")
    request.add_argument("--query", action="append", default=[], help="可重复的key=value")
    upload = sub.add_parser("upload")
    upload.add_argument("file", type=Path)
    upload.add_argument(
        "--force-reparse",
        action="store_true",
        help="显式重解析/升级legacy；仅用户明确要求时使用，默认复用已有产物",
    )
    wait = sub.add_parser("wait")
    wait.add_argument("kind", choices=["document", "extraction"])
    wait.add_argument("id")
    wait.add_argument("--timeout", type=float, default=600)
    wait.add_argument("--interval", type=float, default=3)
    args = parser.parse_args(argv)
    try:
        if args.output and args.output.exists():
            raise ClientError("output_exists", "结果文件已存在，不能覆盖原记录")
        client = Client(timeout=args.request_timeout)
        if args.command == "request":
            if args.body is not None and args.body_file is not None:
                raise ClientError("invalid_body", "--body与--body-file不能同时传入")
            if args.body is not None:
                body = json.loads(args.body)
            elif args.body_file is not None:
                body = json.loads(args.body_file.read_text(encoding="utf-8-sig"))
            else:
                body = None
            if args.method == "GET" and body is not None:
                raise ClientError("invalid_body", "GET请求不支持body")
            query = [tuple(pair.split("=", 1)) for pair in args.query]
            if any(len(pair) != 2 or not pair[0] for pair in query):
                raise ClientError("invalid_query", "查询参数必须使用key=value")
            result = client.request(args.method, args.path, body, query)
        elif args.command == "upload":
            result = client.upload(args.file, force_reparse=args.force_reparse)
        else:
            result = client.wait(args.kind, args.id, timeout=args.timeout, interval=args.interval)
        code = 0
    except ClientError as exc:
        result = {
            "error": {
                "code": exc.code,
                "message": str(exc),
                "http_status": exc.status,
                "may_have_been_submitted": exc.submitted,
                "payload": exc.payload,
            }
        }
        code = 1
    except (OSError, ValueError):
        result = {"error": {"code": "invalid_input", "message": "文件、JSON或查询参数不正确"}}
        code = 1
    text = redact(result)
    if args.output and not args.output.exists():
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf8") as stream:
            stream.write(text + "\n")
    print(text)
    return code


if __name__ == "__main__":
    sys.exit(main())
