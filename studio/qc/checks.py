"""QC checks. Each returns Check records; an artifact passes when no check fails.

Three layers:
  technical  measured with ffmpeg: duration, resolution, audio, black and frozen frames, loudness, size
  dialogue   a judge model transcribes the clip; each scripted line must be heard (text similarity)
  visual     a judge model scores identity, continuity, shot-list fidelity and artifacts (1-5)
Taste (does the scene work?) is left to the human review step on purpose.
"""
from __future__ import annotations

import difflib
import re
import unicodedata
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from .. import languages, media
from ..schema import QC, Format

RES_HEIGHT = {"480p": 854, "720p": 1280, "1080p": 1920}  # portrait 9:16 long edge


@dataclass
class Check:
    name: str
    ok: bool
    detail: str = ""
    severity: str = "fail"  # "fail" blocks; "warn" is reported but does not block

    def as_dict(self) -> dict:
        return asdict(self)


def passed(checks: list[Check]) -> bool:
    return all(c.ok or c.severity == "warn" for c in checks)


def normalise(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).lower()
    text = re.sub(r"[^\w\s]", " ", text)  # keeps letters with diacritics (é, è)
    return re.sub(r"\s+", " ", text).strip()


def similarity(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, normalise(a), normalise(b)).ratio()


def line_similarity(script: str, heard: str, language: str) -> float:
    """Text similarity, or the language pack's phonetic similarity when that is higher (a transcriber writes
    what it hears; Javanese *sapa* comes back as "sopo")."""
    raw = similarity(script, heard)
    ph = languages.pack(language).phonetic
    return raw if ph is None else max(raw, difflib.SequenceMatcher(None, ph(script), ph(heard)).ratio())


# Dropping a negation reverses the meaning ("Aku dudu naga" -> "Aku naga") while text similarity stays
# above 0.9, so a missing negation fails the line outright.
def _negations(text: str, language: str) -> int:
    p = languages.pack(language)
    return sum(1 for w in normalise(text).split() if w in p.negations or (p.phonetic and p.phonetic(w) in p.negations))


def check_line(name: str, script: str, heard: str, minimum: float, language: str) -> list[Check]:
    sim = line_similarity(script, heard, language)
    out = [Check(name, sim >= minimum, f"{sim:.2f} similar; heard {heard!r}")]
    if _negations(heard, language) < _negations(script, language):
        out.append(Check(f"{name}_negation", False, f"a negation was dropped (meaning reversed): heard {heard!r}"))
    p = languages.pack(language)
    tells = sorted({w for w in normalise(heard).split() if w in p.tells} - set(normalise(script).split()))
    if tells:
        out.append(Check(f"{name}_{p.tells_language.lower() or 'other'}", False,
                         f"{p.tells_language} words where the script has {p.name}: {tells}", severity="warn"))
    return out


def align(scripted: list[str], segments: list[dict], language: str) -> list[tuple[int, int, float] | None]:
    """Match each scripted line, in order, to one heard segment or up to three consecutive ones (models often
    split a line at a pause; ep005's "Mendak iki… Pat likur taun. Emas ora iso ijo." came back as three).
    Returns (first segment, last segment, similarity) or None per line."""
    out, j = [], 0
    for text in scripted:
        best = None
        for k in range(j, min(j + 4, len(segments))):
            for span in (1, 2, 3):
                if k + span > len(segments):
                    continue
                heard = " ".join(seg.get("heard", "") for seg in segments[k:k + span])
                sim = line_similarity(text, heard, language)
                if best is None or sim > best[2] + 0.02:
                    best = (k, k + span - 1, sim)
        if best and best[2] >= 0.5:
            out.append(best)
            j = best[1] + 1
        else:
            out.append(None)
    return out


def technical_clip(path: Path, expected_seconds: float, resolution: str, qc: QC) -> list[Check]:
    p = media.probe(path)
    out = [Check("duration", abs(p.duration - expected_seconds) <= qc.duration_tolerance,
                 f"{p.duration:.2f}s, expected {expected_seconds:.1f}s ±{qc.duration_tolerance}"),
           Check("audio", p.has_audio, "audio track present" if p.has_audio else "no audio track"),
           Check("resolution", max(p.width, p.height) >= RES_HEIGHT.get(resolution, 0) * 0.98,
                 f"{p.width}x{p.height} for {resolution}", severity="warn")]
    # black: allow a cut to black at the very end (a common ending); flag black anywhere else
    blacks = [(a, b) for a, b in media.black_segments(path) if b < p.duration - 0.25 and b - a > qc.max_black_seconds]
    out.append(Check("black_frames", not blacks, "none" if not blacks else f"black at {blacks}"))
    frozen = [(a, b) for a, b in media.freeze_segments(path) if b - a > qc.max_freeze_seconds]
    out.append(Check("frozen_frames", not frozen, "none" if not frozen else f"frozen at {frozen}", severity="warn"))
    return out


EXTRA_SPEECH_FAIL_WORDS = 4  # unscripted speech this long fails the take (it gets re-rolled)


def dialogue(heard: dict[str, Any], scripted: list[str], qc: QC, language: str = "",
             speakers: list[str] | None = None) -> tuple[list[Check], list[dict]]:
    """Compare a blind transcription (the judge never sees the script) with the script.

    `heard` is {"segments": [{"start", "end", "speaker", "heard"}], "other_language_words": [...]}.
    Returns checks and per-line timings for subtitles.
    """
    segments = sorted((s for s in heard.get("segments", []) if s.get("heard")), key=lambda s: float(s["start"]))
    matches = align(scripted, segments, language)
    checks, timed, used = [], [], set()
    for i, (text, m) in enumerate(zip(scripted, matches)):
        if m is None:
            checks.append(Check(f"line{i + 1}", False, f"not spoken: {text!r}"))
            continue
        a, b, _ = m
        used.update(range(a, b + 1))
        said = " ".join(seg["heard"] for seg in segments[a:b + 1])
        checks += check_line(f"line{i + 1}", text, said, qc.line_min_similarity, language)
        timed.append({"idx": i, "start": float(segments[a]["start"]), "end": float(segments[b]["end"]),
                      "similarity": round(line_similarity(text, said, language), 3),
                      "speaker": segments[a].get("speaker", "")})
    if speakers:  # same speaker label for lines by the same character, different for different characters
        label: dict[str, str] = {}
        for t in timed:
            who, got = speakers[t["idx"]], t["speaker"]
            if not got:
                continue
            if who in label and label[who] != got:
                checks.append(Check(f"line{t['idx'] + 1}_speaker", False,
                                    f"{who}'s line sounds like a different voice ({got} vs {label[who]})", severity="warn"))
            elif who not in label and got in label.values():
                other = next(k for k, v in label.items() if v == got)
                checks.append(Check(f"line{t['idx'] + 1}_speaker", False,
                                    f"{who}'s line is spoken in {other}'s voice", severity="warn"))
            label.setdefault(who, got)
    extra = [seg["heard"] for k, seg in enumerate(segments) if k not in used]
    if extra:
        # A stray word or two (a murmur, a name) is a note; a sentence nobody wrote is a broken take: ep004 c01
        # shipped invented phone-video speech in no real language because this was only ever a warning.
        words = sum(len(x.split()) for x in extra)
        checks.append(Check("extra_dialogue", False, f"unscripted speech ({words} words): {extra}",
                            severity="fail" if words >= EXTRA_SPEECH_FAIL_WORDS else "warn"))
    return checks + _slips(heard), timed


def voice_line(heard: dict[str, Any], text: str, seconds: float, qc: QC, language: str = "") -> list[Check]:
    """One TTS line: right words, one voice, and not padded or doubled (a known TTS failure)."""
    words = max(1, len(text.split()))
    max_secs = words * 0.9 + 1.5  # even slow, dramatic delivery stays under this
    return check_line("voice_text", text, heard.get("heard", ""), qc.line_min_similarity, language) + [
            Check("voice_speakers", int(heard.get("speakers", 1)) == 1, f"{heard.get('speakers')} voice(s)"),
            Check("voice_length", seconds <= max_secs, f"{seconds:.1f}s for {words} words (max {max_secs:.1f}s)")] + \
        _slips(heard)


def _slips(result: dict[str, Any]) -> list[Check]:
    """Language slips and ad-libs: warnings for the native-speaker reviewer, never auto-fails."""
    out = []
    other = [w for w in result.get("other_language_words", []) if w]
    if other:
        out.append(Check("language_slip", False, f"not in the dialogue language: {other}", severity="warn"))
    adlibs = [w for w in result.get("ad_libs", []) if w]
    if adlibs:
        out.append(Check("ad_lib", False, f"added: {adlibs}", severity="warn"))
    return out


def flatten_scores(result: dict[str, Any], keys: list[str]) -> dict[str, float]:
    """{"identity": {"arga": 5, "marni": 2}} becomes identity_arga 5, identity_marni 2: one
    character drifting must not be averaged away by the others."""
    vals: dict[str, float] = {}
    if isinstance(result, list):  # the judge sometimes wraps its one JSON object in a list
        result = next((r for r in result if isinstance(r, dict)), {})
    for k in keys:
        v = result.get(k, 0)
        if isinstance(v, dict):
            vals.update({f"{k}_{who}": float(x) for who, x in v.items()})  # {} = nobody in shot: not scored
        else:
            vals[k] = float(v or 0)
    return vals


def scores(result: dict[str, Any], keys: list[str], minimum: float, label: str) -> list[Check]:
    vals = flatten_scores(result, keys)
    mean = sum(vals.values()) / len(vals)
    worst = min(vals, key=vals.get)
    problems = "; ".join(result.get("problems", []))[:400]
    out = [Check(f"{label}_score", mean >= minimum,
                 f"mean {mean:.1f} (min {minimum}); " + ", ".join(f"{k} {v:.0f}" for k, v in vals.items())
                 + (f"; problems: {problems}" if problems else ""))]
    if vals[worst] <= 2:  # one disastrous dimension sinks the take even if the mean is fine
        out.append(Check(f"{label}_{worst}", False, f"{worst} scored {vals[worst]:.0f}/5"))
    return out


def share_cap_mb(fmt: Format, qc: QC, max_seconds: float | None) -> float:
    """The share-file cap, scaled by an episode's own length exception, so a longer episode keeps the same
    bitrate instead of being squeezed (ep005, 148s, could not fit 10 MB at any CRF)."""
    hi = fmt.episode_seconds[1]
    return qc.share_max_mb * max(1.0, (max_seconds or hi) / hi)


def episode_final(path: Path, fmt: Format, qc: QC, share: bool, max_seconds: float | None = None) -> list[Check]:
    p = media.probe(path)
    lo, hi = fmt.episode_seconds
    hi = max_seconds or hi  # the showrunner's exception for this episode
    lufs, peak = media.loudness(path)
    out = [Check("episode_length", lo - 3 <= p.duration <= hi + 6, f"{p.duration:.1f}s (format {lo:.0f}-{hi:.0f}s plus cards)"),
           Check("loudness", abs(lufs - qc.loudness_lufs) <= qc.loudness_tolerance, f"{lufs:.1f} LUFS, target {qc.loudness_lufs}"),
           Check("true_peak", peak <= qc.true_peak_max + 0.5, f"{peak:.1f} dBTP, max {qc.true_peak_max}"),
           Check("audio", p.has_audio, "present" if p.has_audio else "missing")]
    if share:
        mb = p.size_bytes / 1e6
        cap = share_cap_mb(fmt, qc, max_seconds)
        out.append(Check("share_size", mb <= cap, f"{mb:.1f} MB, max {cap:.1f}"))
    return out


# Reading speed and length limits for phone subtitles (in line with common streaming style guides).
SUB_LIMITS = {"zh": (9.0, 32), "ja": (8.0, 32), "ko": (12.0, 32)}  # chars/second, chars per cue
SUB_DEFAULT = (20.0, 84)


def subtitles(cues: list, languages: list[str]) -> list[Check]:
    """Warn on cues too fast to read or too long for two lines; the subtitler shortens them."""
    out = []
    for lang in languages:
        cps_max, len_max = SUB_LIMITS.get(lang, SUB_DEFAULT)
        fast, long_ = [], []
        for c in cues:
            text = c.translations.get(lang, "")
            chars = len(re.sub(r"\s+", "" if lang in SUB_LIMITS else " ", text))
            secs = max(0.1, c.end - c.start)
            if chars / secs > cps_max:
                fast.append(f"{c.start:.1f}s {chars / secs:.0f} cps")
            if chars > len_max:
                long_.append(f"{c.start:.1f}s {chars} chars")
        if fast:
            out.append(Check(f"subs_{lang}_reading_speed", False, f"over {cps_max:.0f} chars/s: {fast}", severity="warn"))
        if long_:
            out.append(Check(f"subs_{lang}_length", False, f"over {len_max} chars: {long_}", severity="warn"))
    return out
