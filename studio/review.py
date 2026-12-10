"""A static HTML review page per episode: every keyframe and clip with its QC, ready for a human.

Decisions are recorded with `studio approve|reject <episode> <artifact>`; the page shows the
exact command for each item so review stays fast.
"""
from __future__ import annotations

import html
import os
from pathlib import Path

from .project import Project

STATUS_COLOUR = {"done": "#2f7d32", "approved": "#1b5e20", "needs-review": "#b26a00", "rejected": "#b00020"}


def _rel(path: str, base: Path) -> str:
    return os.path.relpath(path, base)


def _qc_rows(rec: dict) -> str:
    rows = []
    for c in rec.get("qc", []):
        mark = "✓" if c["ok"] else ("!" if c["severity"] == "warn" else "✗")
        rows.append(f"<tr class='{'ok' if c['ok'] else c['severity']}'><td>{mark}</td><td>{html.escape(c['name'])}</td>"
                    f"<td>{html.escape(c['detail'])}</td></tr>")
    return "<table>" + "".join(rows) + "</table>" if rows else ""


def build(project: Project, ep_id: str) -> Path:
    ep = project.episode(ep_id)
    m = project.manifest(ep_id)
    out_dir = project.render_dir(ep_id)
    cards = []
    order = ("voice/", "dialogue/", "keyframe/", "clip/", "episode")
    ordered = [k for prefix in order for k in m.artifacts if k.startswith(prefix)]
    for key in ordered:
        rec = m.artifacts[key]
        status = rec.get("status", "?")
        path = str(m.abs(rec["path"])) if rec.get("path") else ""
        if path and not Path(path).exists():
            media_html = f"<p class='note'>missing on disk: {html.escape(rec['path'])}</p>"
        elif path.endswith(".wav"):
            media_html = f"<audio controls preload='none' src='{html.escape(_rel(path, out_dir))}'></audio>"
        elif path.endswith(".mp4"):
            media_html = f"<video controls preload='metadata' src='{html.escape(_rel(path, out_dir))}'></video>"
        elif path:
            media_html = f"<img loading='lazy' src='{html.escape(_rel(path, out_dir))}'>"
        else:
            media_html = ""
        cmd = f"studio approve {ep_id} {key}  |  studio reject {ep_id} {key} --note \"...\""
        links = " · ".join(f"<a href='{html.escape(_rel(v, out_dir))}'>{html.escape(k)} share</a>"
                           for k, v in ((k, str(m.abs(v))) for k, v in rec.get("shares", {}).items()))
        links += "".join(f" · <a href='{html.escape(_rel(v, out_dir))}'>{html.escape(k)}.srt</a>"
                         for k, v in ((k, str(m.abs(v))) for k, v in rec.get("srts", {}).items()))
        if rec.get("skipped_languages"):
            links += f"<p class='note'>Subtitles skipped (translations not ready): {', '.join(rec['skipped_languages'])}</p>"
        links = f"<p class='links'>{links}</p>" if links else ""
        note = f"<p class='note'>Note: {html.escape(rec['note'])}</p>" if rec.get("note") else ""
        if rec.get("approved_by"):
            note += (f"<p class='note'>Approved by {html.escape(rec['approved_by'])}"
                     f"{' (' + html.escape(rec['approved_role']) + ')' if rec.get('approved_role') else ''}</p>")
        cards.append(f"<section><h2>{html.escape(key)} <span style='background:{STATUS_COLOUR.get(status, '#555')}'>"
                     f"{html.escape(status)}</span></h2>{media_html}{links}{_qc_rows(rec)}{note}<code>{html.escape(cmd)}</code></section>")
    doc = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>{html.escape(project.series.title)} {ep_id} review</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>body{{font:15px/1.45 system-ui,sans-serif;margin:24px;background:#111;color:#eee}}h1{{margin:0 0 4px}}
.meta{{color:#aaa;margin-bottom:20px}}main{{display:grid;grid-template-columns:repeat(auto-fill,minmax(320px,1fr));gap:18px}}
section{{background:#1c1c1c;border-radius:10px;padding:14px}}h2{{font-size:15px;margin:0 0 10px;display:flex;justify-content:space-between;gap:8px}}
h2 span{{font-size:12px;padding:2px 8px;border-radius:10px;color:#fff}}img,video,audio{{width:100%;border-radius:6px;background:#000}}
table{{width:100%;font-size:12px;border-collapse:collapse;margin-top:8px}}td{{padding:3px 4px;vertical-align:top;border-top:1px solid #2a2a2a}}
tr.fail td{{color:#ff8a80}}tr.warn td{{color:#ffcc80}}code{{display:block;margin-top:8px;font-size:11px;color:#8ab4f8;word-break:break-all}}
.note{{color:#ffcc80;font-size:13px}}.links a{{color:#8ab4f8}}</style></head><body>
<h1>{html.escape(project.series.title)}: Episode {ep.number}, {html.escape(ep.title)}</h1>
<div class="meta">{html.escape(ep.logline)}<br>Hook: {html.escape(ep.hook)}<br>Cliffhanger: {html.escape(ep.cliffhanger)}</div>
<main>{''.join(cards) or '<p>Nothing generated yet.</p>'}</main></body></html>"""
    page = out_dir / "review.html"
    page.write_text(doc, encoding="utf-8")
    return page
