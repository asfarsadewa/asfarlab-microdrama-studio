"""Per-episode manifest, the decision log, and the cost ledger.

Every artifact (a keyframe, a voice line, a clip, the episode cut) is keyed, and stored with
a hash of everything that went into it. A stage skips an artifact whose hash is unchanged, whose
status is good and whose files are on disk, so re-running is free and a crash resumes where it
stopped. Editing one shot's text invalidates that shot's keyframe and its clip, nothing else.

Each generation attempt is a "take", recorded the moment it is paid for (before it is judged),
so a crash or a judge outage never loses a paid render: the next run judges the take on disk.
Takes are never overwritten; the artifact's `path` points at the chosen one.

The manifest is small JSON, tracked in git next to episode.yaml. Paths in it are relative to the
repository root, so it means the same thing from any working directory or clone. Media lives
under renders/ (git-ignored); a fresh clone has a manifest but no media, and every stage treats a
missing file as "not generated".

Writes take a file lock and re-read the manifest first, so an approval made while a run is in
progress is never overwritten by the run.
"""
from __future__ import annotations

import csv
import fcntl
import hashlib
import json
import os
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterator

GOOD = ("done", "approved")
FILE_FIELDS = ("path",)
FILE_MAP_FIELDS = ("shares", "srts")


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def file_sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def content_hash(*parts: Any) -> str:
    def default(o):
        if isinstance(o, Path):
            # a file's identity is its bytes, not its path
            return {"file": hashlib.sha256(o.read_bytes()).hexdigest()} if o.exists() else {"missing": o.name}
        if hasattr(o, "model_dump"):
            return o.model_dump(mode="json")
        raise TypeError(f"cannot hash {type(o)}")

    blob = json.dumps(parts, sort_keys=True, default=default, ensure_ascii=False)
    return hashlib.sha256(blob.encode()).hexdigest()[:16]


class Manifest:
    def __init__(self, path: Path, base: Path):
        self.path, self.base = path, base.resolve()
        self.data: dict[str, Any] = self._read()

    # --- paths -------------------------------------------------------------------------

    def rel(self, p: Path | str) -> str:
        p = Path(p).resolve()
        try:
            return str(p.relative_to(self.base))
        except ValueError:
            return str(p)

    def abs(self, p: str | None) -> Path | None:
        return (self.base / p) if p else None

    def files(self, rec: dict | None) -> list[Path]:
        """Every file a record points at."""
        if not rec:
            return []
        out = [self.abs(rec[f]) for f in FILE_FIELDS if rec.get(f)]
        for f in FILE_MAP_FIELDS:
            out += [self.abs(v) for v in (rec.get(f) or {}).values()]
        return out

    def files_exist(self, rec: dict | None) -> bool:
        return all(p.exists() for p in self.files(rec))

    # --- reading -----------------------------------------------------------------------

    def _read(self) -> dict[str, Any]:
        if self.path.exists():
            return json.loads(self.path.read_text(encoding="utf-8"))
        return {"artifacts": {}}

    @property
    def artifacts(self) -> dict[str, dict]:
        return self.data["artifacts"]

    def get(self, key: str) -> dict | None:
        return self.artifacts.get(key)

    def is_fresh(self, key: str, h: str) -> bool:
        rec = self.get(key)
        return bool(rec and rec.get("hash") == h and rec.get("status") in GOOD and rec.get("path")
                    and self.files_exist(rec))

    def is_good(self, key: str) -> bool:
        """Good status and its files are on disk (no hash check: callers check inputs separately)."""
        rec = self.get(key)
        return bool(rec and rec.get("status") in GOOD and rec.get("path") and self.files_exist(rec))

    # --- writing (locked read-merge-write) ---------------------------------------------

    @contextmanager
    def _locked(self) -> Iterator[None]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path.with_name(self.path.name + ".lock"), "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            try:
                self.data = self._read()
                yield
                self._write()
            finally:
                fcntl.flock(lock, fcntl.LOCK_UN)

    def update(self, key: str, fn: Callable[[dict], None]) -> dict:
        with self._locked():
            rec = self.artifacts.setdefault(key, {})
            fn(rec)
            rec["updated"] = now()
        return self.artifacts[key]

    def record(self, key: str, **fields: Any) -> dict:
        def apply(rec: dict) -> None:
            for f in FILE_FIELDS:
                if f in fields and fields[f]:
                    fields[f] = self.rel(fields[f])
            for f in FILE_MAP_FIELDS:
                if f in fields and fields[f]:
                    fields[f] = {k: self.rel(v) for k, v in fields[f].items()}
            rec.update(fields)
        return self.update(key, apply)

    def _write(self) -> None:
        tmp = self.path.with_name(f".{self.path.name}.{os.getpid()}.tmp")
        tmp.write_text(json.dumps(self.data, indent=1, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
        tmp.replace(self.path)

    # --- takes ---------------------------------------------------------------------------

    def takes(self, key: str, h: str) -> list[dict]:
        """This round's takes for these inputs (rejected rounds and other hashes excluded)."""
        rec = self.get(key) or {}
        return [t for t in rec.get("takes", []) if t.get("hash") == h and not t.get("rejected")]

    def next_take(self, key: str) -> int:
        rec = self.get(key) or {}
        return max((t["n"] for t in rec.get("takes", [])), default=0) + 1

    def add_take(self, key: str, take: dict) -> None:
        take = dict(take, path=self.rel(take["path"]), time=now())
        self.update(key, lambda rec: rec.setdefault("takes", []).append(take))

    def judge_take(self, key: str, n: int, **fields: Any) -> None:
        def apply(rec: dict) -> None:
            for t in rec.get("takes", []):
                if t["n"] == n:
                    t.update(fields)
        self.update(key, apply)


class DecisionLog:
    """Append-only record of human decisions: who approved what, when, and exactly which file."""

    def __init__(self, path: Path):
        self.path = path

    def add(self, **row: Any) -> dict:
        row = {"time": now(), **row}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            f.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
        return row

    def rows(self) -> list[dict]:
        if not self.path.exists():
            return []
        return [json.loads(x) for x in self.path.read_text(encoding="utf-8").splitlines() if x.strip()]


LEDGER_FIELDS = ["time", "series", "episode", "artifact", "model", "units", "unit", "usd", "request_id", "note"]


@dataclass
class Ledger:
    """Append-only CSV of every paid call. usd is an estimate from the provider's listed price."""

    path: Path

    def add(self, **row: Any) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", newline="", encoding="utf-8") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            w = csv.DictWriter(f, fieldnames=LEDGER_FIELDS)
            if f.tell() == 0:
                w.writeheader()
            row.setdefault("time", now())
            w.writerow({k: row.get(k, "") for k in LEDGER_FIELDS})

    def rows(self) -> list[dict]:
        if not self.path.exists():
            return []
        with self.path.open(newline="", encoding="utf-8") as f:
            return list(csv.DictReader(f))

    def spent(self, series: str, episode: str | None = None) -> float:
        return sum(float(r["usd"] or 0) for r in self.rows()
                   if r["series"] == series and (episode is None or r["episode"] == episode))
