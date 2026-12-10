"""Production gates: what must be true before money is spent, and before an episode ships.

`readiness()` is the single checklist behind `studio ready` and `studio deliver`. Machines check
what they can (current renders, final resolution, QC); people sign off what only people can
(the script lock, the Javanese, the subtitles, the final cut), and those sign-offs are recorded.
"""
from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from pathlib import Path

from .lint import lint_episode, lint_translations
from .project import Project, ProjectError
from .schema import Episode
from .state import GOOD, file_sha

LOCKED = ("locked", "in-production", "approved", "published")


@dataclass
class Item:
    name: str
    ok: bool
    detail: str


def can_spend(ep: Episode) -> str | None:
    """Why a paid run should not start (None if it may)."""
    if ep.status not in LOCKED:
        return (f"{ep.id} is '{ep.status}'. Paid production needs a locked script (status: locked, locked_by: "
                "the showrunner). For a test render of an unlocked script pass --unlocked.")
    return None


def readiness(project: Project, pipe, ep: Episode, languages: list[str] | None = None) -> list[Item]:
    s = project.series
    langs = [l for l in (languages if languages is not None else s.subtitle_languages) if l != s.dialogue_language]
    m = pipe.manifest(ep)
    items = [Item("script locked", ep.status in LOCKED and bool(ep.locked_by),
                  f"status {ep.status}" + (f", locked by {ep.locked_by}" if ep.locked_by else ", no locked_by")),
             Item(f"{s.dialogue_language} lines reviewed by a native speaker", bool(ep.language_review),
                  ep.language_review or "language_review is empty: the dialogue is still a draft")]
    errors = [i for i in lint_episode(project, ep) if i.level == "error"]
    items.append(Item("script lint", not errors, "; ".join(i.message for i in errors[:3]) or "no errors"))
    plan = pipe.plan(ep, s.format.final_resolution)
    not_ready = [f"{k} {st}" for k, st, _ in plan if st not in GOOD]
    items.append(Item("keyframes and clips current and passed or approved", not not_ready,
                      ", ".join(not_ready[:6]) or f"{len(plan)} artifacts"))
    low = [f"clip/{c.id} {(m.get(f'clip/{c.id}') or {}).get('resolution', 'none')}" for c in ep.clips
           if (m.get(f"clip/{c.id}") or {}).get("resolution") != s.format.final_resolution]
    items.append(Item(f"clips rendered at {s.format.final_resolution}", not low, ", ".join(low) or "all"))
    rec = m.get("episode") or {}
    clip_paths = [(m.get(f"clip/{c.id}") or {}).get("path") for c in ep.clips]
    cut_current = rec.get("clips") == clip_paths and m.files_exist(rec) and bool(rec.get("path"))
    items.append(Item("episode cut from the current clips", cut_current,
                      "yes" if cut_current else "re-run the assemble stage"))
    items.append(Item("final cut signed off", rec.get("status") == "approved",
                      f"approved by {rec.get('approved_by')}" if rec.get("status") == "approved"
                      else "studio approve " + ep.id + " episode --by NAME --role showrunner"))
    meta = project.translations.get(ep.id, {})
    for lang in langs:
        errs = [i.message for i in lint_translations(project, ep, [lang]) if i.level == "error"]
        reviewed = meta.get(lang, {}).get("status") == "reviewed"
        burned = lang in rec.get("languages", [])
        items.append(Item(f"subtitles {lang}", not errs and reviewed and burned,
                          "; ".join(errs) or ("not reviewed (machine draft)" if not reviewed else "")
                          or ("not in the current cut" if not burned else f"reviewed by {meta[lang].get('reviewer')}")))
    return items


def deliver(project: Project, pipe, ep: Episode, by: str, role: str, languages: list[str] | None = None) -> Path:
    """Copy the signed-off master, shares and subtitles into a delivery folder with a manifest."""
    items = readiness(project, pipe, ep, languages)
    blocked = [i for i in items if not i.ok]
    if blocked:
        raise ProjectError("not ready to deliver:\n" + "\n".join(f"  - {i.name}: {i.detail}" for i in blocked))
    m = pipe.manifest(ep)
    rec = m.get("episode")
    out = project.render_dir(ep.id) / "delivery"
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    files = {"master": m.abs(rec["path"])}
    files |= {f"share_{k}": m.abs(v) for k, v in rec.get("shares", {}).items()}
    files |= {f"srt_{k}": m.abs(v) for k, v in rec.get("srts", {}).items()}
    copied = {}
    for name, src in files.items():
        dst = out / src.name
        shutil.copy2(src, dst)
        copied[name] = {"file": dst.name, "sha256": file_sha(dst)}
    meta = project.translations.get(ep.id, {})
    doc = {"series": project.series.title, "episode": ep.number, "title": ep.title, "logline": ep.logline,
           "dialogue_language": project.series.dialogue_language, "subtitles": rec.get("languages", []),
           "script_locked_by": ep.locked_by, "language_review": ep.language_review,
           "subtitle_reviewers": {l: meta.get(l, {}).get("reviewer") for l in rec.get("languages", [])},
           "final_cut_approved_by": rec.get("approved_by"), "delivered_by": by, "role": role, "files": copied}
    (out / "delivery.json").write_text(json.dumps(doc, indent=1, ensure_ascii=False))
    project.decisions(ep.id).add(episode=ep.id, artifact="episode", decision="deliver", by=by, role=role,
                                 file_sha=copied["master"]["sha256"])
    return out
