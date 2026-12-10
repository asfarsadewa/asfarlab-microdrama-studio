"""Writers' room tools: scaffold a script from the outline, and the native speaker's review sheet."""
from __future__ import annotations

from pathlib import Path

from .project import Project, ProjectError
from . import languages
from .schema import line_key


def scaffold(project: Project, number: int) -> Path:
    """episodes/epNNN/episode.yaml from its outline entry, with the structure filled in and every
    creative choice left as a TODO. Refuses to overwrite."""
    planned = project.outline.get(number)
    if planned is None:
        raise ProjectError(f"episode {number} is not in outline.yaml; agree what it must do there first")
    folder = project.root / "episodes" / f"ep{number:03d}"
    path = folder / "episode.yaml"
    if path.exists():
        raise ProjectError(f"{path} already exists")
    prev = project.episodes.get(f"ep{number - 1:03d}")
    threads = "\n".join(f"  - {{thread: {t.thread}, beat: {t.beat}" + (f", note: {t.note!r}" if t.note else "") + "}"
                        for t in planned.threads) or "  []"
    loc = next(iter(project.locations), "TODO")
    text = f"""# DRAFT ep{number:03d}, scaffolded from outline.yaml{' (entry is still a proposal)' if planned.status != 'approved' else ''}.
# Previous episode's cliffhanger: {prev.cliffhanger if prev else 'n/a'}
# Write it to the method first. Dialogue lines are drafts until a native speaker reviews them.
number: {number}
title: {planned.title or 'TODO'}
status: draft
logline: {planned.logline!r}
hook: TODO (an image and a sound that work muted, inside 4 s)
cliffhanger: {(planned.cliffhanger or 'TODO')!r}
threads:
{threads}
clips:
  - id: c01
    location: {loc}
    time_of_day: TODO
    transition_in: cut
    flow: cuts
    wardrobe: {{}}
    sound: TODO
    shots:
      - id: s01
        seconds: 4
        size: ws
        angle: eye
        move: static
        camera: TODO
        action: TODO
        characters: []
        keyframe: true
"""
    folder.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def lines_sheet(project: Project, ep_id: str, out: Path) -> Path:
    """A markdown sheet for the native-speaker reviewer: every line with who says it to whom, the
    delivery, and the English, with a column for their corrections."""
    ep = project.episode(ep_id)
    lp = languages.pack(project.series.dialogue_language)
    rows = [f"# {project.series.title} {ep_id} ({ep.title}): dialogue review\n",
            f"Reviewer: ______  Date: ______  Language: {project.series.dialogue_language}\n",
            f"Check each line is natural{lp.review_note}. Write corrections in the last column; spell it as it is "
            f"*written* in {lp.name}, not as it sounds. The *spoken* column is what the voices are given (`say:`): check it\n"
            "sounds right read aloud; *(suggested)* means no `say:` is set yet. When done, the producer sets\n"
            "`language_review:` in episode.yaml.\n",
            "| key | speaker → listeners | line (written) | spoken (for the voices) | delivery | English | OK / correction |",
            "|---|---|---|---|---|---|---|"]
    for c in ep.clips:
        for sh in c.shots:
            for i, ln in enumerate(sh.lines):
                who = project.cast[ln.speaker].name
                to = ", ".join(project.cast[x].name if x in project.cast else x
                               for x in (ln.to or [x for x in sh.characters if x != ln.speaker])) or "(alone)"
                cell = lambda t: (t or "").replace("|", "/").replace("\n", " ")  # noqa: E731
                sug = languages.pack(project.series.dialogue_language).suggest_say(ln.text)
                spoken = ln.say or (f"{sug} *(suggested)*" if sug != ln.text else "(as written)")
                rows.append(f"| {line_key(c.id, sh.id, i)} | {who} → {to} | {cell(ln.text)} | {cell(spoken)} | "
                            f"{cell(ln.delivery)} | "
                            f"{cell(ln.translation.get('en'))} |  |")
    out.write_text("\n".join(rows) + "\n", encoding="utf-8")
    return out
