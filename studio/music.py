"""Songs: a brief in music/<id>.yaml, candidates in renders/<series>/music/, a person picks one.

Like reference sheets, songs belong to the library, not to an episode: they are billed to "library" in the ledger.
"""
from __future__ import annotations

from pathlib import Path

import yaml

from . import media
from .project import Project, ProjectError
from .providers.base import MusicGen, Result
from .schema import Song


def load_song(project: Project, song_id: str) -> Song:
    path = project.root / "music" / f"{song_id}.yaml"
    if not path.exists():
        raise ProjectError(f"no song brief at {path}")
    return Song.model_validate(yaml.safe_load(path.read_text()))


def prompt(project: Project, song: Song) -> str:
    """Style first, then who sings, then the tagged lyrics: the order Lyria follows best."""
    out = [f"{song.style.strip()}", f"Length: about {song.seconds // 60}:{song.seconds % 60:02d}."]
    if song.singers:
        out.append("Vocals: " + "; ".join(f"{project.cast[c].name if c in project.cast else c}: {v}"
                                          for c, v in song.singers.items()) + ".")
    if song.lyrics.strip():
        # Fidelity lines (from mini-mv-studio): without them Lyria dropped a bridge and swapped chorus lines.
        out.append("The bracket labels are silent. Sing the words exactly as written, every line in full, in the "
                   "supplied order, including the repeated lines. Do not add, skip, repeat or change any word.")
        out.append(f"Lyrics, sung exactly as written:\n{song.lyrics.strip()}")
    else:
        out.append("Instrumental, no vocals.")
    return "\n\n".join(out)


def generate(project: Project, music: MusicGen, song_id: str, folder: Path | None = None) -> Result:
    song = load_song(project, song_id)
    folder = folder or project.renders / project.series.id / "music"
    n = 1
    while any(folder.glob(f"{song.id}-candidate{n}.*")):
        n += 1
    res = music.compose(prompt(project, song), folder / f"{song.id}-candidate{n}.mp3")
    if res.meta.get("lyrics"):
        res.path.with_suffix(".lyrics.txt").write_text(res.meta["lyrics"] + "\n")
    res.meta["seconds"] = media.probe(res.path).duration
    res.meta["too_long"] = res.meta["seconds"] > song.max_seconds
    return res
