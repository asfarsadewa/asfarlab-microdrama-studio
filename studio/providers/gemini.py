"""Gemini providers: the QC judge (vision + audio), text-to-speech and Lyria music."""
from __future__ import annotations

import base64
import json
import mimetypes
import subprocess
import wave
from pathlib import Path
from typing import Any

from .base import Result
from .http import gemini_key, request

API = "https://generativelanguage.googleapis.com/v1beta/models"
INLINE_LIMIT = 18 * 1024 * 1024  # stay under the 20 MB inline request cap


def _generate(model: str, body: dict) -> dict:
    return request("POST", f"{API}/{model}:generateContent", body,
                   headers={"x-goog-api-key": gemini_key()}, timeout=600)


def _proxy_for_judging(path: Path) -> Path:
    """Judges don't need full resolution: a 480p proxy keeps requests small and fast."""
    if path.suffix.lower() not in (".mp4", ".mov", ".mkv") or path.stat().st_size < INLINE_LIMIT // 3:
        return path
    proxy = path.with_name(path.stem + ".judge.mp4")
    if not proxy.exists() or proxy.stat().st_mtime < path.stat().st_mtime:
        subprocess.run(["ffmpeg", "-nostdin", "-y", "-v", "error", "-i", str(path), "-vf", "scale=-2:854",
                        "-c:v", "libx264", "-crf", "28", "-preset", "veryfast", "-c:a", "aac", "-b:a", "96k", str(proxy)],
                       check=True, timeout=300)
    return proxy


class GeminiJudge:
    def __init__(self, model: str):
        self.model = model

    def ask(self, task: str, prompt: str, media: list[Path], expected: dict[str, Any]) -> dict[str, Any]:
        parts: list[dict] = []
        for p in media:
            p = _proxy_for_judging(p)
            data = p.read_bytes()
            if len(data) > INLINE_LIMIT:
                raise ValueError(f"{p} is {len(data) / 1e6:.1f} MB, too large to send inline for judging")
            mime = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
            parts.append({"inlineData": {"mimeType": mime, "data": base64.b64encode(data).decode()}})
        parts.append({"text": prompt})
        body = {"contents": [{"role": "user", "parts": parts}],
                "generationConfig": {"responseMimeType": "application/json", "temperature": 0}}
        resp = _generate(self.model, body)
        text = resp["candidates"][0]["content"]["parts"][0]["text"]
        return json.loads(text)


class GeminiTTS:
    """Fixed prebuilt voice per character keeps a voice identical across hundreds of episodes."""

    def __init__(self, model: str):
        self.model = model

    def speak(self, text: str, voice: str, style: str, language: str, out: Path) -> Result:
        # A bracketed style tag gives one clean take. Natural-language instructions ("Say in X: ...")
        # made the model perform the line twice, in two voices, in 4 of 4 trials (2026-12-08).
        instruction = f"[Style: {style.strip() or 'natural delivery'}, speaking {language}]\n{text}"
        body = {"contents": [{"role": "user", "parts": [{"text": instruction}]}],
                "generationConfig": {"responseModalities": ["AUDIO"],
                                     "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}}}}
        resp = _generate(self.model, body)
        part = next(p for p in resp["candidates"][0]["content"]["parts"] if "inlineData" in p)
        pcm = base64.b64decode(part["inlineData"]["data"])
        rate = 24000
        mime = part["inlineData"].get("mimeType", "")
        if "rate=" in mime:
            rate = int(mime.split("rate=")[1].split(";")[0])
        out.parent.mkdir(parents=True, exist_ok=True)
        with wave.open(str(out), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(pcm)
        return Result(path=out, units=len(text), unit="characters", usd=0.0, model=self.model)


LYRIA_USD_PER_SONG = 0.08  # listed price for a full song (30 s to 3 min), lyria-3.5, 2026-12


class LyriaMusic:
    """Lyria through generateContent: a text brief in, an MP3 (and the lyrics it sang) out."""

    def __init__(self, model: str):
        self.model = model

    def compose(self, prompt: str, out: Path) -> Result:
        body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}]}
        # one paid generation: never re-send after a timeout (the first may have been accepted)
        resp = request("POST", f"{API}/{self.model}:generateContent", body,
                       headers={"x-goog-api-key": gemini_key()}, timeout=900,
                       retry_status={429, 503}, retry_network=False)
        parts = resp["candidates"][0]["content"]["parts"]
        audio = next((p for p in parts if "inlineData" in p), None)
        if audio is None:
            raise ValueError(f"{self.model} returned no audio: {json.dumps(resp)[:500]}")
        mime = audio["inlineData"].get("mimeType", "audio/mpeg")
        out = out.with_suffix(".wav" if "wav" in mime else ".mp3")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(base64.b64decode(audio["inlineData"]["data"]))
        lyrics = "\n".join(p["text"] for p in parts if "text" in p).strip()
        return Result(path=out, units=1, unit="songs", usd=LYRIA_USD_PER_SONG, model=self.model,
                      meta={"lyrics": lyrics, "mime": mime})
