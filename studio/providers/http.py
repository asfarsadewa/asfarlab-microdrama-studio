"""Small JSON-over-HTTPS helper with retries. Standard library only.

Credentials are not handled here: in the Claude Code cloud environment a network proxy adds
the fal and Gemini keys to each request. Elsewhere, set FAL_KEY / GEMINI_API_KEY.
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from typing import Any

RETRY_STATUS = {408, 409, 425, 429, 500, 502, 503, 504}


class HTTPError(Exception):
    def __init__(self, status: int, body: str, url: str):
        super().__init__(f"HTTP {status} from {url}: {body[:800]}")
        self.status, self.body = status, body


def request(method: str, url: str, body: Any = None, headers: dict[str, str] | None = None,
            raw: bytes | None = None, timeout: float = 120, retries: int = 4,
            retry_status: set[int] | frozenset[int] = frozenset(RETRY_STATUS), retry_network: bool = True,
            decode: bool = True) -> Any:
    """`retry_status`/`retry_network`: narrow these for non-idempotent calls (a paid job submission must
    not be re-sent after a timeout: the first one may have been accepted)."""
    hdrs = dict(headers or {})
    data = raw
    if body is not None:
        data = json.dumps(body).encode()
        hdrs.setdefault("Content-Type", "application/json")
    delay = 2.0
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, data=data, method=method, headers=hdrs)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as f:
                payload = f.read()
                ctype = f.headers.get("Content-Type", "")
            if decode and "json" in ctype:
                return json.loads(payload)
            return payload
        except urllib.error.HTTPError as e:
            text = e.read().decode(errors="replace")
            if e.code in retry_status and attempt < retries:
                time.sleep(float(e.headers.get("Retry-After") or delay))
                delay *= 2
                continue
            raise HTTPError(e.code, text, url) from None
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if retry_network and attempt < retries:
                time.sleep(delay)
                delay *= 2
                continue
            raise
    raise AssertionError("unreachable")


def fal_key() -> str:
    # The cloud proxy overwrites this header with the real key; the placeholder is never sent upstream.
    return os.environ.get("FAL_KEY", "proxy-injected")


def gemini_key() -> str:
    return os.environ.get("GEMINI_API_KEY", "proxy-injected")


def download(url: str, out, timeout: float = 300) -> None:
    data = request("GET", url, timeout=timeout)
    if not isinstance(data, (bytes, bytearray)):
        data = json.dumps(data).encode()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(data)
