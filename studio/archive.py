"""Back up renders/ to Cloudflare R2 and bring it back.

Renders live on a temporary disk (a cloud container is reclaimed when idle). The manifest in git
says what exists; R2 holds the bytes. Keys mirror the repo-relative path under renders/, so
`studio restore` can put every file a manifest mentions back where the manifest expects it.

Credentials: the cloud proxy injects the Cloudflare token for api.cloudflare.com; elsewhere set
CLOUDFLARE_API_TOKEN (and CLOUDFLARE_ACCOUNT_ID to skip the account lookup).
"""
from __future__ import annotations

import json
import mimetypes
import os
import urllib.parse
from pathlib import Path

from .project import Project, ProjectError
from .providers.http import request
from .state import file_sha

API = "https://api.cloudflare.com/client/v4/accounts"
SKIP_DIRS = {"cut"}  # working files of an edit


def _auth() -> dict[str, str]:
    return {"Authorization": f"Bearer {os.environ.get('CLOUDFLARE_API_TOKEN', 'proxy-injected')}"}


class R2:
    def __init__(self, bucket: str, account: str | None = None):
        self.bucket = bucket
        self.account = account or os.environ.get("CLOUDFLARE_ACCOUNT_ID") or self._account()

    def _account(self) -> str:
        res = request("GET", API, headers=_auth())
        accounts = res.get("result") or []
        if len(accounts) != 1:
            raise ProjectError(f"expected one Cloudflare account, found {len(accounts)}; set CLOUDFLARE_ACCOUNT_ID")
        return accounts[0]["id"]

    def _url(self, key: str) -> str:
        return f"{API}/{self.account}/r2/buckets/{self.bucket}/objects/{urllib.parse.quote(key)}"

    def put(self, key: str, path: Path) -> None:
        ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        request("PUT", self._url(key), raw=path.read_bytes(), headers={**_auth(), "Content-Type": ctype}, timeout=900)

    def get(self, key: str, out: Path) -> None:
        data = request("GET", self._url(key), headers=_auth(), timeout=900, decode=False)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(data)


def _store(project: Project) -> R2:
    if project.fake:
        raise ProjectError("fake runs are not archived")
    if not project.series.archive.bucket:
        raise ProjectError("no archive bucket: set archive.bucket in series.yaml")
    return R2(project.series.archive.bucket)


def _index_path(project: Project) -> Path:
    return project.renders / ".r2-index.json"


def archive(project: Project, ep_id: str, store: R2 | None = None) -> tuple[int, int]:
    """Upload every file of the episode's renders that R2 doesn't have yet. Returns (uploaded, skipped)."""
    store = store or _store(project)
    root = project.repo_root
    idx_path = _index_path(project)
    index = json.loads(idx_path.read_text()) if idx_path.exists() else {}
    up = skip = 0
    for f in sorted(project.render_dir(ep_id).rglob("*")):
        if not f.is_file() or SKIP_DIRS & set(f.relative_to(project.render_dir(ep_id)).parts):
            continue
        key = str(f.relative_to(root))
        sha = file_sha(f)
        if index.get(key) == sha:
            skip += 1
            continue
        store.put(key, f)
        index[key] = sha
        idx_path.write_text(json.dumps(index, indent=1, sort_keys=True))  # after each file: resumable
        up += 1
    return up, skip


def restore(project: Project, ep_id: str, store: R2 | None = None) -> tuple[int, list[str]]:
    """Download every file the episode's manifest refers to (chosen takes, all takes, the cut) that is
    missing on disk. Returns (restored, not found in the archive)."""
    store = store or _store(project)
    m = project.manifest(ep_id)
    wanted: set[str] = set()
    for rec in m.artifacts.values():
        wanted |= {m.rel(p) for p in m.files(rec)}
        wanted |= {t["path"] for t in rec.get("takes", [])}
    got, missing = 0, []
    for key in sorted(wanted):
        path = project.repo_root / key
        if path.exists():
            continue
        try:
            store.get(key, path)
            got += 1
        except Exception:  # noqa: BLE001 - report every missing file, not just the first
            missing.append(key)
    return got, missing
