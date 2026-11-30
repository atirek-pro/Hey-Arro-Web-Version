"""Convert browser recordings (webm/opus, ogg, mp4, wav) to 16 kHz mono WAV with ffmpeg.

Everything is written to the request's own temporary directory, which the
pipeline deletes as soon as the answer is ready.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

MAX_SECONDS = 60
TIMEOUT_SECONDS = 30

_SUFFIXES = {"webm": ".webm", "ogg": ".ogg", "mp4": ".mp4", "mpeg": ".mp3", "wav": ".wav", "x-wav": ".wav"}


class AudioError(RuntimeError):
    """The recording could not be converted; the message is safe to show."""


def suffix_for(content_type: str | None) -> str:
    subtype = (content_type or "").split(";")[0].split("/")[-1].strip().lower()
    return _SUFFIXES.get(subtype, ".webm")


def to_wav(data: bytes, folder: Path, content_type: str | None = None) -> Path:
    if not data:
        raise AudioError("The recording was empty. Hold the mic button while you speak.")
    if shutil.which("ffmpeg") is None:
        raise AudioError("ffmpeg is not installed, so the recording could not be read. Type your question instead.")

    source = Path(folder) / f"recording{suffix_for(content_type)}"
    target = Path(folder) / "question.wav"
    source.write_bytes(data)
    command = [
        "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
        "-i", str(source), "-t", str(MAX_SECONDS), "-ac", "1", "-ar", "16000", "-f", "wav", str(target),
    ]
    try:
        result = subprocess.run(command, capture_output=True, timeout=TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired as exc:
        raise AudioError("Converting the recording took too long. Try a shorter question.") from exc
    if result.returncode != 0 or not target.exists() or target.stat().st_size <= 44:
        raise AudioError("The recording could not be read. Try again, or type your question.")
    return target
