"""Mock versions of the four Gemini stages, used when no key is set.

They produce the same intermediate shapes as the Gemini stages (selection,
plan, pointers, sentences), so the pipeline and the browser cannot tell the
difference except for ``mode: "mock"``:

* **Sample screen**: the hand-written answer from ``sample_answers``.
* **Uploaded screen**: the question's words are matched against the OCR text;
  the best match is circled and its line underlined, with a templated sentence.

They also stand in for a single Gemini stage that fails mid-request, which is
why ``mock_ground`` and ``mock_compose`` accept plans written by Gemini too.
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher

from server.gemini.composer import attach_pointers
from server.gemini.grounder import centre
from server.lang import HINGLISH_WORDS, phrase
from server.mock.sample_answers import sample_answer

_TOKEN = re.compile(r"[\w']+", re.UNICODE)
_STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "be", "this", "that", "these", "those", "it", "its", "i", "me",
    "my", "you", "your", "we", "do", "does", "did", "can", "could", "should", "would", "will", "to", "of",
    "in", "on", "at", "for", "with", "and", "or", "please", "what", "whats", "where", "which", "who", "why",
    "how", "when", "show", "tell", "find", "click", "button", "here", "there", "screen", "about", "explain",
    "mean", "means", "hey", "arro", "par", "me", "wala", "hissa", "batao",
} | HINGLISH_WORDS

# Ordered checks for an uploaded screen: (category, phrases that suggest it).
_CATEGORY_HINTS = [
    ("informative", ("how many", "kitne", "kitna", "kitni", "what does", "what do", "read ", "padho", "which branch", "count")),
    ("instructing", ("how do", "how to", "how can", "kaise", "steps", "walk me", "set up", "setup")),
    ("teaching", ("what is", "what's", "explain", "why", "kyun", "kyon", "samjhao", "matlab", "kya hota", "kya hai", "meaning")),
    ("guiding", ("where", "kahan", "kahaan", "kidhar", "which", "next", "konsa", "kaunsa")),
]
_GREETINGS = {"hi", "hello", "hey", "namaste", "thanks", "thank", "ok", "okay", "bye", "shukriya", "dhanyavaad"}


def keywords(question: str) -> list[str]:
    tokens = [t.lower() for t in _TOKEN.findall(question or "")]
    return [t for t in tokens if len(t) >= 2 and t not in _STOPWORDS]


def guess_category(question: str) -> str:
    text = " " + " ".join((question or "").lower().split()) + " "
    words = set(_TOKEN.findall(text))
    if not words or words <= _GREETINGS | {"arro"}:
        return "fallback"
    for category, hints in _CATEGORY_HINTS:
        if any(hint in text for hint in hints):
            return category
    return "guiding"


def _similar(token: str, word: str) -> bool:
    word = word.lower().strip(".,:;!?()[]{}'\"")
    if not word:
        return False
    if token == word or (len(token) >= 4 and (token in word or word in token) and len(word) >= 3):
        return True
    return SequenceMatcher(None, token, word).ratio() >= 0.8


def best_match(question: str, segments: list[dict]):
    """The line segment that best matches the question, with the matched words' box."""
    tokens = keywords(question)
    best = None
    for segment in segments:
        if segment["kind"] != "line":
            continue
        matched = [w for w in segment.get("words", []) if any(_similar(t, w["text"]) for t in tokens)]
        if not matched:
            continue
        hit_tokens = {t for t in tokens if any(_similar(t, w["text"]) for w in matched)}
        # More question words matched first, then the tighter line.
        score = (sum(len(t) for t in hit_tokens), -len(segment["text"]))
        if best is None or score > best[0]:
            best = (score, segment, matched)
    if best is None:
        return None
    _, segment, matched = best
    left = min(w["box"]["left"] for w in matched)
    top = min(w["box"]["top"] for w in matched)
    right = max(w["box"]["left"] + w["box"]["width"] for w in matched)
    bottom = max(w["box"]["top"] + w["box"]["height"] for w in matched)
    return {
        "segment": segment,
        "text": " ".join(w["text"] for w in matched),
        "box": {"left": left, "top": top, "width": right - left, "height": bottom - top},
    }


def _ltrb_to_box(ltrb):
    left, top, right, bottom = ltrb
    return {"left": left, "top": top, "width": right - left, "height": bottom - top}


def _pad(box, pad, size):
    left = max(0, box["left"] - pad)
    top = max(0, box["top"] - pad)
    right = min(size[0], box["left"] + box["width"] + pad)
    bottom = min(size[1], box["top"] + box["height"] + pad)
    return {"left": left, "top": top, "width": right - left, "height": bottom - top}


# --- the four stages ----------------------------------------------------------


def mock_select(question, segments, is_sample):
    if guess_category(question) == "fallback":
        category, reason = "fallback", "A greeting or an empty question."
    elif is_sample:
        category, _ = sample_answer(question)
        reason = "Matched a hand-written sample answer."
    else:
        category = guess_category(question)
        reason = "Guessed from the question's wording (mock mode)."
    match = None if is_sample else best_match(question, segments)
    scored = [{**match["segment"], "score": 10}] if match else []
    return {
        "query": question,
        "response_category": category,
        "confidence": 0.5,
        "category_reason": reason,
        "total_segments": len(segments),
        "selected_count": len(scored),
        "segments": scored,
    }


def _plan_step(order, mark, say, box=None, target="", write=None, label=""):
    return {
        "order": order,
        "purpose": say.get("english", ""),
        "target": target,
        "visual_action": mark if box is not None else "none",
        "key_points": [],
        "targets": [],
        "label": label,
        "write": list(write["lines"]) if write else [],
        "write_kind": write["kind"] if write else "",
        "mock_box": box,
        "mock_say": say,
    }


def mock_plan(selection, question, segments, is_sample, size):
    steps = []
    if is_sample:
        _, answer = sample_answer(question)
        for order, item in enumerate(answer, start=1):
            steps.append(
                _plan_step(order, item["mark"], item["say"], _ltrb_to_box(item["box"]),
                           target=item["element"], write=item["write"], label=item["label"])
            )
    else:
        match = best_match(question, segments)
        if match:
            text = match["text"][:40]
            line = match["segment"]
            steps.append(_plan_step(1, "circle", _all_languages("match", text=text), _pad(match["box"], 6, size), target=text))
            steps.append(_plan_step(2, "underline", _all_languages("match_more"), line["box"], target=line["text"][:60]))
        elif not segments:
            steps.append(_plan_step(1, "none", _all_languages("no_text")))
        else:
            missing = " ".join(keywords(question)[:3]) or (question or "").strip()[:30]
            steps.append(_plan_step(1, "none", _all_languages("no_match", text=missing)))
    return {
        "query": question,
        "response_category": selection["response_category"],
        "goal": "",
        "approach": "mock",
        "steps": steps,
        "caveats": [],
    }


def _all_languages(key, **values):
    return {language: phrase(key, language, **values) for language in ("english", "hinglish", "hindi")}


def mock_ground(plan):
    pointers = []
    for step in plan["steps"]:
        box = step.get("mock_box")
        if box is None and step.get("targets") and step["visual_action"] != "none":
            # A Gemini plan: point at the union of the step's segments.
            boxes = [t["box"] for t in step["targets"]]
            left = min(b["left"] for b in boxes)
            top = min(b["top"] for b in boxes)
            right = max(b["left"] + b["width"] for b in boxes)
            bottom = max(b["top"] + b["height"] for b in boxes)
            box = {"left": left, "top": top, "width": right - left, "height": bottom - top}
        pointers.append(
            {
                "order": step["order"],
                "target": step.get("target", ""),
                "visual_action": step["visual_action"],
                "searched": "mock",
                "found": box is not None,
                "box": box,
                "point": centre(box),
            }
        )
    return {"pointers": pointers, "located": sum(p["found"] for p in pointers), "total": len(pointers)}


def mock_compose(plan, pointers, language):
    answer = []
    for step in plan["steps"]:
        say = step.get("mock_say") or {}
        text = say.get(language) or say.get("english") or step.get("purpose") or step.get("target", "")
        answer.append((step["order"], text))
    by_step = {pointer["order"]: pointer for pointer in pointers["pointers"]}
    return attach_pointers(answer, plan["steps"], by_step)
