"""Stage 2: split the screenshot into labelled text segments with Tesseract.

The original used ``unstructured`` (hi_res layout models), which is far too heavy
for a quick-starting container. Tesseract's ``image_to_data`` already reports a
word box plus its block / paragraph / line numbers, so words are grouped into:

* ``line`` segments: the words of one line, and
* ``block`` segments: a block of two or more lines (a paragraph, a list, a panel).

Each segment keeps the original manifest format, ``{id, kind, text, box}`` with
``box = {left, top, width, height}`` in screenshot pixels, so the ported Gemini
prompts read it unchanged. Word boxes are kept under ``words`` for the mock
matcher and stripped before anything is sent to the browser.
"""

from __future__ import annotations

import logging
import shutil

from PIL import Image, ImageOps

logger = logging.getLogger(__name__)

MIN_SEGMENT_PIXELS = 16
MIN_WORD_CONFIDENCE = 30
MAX_SEGMENTS = 400
MAX_WORD_HEIGHT = 72
# Small screenshots OCR much better when upscaled; boxes are scaled back after.
UPSCALE_BELOW_WIDTH = 1400
# Sparse text: UI labels are scattered, not laid out like a page.
TESSERACT_CONFIG = "--psm 11"


class SegmentationError(RuntimeError):
    """OCR could not run; the pipeline continues without segments."""


def tesseract_available() -> bool:
    return shutil.which("tesseract") is not None


def _union(boxes):
    left = min(b[0] for b in boxes)
    top = min(b[1] for b in boxes)
    right = max(b[0] + b[2] for b in boxes)
    bottom = max(b[1] + b[3] for b in boxes)
    return left, top, right - left, bottom - top


def _read_words(image: Image.Image, languages: str):
    try:
        import pytesseract
    except Exception as exc:  # pragma: no cover - pinned dependency
        raise SegmentationError(f"pytesseract is not available: {exc}") from exc

    scale = 2 if image.width < UPSCALE_BELOW_WIDTH else 1
    gray = ImageOps.grayscale(image)
    if scale != 1:
        gray = gray.resize((gray.width * scale, gray.height * scale), Image.LANCZOS)

    try:
        data = pytesseract.image_to_data(
            gray, lang=languages, config=TESSERACT_CONFIG, output_type=pytesseract.Output.DICT
        )
    except Exception as exc:
        raise SegmentationError(f"Tesseract could not read the screenshot: {type(exc).__name__}") from exc

    words = []
    for i, text in enumerate(data["text"]):
        text = (text or "").strip()
        try:
            confidence = float(data["conf"][i])
        except (TypeError, ValueError):
            confidence = -1
        if not text or confidence < MIN_WORD_CONFIDENCE:
            continue
        # Lone punctuation and OCR specks are noise for matching and prompts.
        if not any(ch.isalnum() for ch in text):
            continue
        # Graphics (sliders, icons) misread as a giant "word".
        if data["height"][i] // scale > MAX_WORD_HEIGHT:
            continue
        words.append(
            {
                "text": text,
                "conf": confidence,
                "key": (data["block_num"][i], data["par_num"][i], data["line_num"][i]),
                "box": (
                    data["left"][i] // scale,
                    data["top"][i] // scale,
                    max(1, data["width"][i] // scale),
                    max(1, data["height"][i] // scale),
                ),
            }
        )
    return words


def _segment(segment_id, kind, words):
    left, top, width, height = _union([w["box"] for w in words])
    return {
        "id": segment_id,
        "kind": kind,
        "text": " ".join(w["text"] for w in words),
        "box": {"left": left, "top": top, "width": width, "height": height},
        "words": [
            {"text": w["text"], "box": dict(zip(("left", "top", "width", "height"), w["box"]))} for w in words
        ],
    }


def segment_screenshot(image: Image.Image, languages: str = "eng") -> list[dict]:
    """OCR ``image`` and return line and block segments, numbered from 1."""
    if not tesseract_available():
        raise SegmentationError("Tesseract is not installed, so the screen text could not be read")

    words = _read_words(image, languages)

    lines: dict[tuple, list] = {}
    for word in words:
        lines.setdefault(word["key"], []).append(word)

    blocks: dict[int, list] = {}
    for key, line_words in lines.items():
        blocks.setdefault(key[0], []).append(line_words)

    segments = []
    for key in sorted(lines, key=lambda k: (lines[k][0]["box"][1], lines[k][0]["box"][0])):
        line_words = sorted(lines[key], key=lambda w: w["box"][0])
        segment = _segment(len(segments) + 1, "line", line_words)
        if segment["box"]["width"] * segment["box"]["height"] >= MIN_SEGMENT_PIXELS:
            segments.append(segment)

    for block_lines in blocks.values():
        if len(block_lines) < 2:
            continue
        ordered = sorted(block_lines, key=lambda ws: (ws[0]["box"][1], ws[0]["box"][0]))
        flat = [w for line_words in ordered for w in sorted(line_words, key=lambda w: w["box"][0])]
        segments.append(_segment(len(segments) + 1, "block", flat))

    if len(segments) > MAX_SEGMENTS:
        logger.info("[Segment] keeping %s of %s segments", MAX_SEGMENTS, len(segments))
        segments = segments[:MAX_SEGMENTS]
    logger.info("[Segment] %s word(s) -> %s segment(s)", len(words), len(segments))
    return segments


def public_segments(segments: list[dict]) -> list[dict]:
    """Segments without word boxes, as sent to the browser and to Gemini."""
    return [{k: v for k, v in segment.items() if k != "words"} for segment in segments]
