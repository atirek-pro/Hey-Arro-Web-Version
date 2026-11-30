"""Runs the six HeyArro stages for one question, in order, in memory.

    transcribe -> segment -> select -> plan -> ground -> compose

Each stage is timed and its outcome recorded in ``stages`` so the browser can
show what happened. Failure rules:

* transcribe fails      -> the request fails with a readable message.
* low-confidence audio  -> one "please repeat" step; later stages are skipped.
* segment fails         -> continue with no segments (as the original did).
* a Gemini stage fails  -> that stage and the rest run in mock mode, and a
                           ``warning`` explains why (the answer is never blank).
* fallback category     -> one friendly step; plan/ground/compose are skipped.

Audio lives only in a temporary directory that is deleted before returning;
the screenshot only in memory. Neither is ever logged.
"""

from __future__ import annotations

import logging
import tempfile
import time
from contextlib import contextmanager
from io import BytesIO

from PIL import Image, ImageOps, UnidentifiedImageError

from server import audio
from server.config import Settings
from server.context import AskContext
from server.gemini.schema import GeminiStageError
from server.lang import detect_language, phrase, speech_locale
from server.mock.sample import sample_png
from server.stages import compose, ground, plan, select, segment, transcribe

logger = logging.getLogger(__name__)

STAGE_NAMES = ("transcribe", "segment", "select", "plan", "ground", "compose")
# Screenshots are downscaled to this longest side: faster OCR, same answers.
MAX_SIDE = 2000
MAX_PIXELS = 40_000_000

# Marks the web canvas draws; anything else from the original list becomes a circle.
WEB_MARKS = {
    "point", "circle", "rectangle", "highlight", "underline", "arrow",
    "cursor_click", "check", "cross", "callout", "spotlight", "write",
}


class StageFailed(Exception):
    """A stage failed in a way the user must act on; ``message`` is shown as-is."""

    def __init__(self, stage: str, message: str, status: int = 422):
        super().__init__(message)
        self.stage, self.message, self.status = stage, message, status


# --- inputs -------------------------------------------------------------------


def prepare_screenshot(data: bytes | None):
    """``(image, png_bytes)`` from an upload, or the sample screen when ``data`` is None."""
    if data is None:
        png = sample_png()
        return Image.open(BytesIO(png)).convert("RGB"), png
    Image.MAX_IMAGE_PIXELS = MAX_PIXELS
    try:
        image = Image.open(BytesIO(data))
        image = ImageOps.exif_transpose(image).convert("RGB")
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
        raise StageFailed("segment", "That file is not a PNG or JPG screenshot. Try another image.") from exc
    if max(image.size) > MAX_SIDE:
        image.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return image, buffer.getvalue()


# --- stage bookkeeping --------------------------------------------------------


class Trace:
    def __init__(self):
        self.stages = []

    @contextmanager
    def stage(self, name, mode):
        entry = {"name": name, "ok": True, "mode": mode, "ms": 0, "note": ""}
        self.stages.append(entry)
        started = time.perf_counter()
        try:
            yield entry
        except Exception as exc:
            entry["ok"] = False
            entry["note"] = getattr(exc, "message", None) or str(exc)
            raise
        finally:
            entry["ms"] = round((time.perf_counter() - started) * 1000)

    def skip(self, name, reason):
        self.stages.append({"name": name, "ok": True, "mode": "skipped", "ms": 0, "note": reason})


# --- the run ------------------------------------------------------------------


def run(settings: Settings, image, png, is_sample, text=None, audio_bytes=None, audio_type=None) -> dict:
    ctx = AskContext(settings=settings, image=image, png=png, is_sample=is_sample, mode=settings.mode)
    trace = Trace()

    with tempfile.TemporaryDirectory(prefix="heyarro-") as tmp:
        _transcribe(ctx, trace, text, audio_bytes, audio_type, tmp)
    # The temporary directory, and the recording in it, is gone from here on.

    if ctx.transcription and ctx.transcription["low_confidence"]:
        for name in STAGE_NAMES[1:]:
            trace.skip(name, "unclear audio")
        return _result(ctx, trace, "fallback", [_bare_step(phrase("repeat", ctx.language))])

    _segment(ctx, trace)
    if ctx.mode == "gemini":
        _connect(ctx)

    _gemini_or_mock(ctx, trace, "select", select.run)
    category = ctx.selection["response_category"]
    if category == "fallback":
        for name in STAGE_NAMES[3:]:
            trace.skip(name, "fallback question")
        return _result(ctx, trace, category, [_bare_step(phrase("fallback", ctx.language))])

    _gemini_or_mock(ctx, trace, "plan", plan.run)
    _gemini_or_mock(ctx, trace, "ground", ground.run)
    _gemini_or_mock(ctx, trace, "compose", compose.run)
    return _result(ctx, trace, category, [_web_step(s) for s in ctx.response["sentences"]])


def _transcribe(ctx, trace, text, audio_bytes, audio_type, tmp):
    typed = " ".join((text or "").split())
    if typed:
        trace.skip("transcribe", "typed question")
        ctx.question = typed
        ctx.language = detect_language(typed)
        return
    if not audio_bytes:
        raise StageFailed("transcribe", "Ask a question: type it, or hold the mic button and speak.")
    with trace.stage("transcribe", "whisper") as entry:
        try:
            wav = audio.to_wav(audio_bytes, tmp, audio_type)
            result = transcribe.transcribe_wav(wav, ctx.settings)
        except (audio.AudioError, transcribe.TranscriptionError) as exc:
            raise StageFailed("transcribe", str(exc)) from exc
        entry["note"] = f"language {result['whisper_language']}, {result['duration']}s"
    ctx.transcription = result
    ctx.question = result["text"]
    ctx.language = detect_language(result["text"], result["whisper_language"])
    if not result["text"] and result["whisper_language"] == "hi":
        ctx.language = "hinglish"


def _segment(ctx, trace):
    with trace.stage("segment", "tesseract") as entry:
        try:
            ctx.segments = _cached_sample_segments(ctx) if ctx.is_sample else segment.segment_screenshot(
                ctx.image, ctx.settings.ocr_languages
            )
            entry["note"] = f"{len(ctx.segments)} segment(s)"
        except segment.SegmentationError as exc:
            # Fail soft: later stages still have the full screenshot.
            ctx.segments = []
            entry["ok"] = False
            entry["note"] = str(exc)


_sample_segments_cache: dict[str, list] = {}


def _cached_sample_segments(ctx):
    languages = ctx.settings.ocr_languages
    if languages not in _sample_segments_cache:
        _sample_segments_cache[languages] = segment.segment_screenshot(ctx.image, languages)
    return _sample_segments_cache[languages]


def _connect(ctx):
    from server.gemini.client import build_client

    try:
        ctx.client = build_client(ctx.settings.gemini_api_key, ctx.settings.gemini_timeout_seconds)
    except GeminiStageError as exc:
        ctx.mode = "mock"
        ctx.warning = f"{exc} Showing a sample answer instead."


def _gemini_or_mock(ctx, trace, name, stage_run):
    """Run one stage; a Gemini failure switches this and later stages to mock."""
    with trace.stage(name, ctx.mode) as entry:
        try:
            entry["note"] = stage_run(ctx)
            return
        except GeminiStageError as exc:
            logger.warning("[%s] Gemini failed, falling back to mock: %s", name, exc)
            ctx.mode = "mock"
            ctx.warning = f"{exc}. Showing a mock answer instead."
            entry["mode"] = "mock"
        entry["note"] = stage_run(ctx) + " (mock fallback)"


# --- the response -------------------------------------------------------------


def _ltrb(box):
    return [box["left"], box["top"], box["left"] + box["width"], box["top"] + box["height"]] if box else None


def web_mark(action, has_box, has_write):
    """The mark the canvas should draw for an original ``visual_action``."""
    if not has_box:
        return "write" if has_write else None
    if action in (None, "none", "draw"):
        return "write" if has_write else ("rectangle" if action == "draw" else None)
    return action if action in WEB_MARKS else "circle"


def _web_step(sentence):
    pointer = sentence.get("pointer")
    details = sentence.get("details") or {}
    box = _ltrb(pointer["box"]) if pointer else None
    write = {"kind": details.get("write_kind") or "note", "lines": details["write"]} if details.get("write") else None
    mark = web_mark(sentence.get("visual_action"), box is not None, write is not None)
    step = {
        "sentence": sentence["text"],
        "mark": mark,
        "box": box,
        "centre": [pointer["point"]["x"], pointer["point"]["y"]] if pointer else None,
    }
    if write:
        step["write"] = write
    if mark == "callout" and details.get("label"):
        step["label"] = details["label"]
    original = sentence.get("visual_action")
    if mark and original not in (mark, None, "none"):
        step["original_mark"] = original
    if sentence.get("target"):
        step["target"] = sentence["target"]
    return step


def _bare_step(text):
    return {"sentence": text, "mark": None, "box": None, "centre": None}


def _result(ctx, trace, category, steps):
    width, height = ctx.size
    result = {
        "ok": True,
        "mode": ctx.mode,
        "transcript": ctx.question,
        "language": ctx.language,
        "voice": speech_locale(ctx.language),
        "category": category,
        "steps": steps,
        "screen": {"width": width, "height": height, "source": "sample" if ctx.is_sample else "upload"},
        "segments_found": len(ctx.segments),
        "stages": trace.stages,
        "warning": ctx.warning,
    }
    if ctx.transcription:
        result["audio"] = {k: ctx.transcription[k] for k in ("whisper_language", "duration", "no_speech_prob", "avg_logprob")}
    return result
