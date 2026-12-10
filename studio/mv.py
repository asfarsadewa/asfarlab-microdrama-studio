"""Music videos: picture cut to an approved song.

The clips are produced by the episode pipeline (keyframes, video, judges, re-rolls, budget guard, manifest),
because a MusicVideo duck-types as an Episode. Only the edit is different: clip sound is muted, the song is
the soundtrack, cuts land on the song times in `cuts:`, and the lyrics are burned in with their subtitles
stacked under them (sung language on top).
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from . import media, music
from .assemble import FONT_BLACK, FPS, SUB_FONTS, H, W, _ass_escape, _fp, _ts
from .project import Project, ProjectError
from .schema import MusicVideo


def song_path(project: Project, mv: MusicVideo) -> Path:
    song = music.load_song(project, mv.song)
    if not song.approved:
        raise ProjectError(f"{mv.id}: song {mv.song!r} has no approved take (set `approved:` in music/{mv.song}.yaml)")
    p = Path(song.approved.split("#")[0].strip())
    return p if p.is_absolute() else project.repo_root / p


def check(project: Project, mv: MusicVideo, song_seconds: float | None = None) -> list[str]:
    """Problems that would waste a paid run or break the edit. Empty means ready."""
    errs = []
    clips = {c.id: c for c in mv.clips}
    for c in mv.clips:
        if c.location not in project.locations:
            errs.append(f"{c.id}: unknown location {c.location!r}")
        for cid in c.characters:
            if cid not in project.cast:
                errs.append(f"{c.id}: unknown character {cid!r}")
            elif cid not in c.wardrobe:
                errs.append(f"{c.id}: no wardrobe chosen for {cid}")
    ats = [k.at for k in mv.cuts]
    if ats != sorted(ats) or len(set(ats)) != len(ats):
        errs.append("cuts: `at` times must rise strictly")
    for i, k in enumerate(mv.cuts):
        if k.clip not in clips:
            errs.append(f"cut {i + 1}: unknown clip {k.clip!r}")
            continue
        end = mv.cuts[i + 1].at if i + 1 < len(mv.cuts) else song_seconds
        if end is not None and k.offset + (end - k.at) > clips[k.clip].seconds + 0.05:
            errs.append(f"cut {i + 1} ({k.clip}): needs {k.offset + end - k.at:.1f}s of clip, "
                        f"the clip is {clips[k.clip].seconds:g}s")
    if mv.cuts and mv.cuts[0].at > 0:
        errs.append("cuts: the first cut must start at 0")
    for cue in mv.lyrics:
        if cue.end <= cue.start:
            errs.append(f"lyric {cue.text!r}: end before start")
        for lang in mv.subtitle_languages:
            if not cue.subs.get(lang):
                errs.append(f"lyric {cue.text!r}: no {lang} subtitle")
    return errs


def _ass(mv: MusicVideo, out: Path) -> Path:
    """Sung line on top (white, bold), then each subtitle language under it, smaller."""
    langs = mv.subtitle_languages
    styles = ["Style: SUNG,Inter,40,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,1,0,0,0,100,100,0,0,1,3,1,2,60,60,"
              f"{150 + 52 * len(langs)},1"]
    for i, lang in enumerate(langs):
        font = SUB_FONTS.get(lang, "Inter")
        styles.append(f"Style: {lang.upper()},{font},{32 if lang in SUB_FONTS else 30},&H00D8F4FF,&H00D8F4FF,"
                      f"&H00000000,&H80000000,0,{0 if lang in SUB_FONTS else 1},0,0,100,100,0,0,1,3,1,2,60,60,"
                      f"{150 + 52 * (len(langs) - 1 - i)},1")
    hdr = (f"[Script Info]\nScriptType: v4.00+\nPlayResX: {W}\nPlayResY: {H}\nWrapStyle: 0\n\n[V4+ Styles]\n"
           "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, "
           "Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
           "MarginL, MarginR, MarginV, Encoding\n" + "\n".join(styles) +
           "\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    fade = r"{\fad(250,250)}"
    ev = []
    for c in mv.lyrics:
        ev.append(f"Dialogue: 0,{_ts(c.start)},{_ts(c.end)},SUNG,,0,0,0,,{fade}{_ass_escape(c.text)}")
        for lang in langs:
            if c.subs.get(lang):
                ev.append(f"Dialogue: 0,{_ts(c.start)},{_ts(c.end)},{lang.upper()},,0,0,0,,{fade}"
                          f"{_ass_escape(c.subs[lang])}")
    out.write_text(hdr + "\n".join(ev) + "\n", encoding="utf-8")
    return out


def _srt(mv: MusicVideo, lang: str, out: Path) -> Path:
    def ts(t: float) -> str:
        ms = int(round(max(t, 0) * 1000))
        h, r = divmod(ms, 3_600_000)
        m, r = divmod(r, 60_000)
        return f"{h:02d}:{m:02d}:{r // 1000:02d},{r % 1000:03d}"
    body = [f"{n}\n{ts(c.start)} --> {ts(c.end)}\n{c.text if lang == 'sung' else c.subs.get(lang, '')}\n"
            for n, c in enumerate(mv.lyrics, 1)]
    out.write_text("\n".join(body), encoding="utf-8")
    return out


@dataclass
class MVCutResult:
    film: Path  # lyrics and subtitles burned in
    clean: Path  # no text but the title card
    srts: dict[str, Path]
    seconds: float


def cut(project: Project, mv: MusicVideo) -> MVCutResult:
    """The edit. Free: reads rendered clips from the manifest and the approved song."""
    song = song_path(project, mv)
    dur = media.probe(song).duration
    errs = check(project, mv, dur)
    if errs:
        raise ProjectError(f"{mv.id}: " + "; ".join(errs))
    m = project.manifest(mv.id)
    work = project.render_dir(mv.id) / "cut"
    work.mkdir(parents=True, exist_ok=True)
    segs = []
    for i, k in enumerate(mv.cuts):
        rec = m.get(f"clip/{k.clip}")
        if not rec or rec.get("status") not in ("done", "approved") or not m.files_exist(rec):
            raise ProjectError(f"{mv.id}: clip {k.clip} is not rendered and passed yet (studio mv run)")
        length = (mv.cuts[i + 1].at if i + 1 < len(mv.cuts) else dur) - k.at
        seg = work / f"seg{i + 1:02d}.mp4"
        # tpad holds the last frame if a take came back a little short; the edit never runs out of picture
        media.ffmpeg("-ss", f"{k.offset:.3f}", "-i", str(m.abs(rec["path"])), "-t", f"{length:.3f}", "-an",
                     "-vf", f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1,fps={FPS},"
                            f"tpad=stop_mode=clone:stop_duration={length:.3f}",
                     "-t", f"{length:.3f}", "-c:v", "libx264", "-crf", "14", "-preset", "fast", "-pix_fmt", "yuv420p",
                     str(seg))
        segs.append(seg)
    lst = work / "segments.txt"
    lst.write_text("".join(f"file '{s.name}'\n" for s in segs))
    picture = work / "picture.mp4"
    media.ffmpeg("-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(picture))

    vf = [f"fade=t=in:st=0:d={mv.fade_in}", f"fade=t=out:st={max(0.0, dur - mv.fade_out):.3f}:d={mv.fade_out}"]
    if mv.title_card:
        text = mv.title_card.replace("\\", "\\\\").replace("'", "’").replace(":", "\\:")
        a = f"min(1\\,max(0\\,(t-{mv.title_at:.3f})/1.2))"
        vf.append(f"drawtext=fontfile={_fp(FONT_BLACK)}:text='{text}':fontsize=84:fontcolor=white:"
                  f"alpha='{a}':x=(w-text_w)/2:y=(h-text_h)/2-60:shadowcolor=black@0.6:shadowx=0:shadowy=4:"
                  f"enable='gte(t\\,{mv.title_at:.3f})'")
    graded = work / "graded.mkv"
    media.ffmpeg("-i", str(picture), "-i", str(song), "-map", "0:v", "-map", "1:a", "-vf", ",".join(vf),
                 "-c:v", "libx264", "-crf", "14", "-preset", "fast", "-pix_fmt", "yuv420p",
                 "-c:a", "pcm_s16le", "-t", f"{dur:.3f}", str(graded))
    mixed = media.normalise_loudness(graded, work / "mixed.mkv")

    out = project.render_dir(mv.id)
    clean = out / f"{mv.id}_clean.mp4"
    media.ffmpeg("-i", str(mixed), "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
                 "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart", str(clean))
    film = out / f"{mv.id}.mp4"
    ass = _ass(mv, work / "lyrics.ass")
    media.ffmpeg("-i", str(mixed), "-vf", f"ass={_fp(ass)}", "-c:v", "libx264", "-preset", "medium", "-crf", "20",
                 "-maxrate", "3000k", "-bufsize", "6000k", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
                 "-ar", "48000", "-movflags", "+faststart", str(film))
    srts = {lang: _srt(mv, lang, out / f"{mv.id}.{lang}.srt") for lang in ["sung", *mv.subtitle_languages]}
    return MVCutResult(film, clean, srts, dur)
