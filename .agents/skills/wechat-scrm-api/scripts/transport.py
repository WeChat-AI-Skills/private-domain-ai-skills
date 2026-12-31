"""Direct POST for pinned reads. Never pass response text into terminal diagnostics."""
from __future__ import annotations

import errno
import http.client
import json
import os
import socket
import ssl
import time

import api_guide


MESSAGES = {
    "local_blocked": "本机拒绝了本次连接，当前请求未发出。请核对沙箱联网许可和防火墙，勿绕过限制。",
    "dns_failed": "域名解析失败，请先核对沙箱联网许可，再检查入口域名和 DNS 配置。",
    "unreachable": "连接失败、超时或中断，请核对域名和网络可达性。",
    "tls_failed": "TLS 握手或证书校验失败，请核实入口及证书信任链。",
    "http_status": "接口返回非成功 HTTP 状态，请按状态码核对入口、权限和服务状态。",
    "invalid_response": "响应无法解析为有效 JSON 或超过大小上限，请核对接口入口和响应格式。",
    "unexpected_shape": "响应结构与接口要求不符，请核对字段类型、分页和接口版本。",
}


class NetworkError(Exception):
    def __init__(self, kind="unexpected_shape", status=None):
        super().__init__(MESSAGES[kind])
        self.kind = kind
        self.status = status


class RemoteError(Exception):
    def __init__(self, endpoint, code, msg):
        super().__init__("Platform business error")
        self.endpoint = endpoint
        self.code = code
        self.msg = msg if isinstance(msg, str) else ""


def decode(raw, path, max_bytes):
    if len(raw) > max_bytes:
        raise NetworkError("invalid_response")
    try:
        result = api_guide.strict_json(raw)
    except (ValueError, RecursionError):
        raise NetworkError("invalid_response") from None
    if not isinstance(result, dict) or type(result.get("code")) is not int:
        raise NetworkError()
    if result["code"] != 0:
        raise RemoteError(path.rsplit("/", 1)[-1], result["code"], result.get("msg"))
    if "data" not in result:
        raise NetworkError()
    return result["data"]


class Transport:
    """One invocation shares response accounting and a monotonic inter-request delay."""

    def __init__(self, out, timeout, max_bytes, interval_ms=0):
        self.out = out
        self.timeout = timeout
        self.max_bytes = max_bytes
        self.interval = interval_ms / 1000
        self.next_attempt = 0.0

    def request(self, url, path, params, token, header):
        body = json.dumps(params, ensure_ascii=False, allow_nan=False).encode()
        conn_type = http.client.HTTPSConnection if url.scheme == "https" else http.client.HTTPConnection
        for attempt in range(3):
            delay = self.next_attempt - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            self.out["network_performed"] = True
            conn = None
            connecting = True
            try:
                conn = conn_type(url.hostname, url.port, timeout=self.timeout)
                conn.connect()
                connecting = False
                conn.request("POST", url.path.rstrip("/") + path, body,
                             {"Content-Type": "application/json", header: token})
                response = conn.getresponse()
                self.out["responses_received"] += 1
                if 200 <= response.status < 300:
                    return decode(response.read(self.max_bytes + 1), path, self.max_bytes)
                failure = NetworkError("http_status", response.status)
                if not 500 <= response.status < 600:
                    raise failure
            except ssl.SSLError:
                failure = NetworkError("tls_failed")
            except (OSError, http.client.HTTPException) as exc:
                # A timeout or denial after connect cannot prove a request was never sent.
                if connecting and (isinstance(exc, PermissionError)
                                   or getattr(exc, "errno", None) in (errno.EPERM, errno.EACCES)):
                    raise NetworkError("local_blocked") from None
                if connecting and isinstance(exc, (socket.gaierror, TimeoutError)):
                    if os.getenv("CODEX_SANDBOX_NETWORK_DISABLED") == "1":
                        raise NetworkError("local_blocked") from None
                    if isinstance(exc, socket.gaierror):
                        raise NetworkError("dns_failed") from None
                failure = NetworkError("unreachable")
            finally:
                if conn is not None:
                    conn.close()
                self.next_attempt = time.monotonic() + self.interval
            if attempt == 2:
                raise failure
            # Backoff and the configured gap overlap. Neither applies to the first request.
            self.next_attempt = max(self.next_attempt, time.monotonic() + 0.2 * (attempt + 1))
