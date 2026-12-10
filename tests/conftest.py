from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from studio.providers.fake import _png

SERIES = {
    "id": "mini", "title": "Mini Series", "premise": "A test series.", "dialogue_language": "jv",
    "subtitle_languages": ["en", "zh"], "style": "Naturalistic, 35mm.",
    "format": {"episode_seconds": [6, 20], "clip_seconds": [2, 45], "hook_seconds": 5},
    "qc": {"max_attempts": 2},
    "budget": {"per_episode_usd": 5.0},
    "threads": [{"id": "father", "question": "Who is Arga's father?"}, {"id": "lamp", "question": "What is the lamp?"}],
}
CAST = {
    "arga": {"id": "arga", "name": "Arga", "role": "the rejected son", "age": 24, "look": "lean, burn-scarred forearms",
             "wardrobe": {"work": "faded green work shirt", "formal": "borrowed black batik"}, "sheet": "cast/sheets/arga.png"},
    "marni": {"id": "marni", "name": "Nyai Marni", "role": "the widow", "age": 70, "look": "tiny, silver bun",
               "wardrobe": {"home": "brown kebaya"}, "sheet": "cast/sheets/marni.png",
               "voice": {"provider": "gemini-tts", "voice": "Sulafat", "style": "warm, slow"}},
}
LOCATION = {"id": "warung", "name": "Nyai Marni's warung", "look": "bamboo stall by the swamp", "sheet": "locations/sheets/warung.png"}
EPISODE = {
    "number": 1, "title": "Arrival", "logline": "Arga comes home.", "hook": "A stranger walks out of the swamp.",
    "cliffhanger": "The widow knows his name.",
    "threads": [{"thread": "father", "beat": "open"}],
    "clips": [
        {"id": "c01", "location": "warung", "wardrobe": {"arga": "work", "marni": "home"},
         "shots": [{"id": "s01", "seconds": 3, "camera": "wide", "action": "Arga walks out of the mist.",
                    "characters": ["arga"], "keyframe": True},
                   {"id": "s02", "seconds": 3, "camera": "close", "action": "Marni looks up.", "characters": ["arga", "marni"],
                    "lines": [{"who": "marni", "text": "Kowe wis bali.", "translation": {"en": "You came back."}}]}]},
        {"id": "c02", "location": "warung", "wardrobe": {"arga": "work"},
         "shots": [{"id": "s01", "seconds": 4, "camera": "medium", "action": "Arga sits.", "characters": ["arga"],
                    "keyframe": True,
                    "lines": [{"who": "arga", "text": "Aku ora kelingan apa-apa.", "translation": {"en": "I remember nothing."}}]}]},
    ],
}


ZH = {"language": "zh", "status": "reviewed", "reviewer": "test",
      "lines": {"c01/s02/1": {"source": "Kowe wis bali.", "text": "你回来了。"},
                "c02/s01/1": {"source": "Aku ora kelingan apa-apa.", "text": "我什么都不记得了。"}}}


def write_series(root: Path, episode: dict | None = None) -> Path:
    s = root / "series" / "mini"
    for d in ("cast/sheets", "locations/sheets", "episodes/ep001"):
        (s / d).mkdir(parents=True, exist_ok=True)
    (s / "series.yaml").write_text(yaml.safe_dump(SERIES, allow_unicode=True))
    for cid, c in CAST.items():
        (s / "cast" / f"{cid}.yaml").write_text(yaml.safe_dump(c, allow_unicode=True))
        _png(s / "cast" / "sheets" / f"{cid}.png", 16, 16, (120, 80, 60))
    (s / "locations" / "warung.yaml").write_text(yaml.safe_dump(LOCATION, allow_unicode=True))
    _png(s / "locations" / "sheets" / "warung.png", 16, 16, (40, 90, 40))
    (s / "episodes" / "ep001" / "episode.yaml").write_text(yaml.safe_dump(episode or EPISODE, allow_unicode=True))
    (s / "episodes" / "ep001" / "translations.zh.yaml").write_text(yaml.safe_dump(ZH, allow_unicode=True))
    return s


@pytest.fixture
def series_dir(tmp_path: Path) -> Path:
    return write_series(tmp_path)
