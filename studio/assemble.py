"""Cut an episode: clips + subtitles + title/end cards + music bed -> master and share files."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from . import media
from .schema import Episode, Series

FONT_DIR = Path("/usr/share/fonts/opentype/inter")
FONT_BLACK = FONT_DIR / "Inter-Black.otf"
FONT_SEMI = FONT_DIR / "Inter-SemiBold.otf"
W, H, FPS = 720, 1280, 24
SUB_FONTS = {"zh": "WenQuanYi Zen Hei", "ja": "WenQuanYi Zen Hei", "ko": "WenQuanYi Zen Hei"}  # CJK needs CJK glyphs  # working format; the master can be re-run at 1080p later


@dataclass
class TimedLine:
    start: float  # seconds from the start of the clip
    end: float
    text: str  # dialogue language
    translations: dict[str, str]  # language code -> subtitle text


MIN_CUE, CUE_GAP = 1.2, 0.08


def clamp_cues(cues: list[TimedLine]) -> list[TimedLine]:
    """Short lines stay up long enough to read, but never overlap the next cue (two stacked
    subtitles at once read as noise on a phone)."""
    cues = sorted(cues, key=lambda c: c.start)
    out = []
    for i, c in enumerate(cues):
        end = max(c.end, c.start + MIN_CUE)
        if i + 1 < len(cues):
            end = min(end, cues[i + 1].start - CUE_GAP)
        out.append(TimedLine(c.start, max(end, c.start + 0.3), c.text, c.translations))
    return out


def fit_font(text: str, size: int, width: int = W - 80, em: float = 0.62) -> int:
    """Largest font size (up to `size`) at which a one-line title fits inside the safe width."""
    return max(24, min(size, int(width / (em * max(1, len(text))))))


def _ts(t: float) -> str:
    h, r = divmod(max(t, 0.0), 3600)
    m, s = divmod(r, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def _ass_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("{", "(").replace("}", ")").replace("\n", " ")


CJK_SIZE = 40
CJK_LINE_CHARS = 15  # a CJK glyph is about one em wide: 15 at 40px fit inside the 600px between the margins


def wrap_cjk(text: str, limit: int = CJK_LINE_CHARS) -> str:
    """Break a CJK subtitle into lines libass can show: with no spaces it never wraps on its own, and
    ep005's zh share ran a 26-character line off both edges. Breaks after punctuation where it can."""
    import re
    clauses = [c for c in re.split(r"(?<=[。，！？；：、…」』）])", text.strip()) if c]
    lines: list[str] = []
    for c in clauses:
        n = -(-len(c) // limit)  # lines this clause needs on its own
        step = -(-len(c) // n)  # split it evenly: no one-character orphan line
        for piece in (c[i:i + step] for i in range(0, len(c), step)):
            if lines and len(lines[-1]) + len(piece) <= limit:
                lines[-1] += piece
            else:
                lines.append(piece)
    return r"\N".join(lines)


def write_ass(lines: list[TimedLine], lang: str, out: Path) -> Path:
    """Two lines per cue: the spoken original (small, yellow) above the translation (large, white)."""
    font = SUB_FONTS.get(lang, "Inter")
    size = CJK_SIZE if lang in SUB_FONTS else 40
    hdr = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: TR,{font},{size},&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,1,0,0,0,100,100,0,0,1,4,1,2,60,60,200,1
Style: OR,Inter,29,&H003FD2FF,&H003FD2FF,&H00000000,&H80000000,0,1,0,0,100,100,0,0,1,3,1,2,60,60,{262 if lang in SUB_FONTS else 262},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    # Original and translation are one event, so they stack in order however many lines the translation
    # wraps to (as two events, libass pushed a long translation up past the original).
    orig_style = r"{\rOR}"
    ev = []
    for ln in lines:
        end = ln.end  # already clamped by clamp_cues
        tr = _ass_escape(ln.translations.get(lang, ""))
        if tr and lang in SUB_FONTS:
            tr = wrap_cjk(tr)
        text = f"{orig_style}{_ass_escape(ln.text)}" + (rf"\N{{\rTR}}{tr}" if tr else "")
        ev.append(f"Dialogue: 0,{_ts(ln.start)},{_ts(end)},{'TR' if tr else 'OR'},,0,0,0,,{text}")
    out.write_text(hdr + "\n".join(ev) + "\n", encoding="utf-8")
    return out


def write_srt(lines: list[TimedLine], lang: str, out: Path) -> Path:
    """Sidecar subtitles for platforms that take a file instead of burned-in text."""
    def ts(t: float) -> str:
        ms = int(round(max(t, 0) * 1000))
        h, r = divmod(ms, 3_600_000)
        m, r = divmod(r, 60_000)
        return f"{h:02d}:{m:02d}:{r // 1000:02d},{r % 1000:03d}"
    cues = []
    for n, ln in enumerate(lines, 1):
        body = ln.translations.get(lang, "") if lang != "orig" else ln.text
        cues.append(f"{n}\n{ts(ln.start)} --> {ts(ln.end)}\n{body}\n")
    out.write_text("\n".join(cues), encoding="utf-8")
    return out


def _fp(path: Path | str) -> str:
    """Escape a path for a filter option value (our paths are plain; this covers ' and : in them)."""
    return str(path).replace("\\", "/").replace("'", "\\\\\\'").replace(":", "\\\\:")


def _text(text: str, work: Path, name: str) -> str:
    """drawtext option for literal text: via a file with expansion off, so %, :, ' and \\ print as typed."""
    f = work / f"{name}.txt"
    f.write_text(text, encoding="utf-8")
    return f"textfile={_fp(f)}:expansion=none"


def _normalise_clip(src: Path, out: Path, title: tuple[str, str] | None,
                    mutes: list[tuple[float, float]] | None = None) -> None:
    vf = [f"scale={W}:{H}:force_original_aspect_ratio=decrease", f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2", f"fps={FPS}", "setsar=1"]
    if title:
        fade = "alpha='if(lt(t,2.2),1,max(0,(2.7-t)/0.5))':enable='lt(t,2.7)'"
        vf.append(f"drawtext=fontfile={FONT_BLACK}:{_text(title[0], out.parent, out.stem + '-t1')}:fontsize={fit_font(title[0], 70)}:fontcolor=white:borderw=5:"
                  f"bordercolor=black@0.85:x=(w-tw)/2:y=140:{fade}")
        vf.append(f"drawtext=fontfile={FONT_SEMI}:{_text(title[1], out.parent, out.stem + '-t2')}:fontsize={fit_font(title[1], 36, em=0.55)}:fontcolor=0xFFD23F:borderw=4:"
                  f"bordercolor=black@0.85:x=(w-tw)/2:y=232:{fade}")
    af = ["aresample=48000", "aformat=channel_layouts=stereo"]
    af += [f"volume=0:enable='between(t,{a:.3f},{b:.3f})'" for a, b in (mutes or [])]
    media.ffmpeg("-i", str(src), "-vf", ",".join(vf), "-af", ",".join(af),
                 "-c:v", "libx264", "-crf", "14", "-preset", "fast", "-pix_fmt", "yuv420p", "-c:a", "pcm_s16le", str(out))


def _end_card(text: tuple[str, str], out: Path, seconds: float = 2.0) -> None:
    fade = "alpha='min(1,t/0.4)'"
    media.ffmpeg("-f", "lavfi", "-i", f"color=c=black:s={W}x{H}:r={FPS}:d={seconds}",
                 "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", str(seconds),
                 "-vf", f"drawtext=fontfile={FONT_BLACK}:{_text(text[0], out.parent, 'end1')}:fontsize={fit_font(text[0], 72)}:fontcolor=white:"
                        f"x=(w-tw)/2:y=(h-th)/2-30:{fade},drawtext=fontfile={FONT_SEMI}:{_text(text[1], out.parent, 'end2')}:"
                        f"fontsize={fit_font(text[1], 34, em=0.55)}:fontcolor=0xFFD23F:x=(w-tw)/2:y=(h/2)+50:{fade}",
                 "-c:v", "libx264", "-crf", "14", "-preset", "fast", "-pix_fmt", "yuv420p", "-c:a", "pcm_s16le", str(out))


@dataclass
class Cut:
    master: Path  # clean: no burned-in subtitles
    shares: dict[str, Path]  # language -> phone-size file with that language burned in
    srts: dict[str, Path]  # language -> sidecar subtitle file
    lines: list[TimedLine]  # episode-timeline cues


def _share_encode(src: Path, out: Path, max_mb: float, vf: str | None) -> None:
    # Single-pass CRF with a bitrate cap, stepping CRF up until it fits (two-pass x264 hung on us once).
    for crf in (24, 26, 28, 31):
        media.ffmpeg("-i", str(src), *(["-vf", vf] if vf else []), "-c:v", "libx264", "-preset", "medium",
                     "-crf", str(crf), "-maxrate", "1400k", "-bufsize", "2800k", "-pix_fmt", "yuv420p",
                     "-c:a", "aac", "-b:a", "96k", "-ar", "48000", "-movflags", "+faststart", str(out))
        if out.stat().st_size <= max_mb * 1e6:
            return


# How each scene arrives, in the edit: (picture overlap, sound lead), seconds.
# The picture overlap is a dissolve or dip to black; the sound lead starts the incoming scene's sound
# under the outgoing picture (a J-cut). Both come out of the incoming clip's head handle: clips that
# enter this way are rendered HANDLE seconds longer, with a quiet lead-in before Shot 1, so the
# scene's content still lands on time. Every boundary also gets a short sound crossfade, so room
# tone never clicks off at a cut: most of what makes a cut feel smooth is the sound.
HANDLE = 1.0
TRANSITIONS = {"cut": (0.0, 0.0), "continuous": (0.0, 0.0), "match-cut": (0.0, 0.0),
               "j-cut": (0.0, 0.8), "dissolve": (0.5, 0.5), "fade": (0.6, 0.6)}
NEEDS_HANDLE = {k for k, (ov, lead) in TRANSITIONS.items() if ov or lead}
XFADE_AUDIO = 0.12


def _join(parts: list[Path], transitions: list[str], heads: list[float], out: Path) -> list[float]:
    """Join scenes with their transitions. `heads`: seconds of head handle at the start of each part.
    Returns, per part, the episode time at which that part's media time 0 falls (for subtitles)."""
    durs = [media.probe(p).duration for p in parts]
    zero, vis, trim_at, length = [], [], [], 0.0
    for i, (d, h) in enumerate(zip(durs, heads)):
        ov = min(TRANSITIONS[transitions[i]][0], length) if i else 0.0
        p = max(0.0, h - ov)  # media time where this part's picture starts showing
        v = length - ov  # episode time at which media time p shows
        trim_at.append(p)
        vis.append(v)
        zero.append(v - p)
        length = v + d - p
    ins = sum((["-i", str(p)] for p in parts), [])
    g = [f"[{i}:v]trim=start={trim_at[i]:.3f},setpts=PTS-STARTPTS,fps={FPS},settb=1/{FPS * 1000}[p{i}]"
         for i in range(len(parts))]
    v = "[p0]"
    for i in range(1, len(parts)):
        ov = vis[i - 1] + durs[i - 1] - trim_at[i - 1] - vis[i]  # how much the two pictures overlap
        if ov > 0.01:
            xf = "fadeblack" if transitions[i] == "fade" else "fade"
            g.append(f"{v}[p{i}]xfade=transition={xf}:duration={ov:.3f}:offset={vis[i]:.3f}[v{i}]")
        else:
            g.append(f"{v}[p{i}]concat=n=2:v=1:a=0,settb=1/{FPS * 1000}[v{i}]")
        v = f"[v{i}]"
    for i, (d, h) in enumerate(zip(durs, heads)):
        lead = min(TRANSITIONS[transitions[i]][1], h) if i else 0.0
        a0 = max(0.0, h - lead) if i else 0.0  # media time this part's sound starts
        nxt = transitions[i + 1] if i + 1 < len(parts) else "cut"
        tail = max(XFADE_AUDIO, min(TRANSITIONS[nxt][1], heads[i + 1] if i + 1 < len(parts) else 0.0))
        fade_in = max(XFADE_AUDIO, h - a0) if i else 0.0
        chain = [f"[{i}:a]aresample=48000,aformat=channel_layouts=stereo,atrim=start={a0:.3f},asetpts=PTS-STARTPTS"]
        if fade_in:
            chain.append(f"afade=t=in:d={fade_in:.3f}")
        chain.append(f"afade=t=out:st={max(0.0, d - a0 - tail):.3f}:d={tail:.3f}")
        chain.append(f"adelay={int(round((zero[i] + a0) * 1000))}:all=1")
        g.append(",".join(chain) + f"[a{i}]")
    g.append("".join(f"[a{i}]" for i in range(len(parts))) +
             f"amix=inputs={len(parts)}:normalize=0:duration=longest,atrim=0:{length:.3f}[a]")
    media.ffmpeg(*ins, "-filter_complex", ";".join(g), "-map", v, "-map", "[a]", "-c:v", "libx264", "-crf", "14",
                 "-preset", "fast", "-pix_fmt", "yuv420p", "-c:a", "pcm_s16le", str(out))
    return zero


# Bump when the edit itself changes (mix, encode, cards): cut episodes re-assemble, nothing paid re-renders.
EDIT_VERSION = 4  # 2: two-pass loudness; 3: CJK subtitles wrap; 4: original above translation, always


def cut_episode(series: Series, ep: Episode, clips: list[Path], timed: list[list[TimedLine]], music: Path | None,
                languages: list[str], work: Path, out_dir: Path, share_max_mb: float,
                transitions: list[str] | None = None, heads: list[float] | None = None,
                mutes: list[list[tuple[float, float]]] | None = None) -> Cut:
    """Picture and sound are cut once; each subtitle language is one extra encode on top."""
    work.mkdir(parents=True, exist_ok=True)
    transitions = list(transitions or ["cut"] * len(clips))
    heads = list(heads or [0.0] * len(clips))
    parts = []
    for i, src in enumerate(clips):
        title = (series.title.upper(), f"EPS {ep.number} · {ep.title}") if i == 0 else None
        part = work / f"c{i + 1:02d}.mkv"
        _normalise_clip(src, part, title, (mutes or [])[i] if i < len(mutes or []) else None)
        parts.append(part)
    end = work / "end.mkv"
    _end_card(series.end_card, end)
    parts.append(end)
    joined = work / "joined.mkv"
    starts = _join(parts, transitions + ["fade"], heads + [0.0], joined)
    cues = clamp_cues([TimedLine(l.start + starts[i], l.end + starts[i], l.text, l.translations)
                       for i, lines in enumerate(timed) for l in lines])
    dur = media.probe(joined).duration

    mixed = work / "mixed.mkv"
    if music:
        graph = (f"[0:a]asplit=2[dlg][key];[1:a]aresample=48000,aformat=channel_layouts=stereo,atrim=0:{dur:.3f},"
                 f"volume=0.32,afade=t=out:st={max(0, dur - 2.5):.3f}:d=2.5[bgm];"
                 "[bgm][key]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=400[duck];"
                 "[dlg][duck]amix=inputs=2:duration=first:normalize=0[a]")
        premix = work / "premix.mkv"
        media.ffmpeg("-i", str(joined), "-stream_loop", "-1", "-i", str(music), "-filter_complex", graph,
                     "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "pcm_s16le", str(premix))
    else:
        premix = joined
    media.normalise_loudness(premix, mixed)

    out_dir.mkdir(parents=True, exist_ok=True)
    master = out_dir / f"{ep.id}_master.mp4"
    media.ffmpeg("-i", str(mixed), "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
                 "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart", str(master))
    shares, srts = {}, {}
    srts["orig"] = write_srt(cues, "orig", out_dir / f"{ep.id}.{series.dialogue_language}.srt")
    for lang in languages:
        srts[lang] = write_srt(cues, lang, out_dir / f"{ep.id}.{lang}.srt")
        ass = write_ass(cues, lang, work / f"{lang}.ass")
        shares[lang] = out_dir / f"{ep.id}_share_{lang}.mp4"
        _share_encode(mixed, shares[lang], share_max_mb, f"ass={_fp(ass)}:fontsdir={_fp(FONT_DIR)}")
    return Cut(master, shares, srts, cues)
