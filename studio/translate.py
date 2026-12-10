"""Draft subtitle translations into episodes/epNNN/translations.<lang>.yaml.

The whole episode goes in one request, with speakers, delivery and the series premise, because
line-by-line translation loses tone and who-is-speaking-to-whom (speech levels and terms of
address carry relationships that must survive into the subtitles). Output is a machine draft: lint warns until
a human translator sets `status: reviewed`. Lines already translated and still current are kept,
so a reviewer's edits are never overwritten.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

import yaml

from .project import Project, ProjectError
from .languages import pack
from .prompts import language_name
from .schema import Translations, TranslatedLine, line_key

NOTES = {
    "zh": "Simplified Chinese (mainland usage). Keep sentences short for subtitles. Render honorific speech levels "
          "through word choice (您 vs 你, polite particles), not footnotes.",
    "en": "Natural, concise English subtitles. Keep the source's terms of address where they carry relationship "
          "or status.",
    "id": "Natural Bahasa Indonesia subtitles; keep the source's terms of address.",
}

Ask = Callable[[str], dict]  # prompt -> parsed JSON


def translate_episode(project: Project, ep_id: str, lang: str, ask: Ask, force: bool = False,
                      out_dir: Path | None = None) -> tuple[Path, int]:
    ep = project.episode(ep_id)
    if lang == project.series.dialogue_language:
        raise ProjectError(f"{lang} is the dialogue language; nothing to translate")
    path = (out_dir or project.episode_dir(ep_id)) / f"translations.{lang}.yaml"
    existing = Translations.model_validate(yaml.safe_load(path.read_text(encoding="utf-8"))) if path.exists() \
        else Translations(language=lang)
    if existing.status == "reviewed" and not force:
        raise ProjectError(f"{path.name} is reviewed; re-run with --force to draft over stale or missing lines only")

    todo = []
    for c in ep.clips:
        for sh in c.shots:
            for i, ln in enumerate(sh.lines):
                key = line_key(c.id, sh.id, i)
                cur = existing.lines.get(key)
                if cur and cur.source.strip() == ln.text.strip():
                    continue  # current translation: keep (it may have been edited by a human)
                todo.append({"key": key, "speaker": project.cast[ln.speaker].name, "line": ln.text,
                             "delivery": ln.delivery, "scene": sh.action})
    if not todo:
        return path, 0
    s = project.series
    prompt = (f"You are the subtitle translator for '{s.title}', a vertical family-drama series. Premise: {s.premise}\n"
              f"Episode {ep.number}: {ep.title}. {ep.logline}\n\n"
              f"Translate each line from {language_name(s.dialogue_language)} into {language_name(lang)}. "
              f"{NOTES.get(lang, '')} {pack(s.dialogue_language).subtitle_note} Keep meaning, tone, and subtext; do not explain. Return only JSON: "
              '{"lines":[{"key":"c01/s01/1","text":"..."}]}\n\nLines:\n'
              + json.dumps(todo, ensure_ascii=False, indent=1))
    result = {t["key"]: t["text"] for t in ask(prompt).get("lines", [])}
    missing = [t["key"] for t in todo if not result.get(t["key"], "").strip()]
    if missing:
        raise ProjectError(f"translator returned nothing for {missing}; nothing written")
    by_key = {t["key"]: t for t in todo}
    lines = dict(existing.lines)
    for key, text in result.items():
        if key in by_key:
            lines[key] = TranslatedLine(source=by_key[key]["line"], text=text.strip())
    out = Translations(language=lang, status="machine-draft", reviewer="", lines=dict(sorted(lines.items())))
    path.write_text(yaml.safe_dump(out.model_dump(), allow_unicode=True, sort_keys=False, width=200), encoding="utf-8")
    return path, len(todo)


def gemini_ask(model: str) -> Ask:
    from .providers.gemini import _generate

    def ask(prompt: str) -> dict:
        for attempt in range(3):  # the model now and then returns broken JSON (an unescaped quote); ask again
            resp = _generate(model, {"contents": [{"role": "user", "parts": [{"text": prompt}]}],
                                     "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2}})
            try:
                return json.loads(resp["candidates"][0]["content"]["parts"][0]["text"])
            except json.JSONDecodeError:
                if attempt == 2:
                    raise
        raise AssertionError("unreachable")
    return ask


def fake_ask(lang: str) -> Ask:
    """Offline translator for dry runs: tags each line instead of translating it."""
    def ask(prompt: str) -> dict:
        todo = json.loads(prompt.split("Lines:\n", 1)[1])
        return {"lines": [{"key": t["key"], "text": f"[{lang}] {t['line']}"} for t in todo]}
    return ask
