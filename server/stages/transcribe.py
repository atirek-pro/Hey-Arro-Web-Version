"""Stage 1: speech to text with local faster-whisper.

Ported from ``app/transcription/whisper_provider.py``: the model is loaded lazily
(once, under a lock) and inference is serialised, so the server starts instantly
and a first voice question only pays the model load. The language is never
pinned. Added for the web: ``no_speech_prob`` / ``avg_logprob`` are tracked so a
noisy or silent recording is answered with "please repeat" instead of a guess.
"""

from __future__ import annotations

import logging
import threading

logger = logging.getLogger(__name__)

NO_SPEECH_LIMIT = 0.6
LOGPROB_LIMIT = -1.0

_model = None
_model_key = None
_model_lock = threading.Lock()
_inference_lock = threading.Lock()


class TranscriptionError(RuntimeError):
    """Speech could not be transcribed; the message is safe to show."""


def model_loaded() -> bool:
    return _model is not None


def _load(settings):
    global _model, _model_key
    key = (settings.whisper_model_size, settings.whisper_device, settings.whisper_compute_type)
    if _model is not None and _model_key == key:
        return _model
    with _model_lock:
        if _model is not None and _model_key == key:
            return _model
        try:
            from faster_whisper import WhisperModel
        except Exception as exc:
            raise TranscriptionError("Speech recognition is not available. Type your question instead.") from exc
        logger.info("Loading Whisper model '%s' (%s, %s)", *key)
        try:
            _model = WhisperModel(key[0], device=key[1], compute_type=key[2])
        except Exception as exc:
            raise TranscriptionError(
                f"The speech model '{key[0]}' could not be loaded. Type your question instead."
            ) from exc
        _model_key = key
    return _model


def is_low_confidence(no_speech_prob, avg_logprob) -> bool:
    return (no_speech_prob is not None and no_speech_prob > NO_SPEECH_LIMIT) or (
        avg_logprob is not None and avg_logprob < LOGPROB_LIMIT
    )


def transcribe_wav(path, settings) -> dict:
    model = _load(settings)
    try:
        with _inference_lock:
            segments, info = model.transcribe(str(path), language=None, vad_filter=True, beam_size=5)
            segments = list(segments)
    except Exception as exc:
        raise TranscriptionError("The recording could not be transcribed. Try again, or type your question.") from exc

    text = " ".join(s.text.strip() for s in segments).strip()
    no_speech = [s.no_speech_prob for s in segments if s.no_speech_prob is not None]
    logprobs = [s.avg_logprob for s in segments if s.avg_logprob is not None]
    no_speech_prob = round(sum(no_speech) / len(no_speech), 3) if no_speech else None
    avg_logprob = round(sum(logprobs) / len(logprobs), 3) if logprobs else None
    return {
        "text": text,
        "whisper_language": getattr(info, "language", None),
        "duration": round(getattr(info, "duration", 0.0) or 0.0, 2),
        "no_speech_prob": no_speech_prob,
        "avg_logprob": avg_logprob,
        "low_confidence": not text or is_low_confidence(no_speech_prob, avg_logprob),
    }
