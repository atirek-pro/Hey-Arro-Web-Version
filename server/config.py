"""Settings read from the environment.

Docker Compose loads an optional ``.env`` file into the environment, so this
module only reads ``os.environ``. Settings are read on every call to
``get_settings()`` rather than once at import time, which keeps tests simple and
means a restarted container always reflects the current environment.

A value that is empty, or that still holds a placeholder from ``.env.example``
(anything starting with ``your-``), is treated as *not set*. Copying the example
file unchanged therefore gives the same result as having no file at all: mock mode.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass

logger = logging.getLogger(__name__)

# Values people leave in when they copy an example file without editing it.
_PLACEHOLDER_PREFIXES = ("your-", "your_", "<your")
_PLACEHOLDER_VALUES = {"changeme", "change-me", "replace-me", "none", "null", "xxx", "todo"}


def is_placeholder(value: str | None) -> bool:
    """True when ``value`` is missing, blank, or an obvious placeholder."""
    if value is None:
        return True
    cleaned = value.strip().strip("'\"").strip()
    if not cleaned:
        return True
    lowered = cleaned.lower()
    return lowered.startswith(_PLACEHOLDER_PREFIXES) or lowered in _PLACEHOLDER_VALUES


def _read(name: str, default=None, cast=str):
    """Read ``name`` from the environment; placeholders and bad values give ``default``."""
    raw = os.environ.get(name)
    if is_placeholder(raw):
        return default
    raw = raw.strip().strip("'\"").strip()
    if cast is str:
        return raw
    try:
        return cast(raw)
    except (TypeError, ValueError):
        logger.warning("%s is not a valid %s; using the default %r", name, cast.__name__, default)
        return default


@dataclass(frozen=True)
class Settings:
    gemini_api_key: str | None
    gemini_model: str
    select_model: str
    plan_model: str
    ground_model: str
    compose_model: str
    gemini_timeout_seconds: float
    plan_thinking_budget: int
    whisper_model_size: str
    whisper_device: str
    whisper_compute_type: str
    ocr_languages: str
    max_upload_bytes: int
    mock_delay_seconds: float
    log_level: str

    @property
    def gemini_key_set(self) -> bool:
        return self.gemini_api_key is not None

    @property
    def mode(self) -> str:
        """``gemini`` when a real key is configured, otherwise ``mock``."""
        return "gemini" if self.gemini_key_set else "mock"


def get_settings() -> Settings:
    model = _read("GEMINI_MODEL", "gemini-3.8-flash")
    return Settings(
        # Never log this value.
        gemini_api_key=_read("GEMINI_API_KEY"),
        gemini_model=model,
        select_model=_read("GEMINI_SELECT_MODEL", model),
        plan_model=_read("GEMINI_PLAN_MODEL", model),
        ground_model=_read("GEMINI_GROUND_MODEL", model),
        compose_model=_read("GEMINI_COMPOSE_MODEL", model),
        gemini_timeout_seconds=_read("GEMINI_TIMEOUT_SECONDS", 60.0, float),
        plan_thinking_budget=_read("GEMINI_PLAN_THINKING_BUDGET", 1024, int),
        whisper_model_size=_read("WHISPER_MODEL_SIZE", "base"),
        whisper_device=_read("WHISPER_DEVICE", "cpu"),
        whisper_compute_type=_read("WHISPER_COMPUTE_TYPE", "int8"),
        ocr_languages=_read("OCR_LANGUAGES", "eng"),
        max_upload_bytes=int(_read("MAX_UPLOAD_MB", 10.0, float) * 1024 * 1024),
        mock_delay_seconds=max(0.0, _read("MOCK_DELAY_SECONDS", 0.6, float)),
        log_level=(_read("LOG_LEVEL", "info") or "info").upper(),
    )
