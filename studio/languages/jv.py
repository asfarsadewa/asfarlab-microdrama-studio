"""Javanese is written one way and said another. The script and subtitles keep the written form
(*naga*, *sapa*, *kaya*); voices (Gemini TTS, HappyWan) get the spoken form in a line's `say:`,
because they read written Javanese with Indonesian vowels and butcher it.

`suggest_say` drafts that spoken form with the main rule, the *a* that is said as *å* ("o"): an open
final syllable's *a*, and the *a* before it when that syllable is open too (naga → nogo, dijaga →
dijogo, kaya → koyo). It is a suggestion: dialects and exceptions differ, and a native speaker approves
each `say:` (it shows on the `studio lines` sheet)."""
from __future__ import annotations

import re
import unicodedata

from . import LanguagePack

_WORD = re.compile(r"[A-Za-zÀ-ÿ]+")
# Words said as written despite the rule. Add to this as the native speaker corrects suggestions.
KEEP = {"ora"}  # a native speaker: "ora" is said as written
# Words whose spoken form the rule cannot derive (é/è are not written in everyday Javanese).
SAID = {"mengko": "mêngko"}  # e pepet. The video model still said it wrong: prefer another word


def _respell(w: str) -> str:
    low = w.lower()
    if low in SAID:
        said = SAID[low]
        return said[0].upper() + said[1:] if w[0].isupper() else said
    if low in KEEP or len(low) < 2 or not low.endswith("a") or low[-2] in "aeiouéè":
        return w
    out = list(w)
    out[-1] = "o" if w[-1].islower() else "O"
    # the a before: open syllable means one consonant (or ng/ny digraph) between it and the final a
    m = re.search(r"a(ng|ny|[^aeiouéè])a$", low)
    if m:
        i = m.start()
        out[i] = "o" if w[i].islower() else "O"
    return "".join(out)


def suggest_say(text: str) -> str:
    return _WORD.sub(lambda m: _respell(m.group(0)), text)


# --- Comparing what was heard -----------------------------------------------------------------
# A transcriber writes what it hears, so compare in a phonetic spelling: a word-final open "a" is said "o"
# (and so is the "a" before it: apa -> "opo", sapa -> "sopo"), "dh"/"th" are retroflex d/t, and é/è are
# both "e". The script is never "corrected" to match.

def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).lower()
    text = re.sub(r"[^\w\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def phonetic(text: str) -> str:
    words = []
    for w in _norm(text).split():
        w = w.replace("dh", "d").replace("th", "t")
        w = re.sub(r"[éèêë]", "e", w)
        if w.endswith("a") and len(w) > 1:
            w = re.sub(r"a([^aeiouo]*)a$", r"o\1o", w) if re.search(r"a[^aeiou]*a$", w) else w[:-1] + "o"
        words.append(w)
    return " ".join(words)


_NEG = {"ora", "ra", "dudu", "aja", "ojo", "durung", "ogah", "mboten", "boten", "sanes", "dereng", "sampun", "ampun", "tan"}
# Indonesian words the voice and video models substitute for Javanese ones (some are shared by both languages,
# so a tell only warns the reviewer).
TELLS = {"siapa", "tidak", "bukan", "sudah", "kamu", "saya", "belum", "jangan", "itu", "mau", "pergi",
         "bilang", "gimana", "kenapa", "sekarang", "dengan", "bapak", "ibu", "anak", "air"}

PACK = LanguagePack(
    code="jv", name="Javanese (basa Jawa)", suggest_say=suggest_say, phonetic=phonetic,
    negations=frozenset(_NEG | {phonetic(w) for w in _NEG}), tells=frozenset(TELLS),
    tells_language="Indonesian", tells_example="'siapa' for 'sapa' or 'tidak' for 'ora'", needs_say=True,
    review_note=", in the right speech level (ngoko or krama) for who is speaking to whom, and free of Indonesian",
    subtitle_note="The source is Javanese. Carry its speech levels (ngoko, krama) through word choice, not "
                  "footnotes. Keep Javanese terms of address (Mbok, Nyai, Ki, Mas) where they carry relationship "
                  "or status.")
