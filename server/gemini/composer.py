"""Final response composing, ported from ``app/final_response/gemini_composer.py``.

The model turns the plan into short spoken sentences, each naming the plan step
it belongs to (0 for an opening or closing line). It never sees or writes
coordinates: every sentence's pointer is copied **in code** from the grounded
pointer of its step. Returns the shape of ``final_response.json``.

Changed for the web: the prompt also gets the user's language, so Hindi and
Hinglish questions are answered in the same language and script.
"""

import json
import logging

from pydantic import BaseModel

from server.gemini.client import generate_json, image_part, text_part
from server.gemini.compose_prompts import system_instruction
from server.gemini.schema import GeminiStageError, ResponseCategory

logger = logging.getLogger(__name__)

NO_STEP = 0


class _Sentence(BaseModel):
    step: int
    text: str


class _Response(BaseModel):
    sentences: list[_Sentence]


def compose(client, model, screenshot_png, plan, pointers, language):
    category = ResponseCategory(plan["response_category"])
    try:
        instruction = system_instruction(category, language)
    except ValueError as exc:
        raise GeminiStageError(str(exc)) from exc

    prompt_plan = {
        "goal": plan.get("goal", ""),
        "approach": plan.get("approach", ""),
        "steps": [
            {
                "order": step["order"],
                "purpose": step.get("purpose", ""),
                "target": step.get("target", ""),
                "visual_action": step.get("visual_action", "none"),
                "key_points": step.get("key_points", []),
                **{f: step[f] for f in ("label", "keys", "scroll", "to_target", "write") if step.get(f)},
            }
            for step in plan["steps"]
        ],
        "caveats": plan.get("caveats", []),
    }
    prompt = (
        f"User question: {plan.get('query', '')}\n"
        f"Response category: {category.value}\n\n"
        f"Response plan (JSON):\n{json.dumps(prompt_plan, ensure_ascii=False, separators=(',', ':'))}"
    )
    parts = [image_part(screenshot_png), text_part(prompt)]
    answer = generate_json(client, model, parts, instruction, _Response, 0, "compose")
    by_step = {pointer["order"]: pointer for pointer in pointers["pointers"]}
    return attach_pointers([(s.step, s.text) for s in answer.sentences], plan["steps"], by_step)


def attach_pointers(answer, steps, pointers_by_step):
    """Give each ``(step, text)`` sentence its plan step's pointer (ported as-is)."""
    steps_by_order = {step["order"]: step for step in steps}
    sentences = []
    for step_no, raw in answer:
        text = " ".join(raw.split())
        if not text:
            continue
        if step_no != NO_STEP and step_no not in steps_by_order:
            logger.warning("[Response] dropping a sentence for unknown plan step %s", step_no)
            continue
        step = steps_by_order.get(step_no)
        pointer = pointers_by_step.get(step_no)
        has_pointer = (
            step is not None
            and step.get("visual_action", "none") != "none"
            and pointer is not None
            and pointer.get("found")
        )
        action = step.get("visual_action", "none") if step else "none"
        details = mark_details(step, pointer) if has_pointer else None
        if has_pointer:
            action = usable_action(action, details)
        if step is not None and step.get("write"):
            details = dict(details or {})
            details["write"] = list(step["write"])
            details["write_kind"] = step.get("write_kind") or "note"
        sentences.append(
            {
                "index": len(sentences) + 1,
                "text": text,
                "step": step_no,
                "visual_action": action,
                "target": step.get("target", "") if step else "",
                "pointer": {"box": pointer["box"], "point": pointer["point"]} if has_pointer else None,
                "details": details,
            }
        )
    if not sentences:
        raise GeminiStageError("Gemini returned a response without sentences")
    spoken = {sentence["step"] for sentence in sentences}
    return {"sentences": sentences, "uncovered_steps": [s["order"] for s in steps if s["order"] not in spoken]}


# A mark whose extra data is missing is drawn as a simpler mark instead.
FALLBACK_ACTIONS = {
    "connector": ("to_box", "arrow"),
    "callout": ("label", "highlight"),
    "key_badge": ("keys", "highlight"),
    "scroll_hint": ("scroll", "beacon"),
}


def mark_details(step, pointer):
    """The extra data a mark needs, copied from the plan step and its pointer (never the model)."""
    return {
        "number": step["order"],
        "label": step.get("label", ""),
        "keys": list(step.get("keys") or []),
        "scroll": step.get("scroll", ""),
        "to_box": pointer.get("to_box"),
        "to_point": pointer.get("to_point"),
    }


def usable_action(action, details):
    needed = FALLBACK_ACTIONS.get(action)
    if needed and not details.get(needed[0]):
        return needed[1]
    return action
