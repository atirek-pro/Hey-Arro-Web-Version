"""Everything one /api/ask request carries from stage to stage, in memory only."""

from __future__ import annotations

from dataclasses import dataclass, field

from PIL import Image

from server.config import Settings


@dataclass
class AskContext:
    settings: Settings
    image: Image.Image
    png: bytes
    is_sample: bool
    question: str = ""
    language: str = "english"
    transcription: dict | None = None
    segments: list = field(default_factory=list)
    selection: dict | None = None
    plan: dict | None = None
    pointers: dict | None = None
    response: dict | None = None
    # "gemini" or "mock"; switches to "mock" if a Gemini stage fails mid-request.
    mode: str = "mock"
    client: object | None = None
    warning: str | None = None

    @property
    def size(self):
        return self.image.size
