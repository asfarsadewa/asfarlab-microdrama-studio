"""Language packs: what the studio knows about a dialogue language.

Every language goes through the same pipeline. A pack adds what the models get wrong about that language:
- `suggest_say`: the spoken form for the voices when the written form misleads them (a line's `say:`).
- `phonetic`: a spelling to compare a transcript in, when a transcriber writes what it hears.
- `negations`: words whose loss reverses a line's meaning (a dropped one fails the line).
- `tells`: words of a neighbouring language the models slip into (a warning for the reviewer).
- `subtitle_note`: what a subtitle translator must carry over (terms of address, speech levels).

A language without a pack gets the neutral one: lines are spoken as written and compared as written.
Add a pack as `studio/languages/<code>.py` exposing `PACK`, and register it in `_PACKS`.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from importlib import import_module
from typing import Callable

NAMES = {"jv": "Javanese (basa Jawa)", "id": "Indonesian (Bahasa Indonesia)", "en": "English",
         "su": "Sundanese", "ms": "Malay", "zh": "Simplified Chinese", "ja": "Japanese", "ko": "Korean"}


@dataclass(frozen=True)
class LanguagePack:
    code: str
    name: str
    suggest_say: Callable[[str], str] = lambda text: text
    phonetic: Callable[[str], str] | None = None
    negations: frozenset[str] = frozenset()
    tells: frozenset[str] = frozenset()
    tells_language: str = ""  # the neighbouring language the tells belong to ("Indonesian")
    tells_example: str = ""    # for the transcriber prompt: "'siapa' for 'sapa'"
    needs_say: bool = False    # lint wants a `say:` on every line (the written form misleads the voices)
    subtitle_note: str = ""    # added to every subtitle translation prompt
    review_note: str = ""      # what the native speaker checks besides naturalness, on the lines sheet
    extra: dict = field(default_factory=dict)


_PACKS = {"jv": "studio.languages.jv"}
_GENERIC_NEGATIONS = {"id": {"tidak", "tak", "bukan", "jangan", "belum"},
                      "en": {"not", "no", "never", "don't", "isn't", "won't", "can't"}}


def language_name(code: str) -> str:
    return NAMES.get(code, code)


def pack(code: str) -> LanguagePack:
    if code in _PACKS:
        return import_module(_PACKS[code]).PACK
    return LanguagePack(code=code, name=language_name(code), negations=frozenset(_GENERIC_NEGATIONS.get(code, ())))
