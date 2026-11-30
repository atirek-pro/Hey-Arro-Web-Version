"""Shared enums and limits, ported from the original ``provider.py`` contracts."""

from enum import Enum


class GeminiStageError(RuntimeError):
    """A Gemini stage failed; the message is safe to show to the user."""


class ResponseCategory(str, Enum):
    """What kind of help a question asks for, given what is on screen."""

    TEACHING = "teaching"
    INSTRUCTING = "instructing"
    GUIDING = "guiding"
    INFORMATIVE = "informative"
    FALLBACK = "fallback"


class VisualAction(str, Enum):
    """What the overlay should do on the screen for one step (the original mark list)."""

    POINT = "point"
    CIRCLE = "circle"
    UNDERLINE = "underline"
    ARROW = "arrow"
    HIGHLIGHT = "highlight"
    DRAW = "draw"
    RECTANGLE = "rectangle"
    FILL_CIRCLE = "fill_circle"
    MARKER = "marker"
    FOCUS_FRAME = "focus_frame"
    SPOTLIGHT = "spotlight"
    BEACON = "beacon"
    GLOW = "glow"
    BRACKET = "bracket"
    WAVY_UNDERLINE = "wavy_underline"
    STRIKE = "strike"
    CROSS = "cross"
    CHECK = "check"
    CURSOR_CLICK = "cursor_click"
    BADGE = "badge"
    CALLOUT = "callout"
    KEY_BADGE = "key_badge"
    SCROLL_HINT = "scroll_hint"
    CONNECTOR = "connector"
    MAGNIFIER = "magnifier"
    NONE = "none"


SCROLL_DIRECTIONS = ("up", "down")
MAX_LABEL_CHARS = 40
MAX_KEYS = 4

# Handwriting a step may add to the screen (a formula, a worked step, a note...).
WRITE_KINDS = ("formula", "note", "quote", "steps")
MAX_WRITE_LINES = 3
MAX_WRITE_CHARS = 40
