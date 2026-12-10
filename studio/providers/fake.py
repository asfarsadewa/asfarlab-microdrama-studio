"""Offline providers for tests and dry runs: real media files, no network, no cost.

They make the pipeline testable end to end. The fake judge answers from `expected` (what the
script says should be there); set `flaws` to make it report specific failures.
"""
from __future__ import annotations

import math
import struct
import wave
import zlib
from pathlib import Path
from typing import Any

from ..media import ffmpeg
from .base import Result


def _png(path: Path, w: int, h: int, rgb: tuple[int, int, int]) -> None:
    raw = b"".join(b"\x00" + bytes(rgb) * w for _ in range(h))
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))  # noqa: E731
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


class FakeImage:
    def __init__(self):
        self.calls = 0

    def generate(self, prompt: str, refs: list[Path], size: tuple[int, int], out: Path) -> Result:
        self.calls += 1
        shade = (hash(prompt) % 200 + 30,) * 3
        _png(out, size[0] // 8, size[1] // 8, shade)  # small: tests only need a valid image
        return Result(path=out, request_id=f"fake-img-{self.calls}", units=1, unit="images", usd=0.30, model="fake")


class FakeVideo:
    def __init__(self, black_tail: float = 0.0):
        self.calls = 0
        self.black_tail = black_tail  # seconds of black at the end, to exercise QC

    def generate(self, prompt: str, image_refs: list[Path], audio_refs: list[Path], seconds: int,
                 resolution: str, aspect_ratio: str, out: Path) -> Result:
        self.calls += 1
        out.parent.mkdir(parents=True, exist_ok=True)
        vf = "testsrc2=s=360x640:r=24"
        ffmpeg("-f", "lavfi", "-i", f"{vf}:d={seconds}", "-f", "lavfi", "-i", f"sine=f=440:d={seconds}",
               # every take looks different, as real takes do (a re-render must change downstream hashes)
               "-vf", f"hue=h={self.calls * 37}" + (f",drawbox=c=black:t=fill:enable='gte(t,{seconds - self.black_tail})'"
                                                     if self.black_tail else ""),
               "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(out))
        return Result(path=out, request_id=f"fake-vid-{self.calls}", units=seconds, unit="seconds",
                      usd=round(seconds * 0.025, 4), model="fake")


class FakeTTS:
    def __init__(self):
        self.calls = 0

    def speak(self, text: str, voice: str, style: str, language: str, out: Path) -> Result:
        self.calls += 1
        secs, rate = max(0.6, len(text.split()) * 0.35), 24000
        out.parent.mkdir(parents=True, exist_ok=True)
        with wave.open(str(out), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(b"".join(struct.pack("<h", int(8000 * math.sin(2 * math.pi * 220 * i / rate)))
                                   for i in range(int(secs * rate))))
        return Result(path=out, units=len(text), unit="characters", usd=0.0, model="fake")


class FakeMusic:
    def __init__(self, seconds: float = 4):
        self.calls, self.seconds = 0, seconds

    def compose(self, prompt: str, out: Path) -> Result:
        self.calls += 1
        out = out.with_suffix(".mp3")
        out.parent.mkdir(parents=True, exist_ok=True)
        ffmpeg("-f", "lavfi", "-i", f"sine=f={220 + self.calls * 20}:d={self.seconds}", "-c:a", "libmp3lame", str(out))
        mark = "sung exactly as written:"
        sung = prompt.split(mark, 1)[1].strip() if mark in prompt else ""
        return Result(path=out, request_id=f"fake-song-{self.calls}", units=1, unit="songs", usd=0.08, model="fake",
                      meta={"lyrics": sung, "mime": "audio/mpeg"})


class FakeJudge:
    def __init__(self, flaws: dict[str, Any] | None = None):
        self.calls = 0
        self.flaws = flaws or {}  # e.g. {"keyframe_score": 2, "drop_line": 0, "clip_score": 2}

    def ask(self, task: str, prompt: str, media: list[Path], expected: dict[str, Any]) -> dict[str, Any]:
        self.calls += 1
        if task == "keyframe":
            s = self.flaws.get("keyframe_score", 5)
            return {"identity": s, "wardrobe": s, "setting": s, "action": s, "artifacts": s, "single_frame": s,
                    "problems": [] if s >= 4 else ["face does not match the reference sheet"]}
        if task == "clip":
            s = self.flaws.get("clip_score", 5)
            ident = {cid: self.flaws.get("identity", {}).get(cid, s) for cid in expected.get("characters", [])}
            return {"identity": ident or s, "wardrobe": s, "continuity": s, "follows_shots": s, "artifacts": s,
                    "problems": [] if s >= 4 and min(ident.values(), default=5) >= 4 else ["character morphs mid-shot"]}
        if task == "voice":
            if self.flaws.get("voice_wrong"):
                return {"heard": "sugeng enjing sedaya", "speakers": 1}
            return {"heard": expected["text"], "speakers": 1}
        if task == "dialogue":  # a blind transcription: segments with speaker labels
            lines, speakers, t, out = expected["lines"], expected.get("speakers", []), 0.4, []
            labels: dict[str, str] = {}
            for i, line in enumerate(lines):
                dur = max(0.8, len(line.split()) * 0.4)
                who = speakers[i] if i < len(speakers) else "?"
                label = labels.setdefault(who, "ABCDEFGH"[len(labels)])
                heard = self.flaws.get("heard", {}).get(i, line)
                if self.flaws.get("drop_line") != i:
                    out.append({"start": round(t, 2), "end": round(t + dur, 2), "speaker": label, "heard": heard})
                t += dur + 0.3
            return {"segments": out, "other_language_words": []}
        raise ValueError(f"unknown judge task {task!r}")
