"""OpenAI image provider: Sunburst (gpt-image-2.6-sunburst) for keyframes and reference sheets.

With reference images it calls /v1/images/edits (every reference as an `image[]` part), otherwise
/v1/images/generations. Sizes must be multiples of 16 with the long edge at most 3840 px.
Credentials: the cloud proxy injects the key; elsewhere set OPENAI_API_KEY.
"""
from __future__ import annotations

import base64
import mimetypes
import os
import uuid
from pathlib import Path

from .base import Result
from .http import request

API = "https://api.openai.com/v1/images"
# Listed price is per token; until reconciled against the OpenAI dashboard, estimate per image.
EST_USD = {"high": 0.30, "medium": 0.12, "low": 0.04}


def openai_key() -> str:
    return os.environ.get("OPENAI_API_KEY", "proxy-injected")


def multipart(fields: dict[str, str], files: list[tuple[str, Path]]) -> tuple[bytes, str]:
    boundary = uuid.uuid4().hex
    out = b""
    for k, v in fields.items():
        out += f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
    for name, path in files:
        ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        out += (f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"; filename="{path.name}"\r\n'
                f"Content-Type: {ctype}\r\n\r\n").encode() + path.read_bytes() + b"\r\n"
    return out + f"--{boundary}--\r\n".encode(), f"multipart/form-data; boundary={boundary}"


def _size(size: tuple[int, int]) -> str:
    w, h = (max(16, round(x / 16) * 16) for x in size)
    scale = min(1.0, 3840 / max(w, h))
    return f"{int(w * scale) // 16 * 16}x{int(h * scale) // 16 * 16}"


class OpenAIImage:
    def __init__(self, model: str, quality: str = "high"):
        self.model, self.quality = model, quality

    def generate(self, prompt: str, refs: list[Path], size: tuple[int, int], out: Path) -> Result:
        auth = {"Authorization": f"Bearer {openai_key()}"}
        fields = {"model": self.model, "prompt": prompt, "size": _size(size), "quality": self.quality, "n": "1"}
        # Not retried on network errors or 5xx: the image may have been made (and billed) already.
        if refs:
            body, ctype = multipart(fields, [("image[]", p) for p in refs])
            res = request("POST", f"{API}/edits", raw=body, headers={**auth, "Content-Type": ctype}, timeout=600,
                          retry_status={429}, retry_network=False)
        else:
            res = request("POST", f"{API}/generations", fields | {"n": 1}, headers=auth, timeout=600,
                          retry_status={429}, retry_network=False)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(base64.b64decode(res["data"][0]["b64_json"]))
        usage = res.get("usage") or {}
        return Result(path=out, request_id=res.get("id", "") or str(res.get("created", "")), units=1, unit="images",
                      usd=EST_USD.get(self.quality, 0.30), model=self.model,
                      meta={"usage": usage, "size": fields["size"]})
