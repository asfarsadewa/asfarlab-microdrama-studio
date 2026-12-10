"""ffmpeg/ffprobe wrappers. Every call has -nostdin and a timeout: a hung encoder must fail loudly."""
from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path


class MediaError(Exception):
    pass


def ffmpeg(*args: str, timeout: float = 900) -> str:
    cmd = ["ffmpeg", "-nostdin", "-hide_banner", "-y", *args]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as e:
        raise MediaError(f"ffmpeg timed out after {timeout}s: {' '.join(cmd)}") from e
    if p.returncode != 0:
        raise MediaError(f"ffmpeg failed ({p.returncode}): {p.stderr[-1500:]}")
    return p.stderr


@dataclass
class Probe:
    duration: float
    width: int
    height: int
    fps: float
    has_audio: bool
    size_bytes: int


def probe(path: Path) -> Probe:
    p = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
                       capture_output=True, text=True, timeout=60)
    if p.returncode != 0:
        raise MediaError(f"ffprobe failed on {path}: {p.stderr.strip()}")
    d = json.loads(p.stdout)
    v = next((s for s in d["streams"] if s["codec_type"] == "video"), None)
    fps = 0.0
    if v and v.get("r_frame_rate", "0/0") != "0/0":
        n, dd = v["r_frame_rate"].split("/")
        fps = float(n) / float(dd)
    return Probe(duration=float(d["format"].get("duration", 0)), width=int(v["width"]) if v else 0,
                 height=int(v["height"]) if v else 0, fps=fps,
                 has_audio=any(s["codec_type"] == "audio" for s in d["streams"]),
                 size_bytes=int(d["format"].get("size", path.stat().st_size)))


def loudness(path: Path) -> tuple[float, float]:
    """Integrated loudness (LUFS) and true peak (dBTP), EBU R128."""
    err = ffmpeg("-i", str(path), "-af", "ebur128=peak=true", "-f", "null", "-")
    summary = err[err.rfind("Summary:"):]
    i = re.search(r"I:\s+(-?[\d.]+|-inf) LUFS", summary)
    tp = re.search(r"Peak:\s+(-?[\d.]+|-inf) dBFS", summary)
    to_f = lambda m: float("-inf") if not m or m.group(1) == "-inf" else float(m.group(1))  # noqa: E731
    return to_f(i), to_f(tp)


def normalise_loudness(src: Path, dst: Path, lufs: float = -14, tp: float = -1.5, lra: float = 11) -> Path:
    """Two-pass EBU R128 to the target, video copied.

    One-pass loudnorm guesses as it goes and landed ep001 at -15.4 LUFS for a -14 target. Pass one measures the whole
    mix; pass two applies it with linear=true (one gain for the whole episode, no pumping). If the peak ceiling forces
    loudnorm back to dynamic mode and it still misses, a final gain trim plus limiter closes the gap.
    """
    target = f"I={lufs}:TP={tp}:LRA={lra}"
    err = ffmpeg("-i", str(src), "-af", f"loudnorm={target}:print_format=json", "-f", "null", "-")
    m = json.loads(err[err.rfind("{"):err.rfind("}") + 1])
    measured = (f"measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}:"
                f"measured_thresh={m['input_thresh']}:offset={m['target_offset']}")
    ffmpeg("-i", str(src), "-af", f"loudnorm={target}:{measured}:linear=true,aresample=48000",
           "-c:v", "copy", "-c:a", "pcm_s16le", str(dst))
    got, peak = loudness(dst)
    # Trim when the level missed, and limit whenever the peaks overshoot (ep004 hit -14.3 LUFS but peaked at
    # +1.3 dBTP after the share encode, and the old code only limited on a level miss). The limiter works on
    # sample peaks and the AAC encode adds inter-sample overshoot, so it sits 1 dB under the true-peak target.
    if got != float("-inf") and (abs(got - lufs) > 0.5 or peak > tp):
        trimmed = dst.with_name(dst.stem + ".trim" + dst.suffix)
        gain = lufs - got if abs(got - lufs) > 0.5 else 0.0
        ceiling = 10 ** ((tp - 1.0) / 20)
        ffmpeg("-i", str(dst), "-af", f"volume={gain:.2f}dB,alimiter=limit={ceiling:.4f}:level=disabled",
               "-c:v", "copy", "-c:a", "pcm_s16le", str(trimmed))
        trimmed.replace(dst)
    return dst


def black_segments(path: Path, min_seconds: float = 0.3) -> list[tuple[float, float]]:
    err = ffmpeg("-i", str(path), "-vf", f"blackdetect=d={min_seconds}:pix_th=0.10", "-an", "-f", "null", "-")
    return [(float(a), float(b)) for a, b in re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", err)]


def freeze_segments(path: Path, min_seconds: float = 1.0) -> list[tuple[float, float]]:
    err = ffmpeg("-i", str(path), "-vf", f"freezedetect=n=0.003:d={min_seconds}", "-an", "-f", "null", "-")
    starts = [float(x) for x in re.findall(r"freeze_start: ([\d.]+)", err)]
    ends = [float(x) for x in re.findall(r"freeze_end: ([\d.]+)", err)]
    if len(ends) < len(starts):  # frozen through to the end of the file
        ends.append(probe(path).duration)
    return list(zip(starts, ends))


def frame_strip(path: Path, out: Path, every_seconds: float = 2, width: int = 180) -> Path:
    """One image of evenly spaced frames, for quick human or judge review."""
    n = max(1, int(probe(path).duration // every_seconds))
    ffmpeg("-i", str(path), "-vf", f"fps=1/{every_seconds},scale={width}:-1,tile={n}x1", "-frames:v", "1", str(out))
    return out
