"""fal.ai providers: Sunburst for images, HappyWan for video. Uses fal's queue API."""
from __future__ import annotations

import json
import mimetypes
import time
from pathlib import Path

from .base import Result
from .http import HTTPError, download, fal_key, request

QUEUE = "https://queue.fal.run"
STORAGE = "https://rest.alpha.fal.ai/storage/upload/initiate?storage_type=fal-cdn-v3"

# Listed prices (USD). fal's pricing API gives HappyWan as $0.025 per second of output *and* of
# input video. Sunburst's listing is ambiguous ("1 unit"), so this is a conservative placeholder:
# calibrate it against the fal dashboard and override in series.yaml if needed.
PRICES = {
    "alibaba/happy-wan": ("seconds", 0.025),
    "openai/gpt-image-2.6/sunburst": ("images", 0.30),
}


def price_for(endpoint: str) -> tuple[str, float]:
    for prefix, p in PRICES.items():
        if endpoint.startswith(prefix):
            return p
    return ("units", 0.0)


class FalClient:
    """Queue client. Every submitted job is written to `pending` before polling starts, so if this
    process dies mid-render the next run with the same request resumes polling that job instead of
    paying for a second one. The submit itself is never retried after a network error or 5xx, for
    the same reason (it may have been accepted); only 429 (definitely not accepted) is retried."""

    def __init__(self, upload_cache: Path, poll_seconds: float = 5, timeout_seconds: float = 5400,
                 queue_timeout_seconds: float = 7200, pending: Path | None = None):
        self.upload_cache = upload_cache
        self.pending_path = pending or upload_cache.with_name(".fal-pending.json")
        # Render cap: a 39s HappyWan clip took ~29 min one night and twice ran past 40 min the same night.
        self.poll, self.timeout, self.queue_timeout = poll_seconds, timeout_seconds, queue_timeout_seconds
        self._uploads = json.loads(upload_cache.read_text()) if upload_cache.exists() else {}

    @property
    def _auth(self) -> dict[str, str]:
        return {"Authorization": f"Key {fal_key()}"}

    def upload(self, path: Path) -> str:
        """Upload a local file once; later calls with the same bytes reuse the URL."""
        from ..state import content_hash

        key = content_hash(path)
        if key in self._uploads:
            return self._uploads[key]
        ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        init = request("POST", STORAGE, {"content_type": ctype, "file_name": path.name}, headers=self._auth)
        request("PUT", init["upload_url"], raw=path.read_bytes(), headers={"Content-Type": ctype}, timeout=600)
        self._uploads[key] = init["file_url"]
        self.upload_cache.parent.mkdir(parents=True, exist_ok=True)
        self.upload_cache.write_text(json.dumps(self._uploads, indent=1))
        return init["file_url"]

    def _pending(self) -> dict:
        return json.loads(self.pending_path.read_text()) if self.pending_path.exists() else {}

    def _set_pending(self, key: str, value: dict | None) -> None:
        d = self._pending()
        if value is None:
            d.pop(key, None)
        else:
            d[key] = value
        self.pending_path.parent.mkdir(parents=True, exist_ok=True)
        self.pending_path.write_text(json.dumps(d, indent=1))

    def run(self, endpoint: str, payload: dict) -> tuple[dict, str]:
        from ..state import content_hash

        key = content_hash(endpoint, payload)
        sub = self._pending().get(key)
        if sub and "response" in sub:  # finished earlier, but the download did not complete
            return sub["response"], sub["request_id"]
        if sub is None:
            sub = request("POST", f"{QUEUE}/{endpoint}", payload, headers=self._auth,
                          retry_status={429}, retry_network=False)
            sub = {k: sub[k] for k in ("request_id", "status_url", "response_url", "cancel_url")}
            self._set_pending(key, dict(sub, endpoint=endpoint, submitted=time.time()))
        rid = sub["request_id"]
        t0, started = time.time(), None
        while True:
            st = request("GET", sub["status_url"], headers=self._auth)
            status = st.get("status")
            if status == "COMPLETED":
                break
            if status == "IN_PROGRESS" and started is None:
                started = time.time()
            # Render time is capped separately from queue time: a busy queue is not a stuck job.
            if (started and time.time() - started > self.timeout) or time.time() - t0 > self.queue_timeout:
                request("PUT", sub["cancel_url"], headers=self._auth)
                self._set_pending(key, None)
                raise TimeoutError(f"{endpoint} request {rid} ({status}) timed out; cancelled")
            time.sleep(self.poll)
        try:
            res = request("GET", sub["response_url"], headers=self._auth)
        except HTTPError as e:
            if e.status == 422:  # the job ended rejected (e.g. content_policy_violation): it is final,
                self._set_pending(key, None)  # so forget it, or every later run resumes the same refusal
            raise
        self._set_pending(key, dict(sub, response=res))  # cleared by finish() once the media is on disk
        return res, rid

    def finish(self, endpoint: str, payload: dict) -> None:
        from ..state import content_hash
        self._set_pending(content_hash(endpoint, payload), None)


class FalImage:
    def __init__(self, client: FalClient, endpoint: str):
        self.c, self.endpoint = client, endpoint

    def generate(self, prompt: str, refs: list[Path], size: tuple[int, int], out: Path) -> Result:
        payload = {"prompt": prompt, "image_size": {"width": size[0], "height": size[1]}, "quality": "high",
                   "output_format": "png"}
        endpoint = self.endpoint
        if refs:
            payload["image_urls"] = [self.c.upload(p) for p in refs]
        else:  # nothing to edit from: same model, text-to-image endpoint
            endpoint = self.endpoint.rsplit("/", 1)[0] + "/text-to-image"
        res, rid = self.c.run(endpoint, payload)
        url = res["images"][0]["url"]
        download(url, out)
        self.c.finish(endpoint, payload)
        unit, price = price_for(endpoint)
        return Result(path=out, url=url, request_id=rid, units=1, unit=unit, usd=price, model=endpoint)


class FalVideo:
    def __init__(self, client: FalClient, endpoint: str):
        self.c, self.endpoint = client, endpoint

    def generate(self, prompt: str, image_refs: list[Path], audio_refs: list[Path], seconds: int,
                 resolution: str, aspect_ratio: str, out: Path) -> Result:
        payload = {"prompt": prompt, "reference_image_urls": [self.c.upload(p) for p in image_refs],
                   "duration": seconds, "resolution": resolution, "aspect_ratio": aspect_ratio, "audio": True}
        if audio_refs:
            payload["reference_audio_urls"] = [self.c.upload(p) for p in audio_refs]
        res, rid = self.c.run(self.endpoint, payload)
        v = res["video"]
        download(v["url"], out)
        self.c.finish(self.endpoint, payload)
        unit, price = price_for(self.endpoint)
        secs = float(res.get("duration") or seconds)
        return Result(path=out, url=v["url"], request_id=rid, units=secs, unit=unit, usd=round(secs * price, 4),
                      model=self.endpoint, meta={k: v.get(k) for k in ("width", "height", "fps", "num_frames")})
