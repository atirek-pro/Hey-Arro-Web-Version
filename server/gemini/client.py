"""One place that builds the Gemini client and makes a structured JSON call.

Each original provider repeated the same ``generate_content`` boilerplate; it is
collected here. ``google.genai`` is imported lazily so the server starts (and
mock mode works) even if the SDK were missing.
"""

import logging

from server.gemini.schema import GeminiStageError

logger = logging.getLogger(__name__)


def build_client(api_key: str, timeout_seconds: float):
    try:
        from google import genai
        from google.genai import types
    except Exception as exc:  # pragma: no cover - the SDK is pinned in requirements
        raise GeminiStageError(f"The Gemini SDK is not available: {exc}") from exc
    return genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=int(timeout_seconds * 1000)))


def image_part(data: bytes, mime_type: str = "image/png"):
    from google.genai import types

    return types.Part.from_bytes(data=data, mime_type=mime_type)


def text_part(text: str):
    from google.genai import types

    return types.Part.from_text(text=text)


def generate_json(client, model, parts, instruction, schema, thinking_budget, label):
    """Call Gemini with a response schema and return the validated pydantic object."""
    from google.genai import types
    from pydantic import ValidationError

    thinking = (
        types.ThinkingConfig(thinking_budget=thinking_budget)
        if thinking_budget is not None and thinking_budget >= 0
        else None
    )
    try:
        response = client.models.generate_content(
            model=model,
            contents=types.Content(role="user", parts=parts),
            config=types.GenerateContentConfig(
                system_instruction=instruction,
                response_mime_type="application/json",
                response_schema=schema,
                thinking_config=thinking,
            ),
        )
    except Exception as exc:
        raise GeminiStageError(f"Gemini request failed during {label}: {_short(exc)}") from exc

    usage = getattr(response, "usage_metadata", None)
    if usage is not None:
        logger.info(
            "[%s] tokens: prompt=%s output=%s thinking=%s",
            label,
            getattr(usage, "prompt_token_count", None),
            getattr(usage, "candidates_token_count", None),
            getattr(usage, "thoughts_token_count", None),
        )

    try:
        parsed = getattr(response, "parsed", None)
        if parsed is not None:
            return schema.model_validate(parsed)
        return schema.model_validate_json(response.text)
    except (ValidationError, ValueError, TypeError) as exc:
        raise GeminiStageError(f"Gemini returned an invalid answer during {label}") from exc


def _short(exc: Exception, limit: int = 160) -> str:
    """A one-line error message without request bodies or keys."""
    text = " ".join(str(exc).split())
    return text[:limit] + ("…" if len(text) > limit else "")
