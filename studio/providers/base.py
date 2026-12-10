"""Provider interfaces. Stages talk to these, never to an API directly."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol


@dataclass
class Result:
    path: Path
    url: str = ""  # remote copy, when the provider hosts one
    request_id: str = ""
    units: float = 0  # what the provider bills on: seconds of video, images, characters...
    unit: str = ""
    usd: float = 0.0  # estimate from the listed price
    model: str = ""
    meta: dict[str, Any] = field(default_factory=dict)


class ImageGen(Protocol):
    def generate(self, prompt: str, refs: list[Path], size: tuple[int, int], out: Path) -> Result: ...


class VideoGen(Protocol):
    def generate(self, prompt: str, image_refs: list[Path], audio_refs: list[Path], seconds: int,
                 resolution: str, aspect_ratio: str, out: Path) -> Result: ...


class TTS(Protocol):
    def speak(self, text: str, voice: str, style: str, language: str, out: Path) -> Result: ...


class MusicGen(Protocol):
    """A whole song (vocals included) from a style brief and lyrics. Result.meta["lyrics"]: what the model sang."""

    def compose(self, prompt: str, out: Path) -> Result: ...


class Judge(Protocol):
    """A multimodal model that answers a QC question with JSON.

    `task` names the question; `expected` carries what the script says should be there, so the
    fake judge in tests can answer without a model.
    """

    def ask(self, task: str, prompt: str, media: list[Path], expected: dict[str, Any]) -> dict[str, Any]: ...


@dataclass
class Providers:
    image: ImageGen
    video: VideoGen
    tts: TTS
    judge: Judge
