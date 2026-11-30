"""Response planning, ported from ``app/planner/gemini_planner.py``.

One call per question: the full screenshot, the question, its category and the
relevant segments (boxes + a labelled close-up crop of each). The model writes a
PLAN, never the answer. Segment boxes are copied into the plan in code, so no
coordinate in the plan is invented by the model. Returns the shape of
``response_plan.json``.

Changed for the web: crops are cut from the in-memory image instead of being
read from ``segments/*.png``, and nothing is written to disk.
"""

import json
import logging
from io import BytesIO

from pydantic import BaseModel

from server.gemini.client import generate_json, image_part, text_part
from server.gemini.plan_prompts import system_instruction
from server.gemini.schema import (
    MAX_KEYS,
    MAX_LABEL_CHARS,
    MAX_WRITE_CHARS,
    MAX_WRITE_LINES,
    SCROLL_DIRECTIONS,
    WRITE_KINDS,
    GeminiStageError,
    ResponseCategory,
    VisualAction,
)

logger = logging.getLogger(__name__)

PROMPT_TEXT_CHARS = 300
# Close-ups sent with the plan request; more add latency for little gain.
MAX_CROPS = 12


class _Step(BaseModel):
    purpose: str
    target: str
    segment_ids: list[int]
    visual_action: VisualAction
    key_points: list[str]
    label: str = ""
    keys: list[str] = []
    scroll: str = ""
    to_target: str = ""
    to_segment_ids: list[int] = []
    write: list[str] = []
    write_kind: str = ""


class _Plan(BaseModel):
    goal: str
    approach: str
    steps: list[_Step]
    caveats: list[str]


def _crop_png(image, box):
    region = (box["left"], box["top"], box["left"] + box["width"], box["top"] + box["height"])
    buffer = BytesIO()
    image.crop(region).save(buffer, format="PNG")
    return buffer.getvalue()


def _prompt_segments(segments):
    entries = [
        {
            "id": segment["id"],
            "kind": segment["kind"],
            "text": " ".join(segment["text"].split())[:PROMPT_TEXT_CHARS],
            "score": segment["score"],
            "box": segment["box"],
        }
        for segment in segments
    ]
    return json.dumps({"segments": entries}, ensure_ascii=False, separators=(",", ":"))


def plan(client, model, thinking_budget, image, screenshot_png, selection):
    """Plan the answer for ``selection`` (the relevant manifest dict)."""
    category = ResponseCategory(selection["response_category"])
    try:
        instruction = system_instruction(category)
    except ValueError as exc:
        raise GeminiStageError(str(exc)) from exc

    segments = selection["segments"]
    crops = [(segment["id"], _crop_png(image, segment["box"])) for segment in segments[:MAX_CROPS]]
    size = image.size
    prompt = (
        f"User question: {selection['query']}\n"
        f"Response category: {category.value} ({selection.get('category_reason', '')})\n"
        f"Screenshot size: {size[0]}x{size[1]} pixels\n\n"
        f"Relevant segments (JSON):\n{_prompt_segments(segments)}\n\n"
        f"A close-up image of each segment follows, labelled with its id "
        f"({len(crops)} of {len(segments)} available)."
    )
    parts = [image_part(screenshot_png), text_part(prompt)]
    for segment_id, data in crops:
        parts.append(text_part(f"Segment {segment_id}:"))
        parts.append(image_part(data))

    result = generate_json(client, model, parts, instruction, _Plan, thinking_budget, "plan")
    if not result.steps:
        raise GeminiStageError("Gemini returned a plan without steps")
    return document(result, selection, size, category)


# --- the plan document (ported from GeminiResponsePlanner._document) ----------


def _mark_fields(order, step, known_ids, resolved):
    """The extra fields of the marks that need them, cleaned; empty for every other mark."""
    action = step.visual_action
    label = " ".join(step.label.split())[:MAX_LABEL_CHARS] if action is VisualAction.CALLOUT else ""
    keys = (
        [" ".join(key.split()) for key in step.keys if key.strip()][:MAX_KEYS]
        if action is VisualAction.KEY_BADGE
        else []
    )
    scroll = step.scroll.strip().lower() if action is VisualAction.SCROLL_HINT else ""
    if scroll and scroll not in SCROLL_DIRECTIONS:
        scroll = ""
    to_target = " ".join(step.to_target.split()) if action is VisualAction.CONNECTOR else ""
    to_ids = known_ids(order, step.to_segment_ids) if to_target else []
    return {
        "label": label,
        "keys": keys,
        "scroll": scroll,
        "to_target": to_target,
        "to_segment_ids": to_ids,
        "to_targets": resolved(to_ids),
    }


def _write_fields(step):
    """The handwriting of a step, cleaned: a few short lines and a known kind, or nothing."""
    lines = [" ".join(line.split()) for line in step.write if line and line.strip()]
    lines = [line[:MAX_WRITE_CHARS] for line in lines[:MAX_WRITE_LINES]]
    if not lines:
        return {"write": [], "write_kind": ""}
    kind = step.write_kind.strip().lower()
    return {"write": lines, "write_kind": kind if kind in WRITE_KINDS else "note"}


def document(result, selection, size, category):
    boxes = {segment["id"]: segment for segment in selection["segments"]}

    def known_ids(order, segment_ids):
        ids = []
        for segment_id in segment_ids:
            if segment_id not in boxes:
                logger.warning("[Plan] step %s names unknown segment id %s; ignored", order, segment_id)
            elif segment_id not in ids:
                ids.append(segment_id)
        return ids

    def resolved(ids):
        return [{"id": i, "kind": boxes[i]["kind"], "box": boxes[i]["box"]} for i in ids]

    steps = []
    for order, step in enumerate(result.steps, start=1):
        ids = known_ids(order, step.segment_ids)
        entry = {
            "order": order,
            "purpose": " ".join(step.purpose.split()),
            "target": " ".join(step.target.split()),
            "visual_action": step.visual_action.value,
            "key_points": [" ".join(point.split()) for point in step.key_points if point.strip()],
            "segment_ids": ids,
            "targets": resolved(ids),
        }
        entry.update(_mark_fields(order, step, known_ids, resolved))
        entry.update(_write_fields(step))
        steps.append(entry)

    return {
        "query": selection["query"],
        "response_category": category.value,
        "category_reason": selection.get("category_reason", ""),
        "screenshot_size": {"width": size[0], "height": size[1]},
        "goal": " ".join(result.goal.split()),
        "approach": " ".join(result.approach.split()),
        "steps": steps,
        "caveats": [" ".join(caveat.split()) for caveat in result.caveats if caveat.strip()],
    }
