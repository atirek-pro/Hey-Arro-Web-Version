"""Question categorisation and segment selection, ported from
``app/refinement/gemini_selector.py``.

One call per question: the full screenshot, the compact segment manifest and the
transcript go in; the category (with confidence and reason) and the scored
relevant segments come out. Returns the shape of ``relevant_ss_manifest.json``.
"""

import json
import logging

from pydantic import BaseModel

from server.gemini.client import generate_json, image_part, text_part
from server.gemini.schema import ResponseCategory

logger = logging.getLogger(__name__)

# Long OCR blocks are cut in the prompt only.
PROMPT_TEXT_CHARS = 200
MAX_SCORE = 10

SYSTEM_INSTRUCTION = (
    "You help a screen assistant understand a user's spoken question about their screen. "
    "You get the full screenshot, the question, and a JSON manifest of numbered segments "
    "found on that screenshot: each has an id, a kind, a pixel box (left, top, width, "
    "height) and noisy OCR text that may be garbled or empty. Do two things.\n\n"
    "1. Categorise the question as exactly one response_category:\n"
    "- teaching: the user wants to understand an idea or concept; the answer is an "
    "explanation with nothing for the user to do. Examples: 'Explain how linear "
    "regression works from this video', 'Why does the line on this graph slope down?', "
    "'What is a layer mask?', 'Teach me what this function does'.\n"
    "- instructing: the user wants to complete a task; the answer is the full sequence "
    "of actions to perform. Examples: 'How do I export this as a PNG?', 'Walk me "
    "through creating a new branch', 'How do I add a column to this table?', 'Show me "
    "how to change the font size'.\n"
    "- guiding: the user wants to find something or know the next move on screen; the "
    "answer points at one or a few elements, with no full procedure. Examples: 'Where "
    "is the export button?', 'What should I click next?', 'Which of these tools is the "
    "lasso?', 'Is this the right setting?'.\n"
    "- informative: the user asks for a fact or information read from what is on screen; "
    "the answer is the information itself. Examples: 'How many folders are there on my "
    "screen and what are their names?', 'What does the error in the terminal say?', "
    "'Which branch am I on?', 'Read this text', 'What is open in this tab?'.\n"
    "- fallback: anything else - greetings and small talk, questions unrelated to the "
    "screen, and an unclear or empty question.\n"
    "Tie-breaks: 'why', 'what is' and 'explain' (understanding a concept, not just "
    "reading a value) are teaching; 'how do I X' is instructing; guiding is when the "
    "answer is an element to interact with ('where', 'which tool or button to use', "
    "'what next'); informative is when the answer is a fact shown on screen ('what', "
    "'how many', 'what does it say'); for a mixed question follow its main verb. Give a "
    "confidence from 0 to 1 and a one-sentence reason for the category.\n\n"
    "2. Return ONLY the segments that help answer the question, each with a score from 1 "
    "(marginally useful) to 10 (essential). A segment can matter because of what it "
    "shows even if its OCR text does not repeat the question's words (for example, a "
    "file tree answers a question about folders); use the box to find it on the "
    "screenshot. Leave irrelevant segments out. Return an empty list if nothing is "
    "relevant."
    # Added for the web version: questions may be Hindi or Hinglish.
    "\n\nThe question may be in English, Hindi or Hinglish (Hindi written in Latin "
    "letters); categorise it by meaning, whatever the language."
)


class _Scored(BaseModel):
    segment_id: int
    score: int


class _Selection(BaseModel):
    # Field order is the order the model writes them: it decides the category first.
    response_category: ResponseCategory
    confidence: float
    reason: str
    segments: list[_Scored]


def prompt_manifest(segments):
    entries = [
        {
            "id": segment["id"],
            "kind": segment["kind"],
            "text": " ".join(segment["text"].split())[:PROMPT_TEXT_CHARS],
            "box": segment["box"],
        }
        for segment in segments
    ]
    return json.dumps({"segments": entries}, ensure_ascii=False, separators=(",", ":"))


def decode(selection: _Selection, known_ids):
    """Unknown ids are dropped, scores clamped to 1-10 and confidence to 0-1."""
    scores = {}
    for item in selection.segments:
        if item.segment_id not in known_ids:
            logger.warning("[Selection] ignoring unknown segment id %s", item.segment_id)
            continue
        score = min(item.score, MAX_SCORE)
        if score < 1:
            continue
        scores[item.segment_id] = max(score, scores.get(item.segment_id, 0))
    return scores


def select(client, model, screenshot_png, segments, transcript):
    """Categorise ``transcript`` and score ``segments``; returns the relevant manifest dict."""
    prompt = f"User question: {transcript}\n\nSegment manifest (JSON):\n{prompt_manifest(segments)}"
    parts = [image_part(screenshot_png), text_part(prompt)]
    selection = generate_json(client, model, parts, SYSTEM_INSTRUCTION, _Selection, 0, "select")

    scores = decode(selection, {segment["id"] for segment in segments})
    scored = [{**segment, "score": scores[segment["id"]]} for segment in segments if segment["id"] in scores]
    scored.sort(key=lambda entry: (-entry["score"], entry["id"]))
    return {
        "query": transcript,
        "response_category": selection.response_category.value,
        "confidence": min(max(selection.confidence, 0.0), 1.0),
        "category_reason": " ".join(selection.reason.split()),
        "total_segments": len(segments),
        "selected_count": len(scored),
        "segments": scored,
    }
