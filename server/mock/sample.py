"""The built-in sample screenshot: a generic music mixer drawn with Pillow.

It is generated in code (no binary in the repo, no real brand or logo) and its
layout is kept in ``ELEMENTS`` so the hand-written sample answers can point at
exact boxes that always match the picture.

Boxes are ``(left, top, right, bottom)`` in pixels of the 1280x720 image.
"""

from __future__ import annotations

from functools import lru_cache
from io import BytesIO

from PIL import Image, ImageDraw, ImageFont

WIDTH, HEIGHT = 1280, 720
CHANNELS = ["Kick", "Snare", "HiHat", "Bass", "Keys", "Vocals", "Synth", "Pads"]
# Fader position of each channel, 0 = bottom (quiet) .. 1 = top (loud).
LEVELS = [0.62, 0.55, 0.40, 0.86, 0.48, 0.66, 0.44, 0.35]
TEMPO = 120

STRIP_LEFT, STRIP_STEP, STRIP_WIDTH = 100, 104, 76
STRIP_TOP, STRIP_BOTTOM = 180, 560
FADER_TOP, FADER_BOTTOM = 300, 520

BG = (24, 26, 34)
PANEL = (34, 37, 48)
PANEL_EDGE = (58, 62, 78)
TEXT = (232, 234, 242)
MUTED = (150, 156, 175)
ACCENT = (255, 140, 66)
GREEN = (88, 200, 120)


def _font(size: int):
    return ImageFont.load_default(size=size)


def _strip_x(index: int) -> int:
    return STRIP_LEFT + index * STRIP_STEP


def _knob_y(level: float) -> int:
    return round(FADER_BOTTOM - 14 - level * (FADER_BOTTOM - FADER_TOP - 28))


def _build_elements() -> dict[str, tuple[int, int, int, int]]:
    elements = {
        "title": (24, 18, 230, 46),
        "button:Play": (300, 16, 372, 48),
        "button:Stop": (384, 16, 456, 48),
        "button:Record": (468, 16, 560, 48),
        "tempo": (600, 16, 720, 48),
        "button:Export": (1150, 16, 1256, 48),
        "mixer": (90, 140, 1110, 570),
        "strips": (STRIP_LEFT, STRIP_TOP, _strip_x(len(CHANNELS) - 1) + STRIP_WIDTH, STRIP_BOTTOM),
        "master": (960, STRIP_TOP, 1100, STRIP_BOTTOM),
        "fader:Master": (1010, FADER_TOP, 1050, FADER_BOTTOM),
        "effects": (1130, 180, 1260, 400),
        "status": (0, 684, WIDTH, HEIGHT),
    }
    for i, name in enumerate(CHANNELS):
        x = _strip_x(i)
        elements[f"strip:{name}"] = (x, STRIP_TOP, x + STRIP_WIDTH, STRIP_BOTTOM)
        elements[f"label:{name}"] = (x + 6, 188, x + 70, 212)
        elements[f"mute:{name}"] = (x + 8, 222, x + 34, 246)
        elements[f"solo:{name}"] = (x + 42, 222, x + 68, 246)
        elements[f"pan:{name}"] = (x + 22, 256, x + 54, 288)
        elements[f"fader:{name}"] = (x + 18, FADER_TOP, x + 58, FADER_BOTTOM)
        knob = _knob_y(LEVELS[i])
        elements[f"knob:{name}"] = (x + 10, knob - 9, x + 66, knob + 9)
    for j, effect in enumerate(["Reverb", "Delay", "Compressor"]):
        elements[f"effect:{effect}"] = (1140, 220 + j * 52, 1250, 256 + j * 52)
    return elements


ELEMENTS = _build_elements()


def box(name: str) -> list[int]:
    return list(ELEMENTS[name])


def _button(draw, rect, label, fill=PANEL, color=TEXT, size=16):
    draw.rounded_rectangle(rect, radius=6, fill=fill, outline=PANEL_EDGE, width=1)
    font = _font(size)
    w = draw.textlength(label, font=font)
    draw.text(((rect[0] + rect[2] - w) / 2, rect[1] + (rect[3] - rect[1] - size) / 2 - 1), label, font=font, fill=color)


def _centred(draw, rect, label, size, color):
    font = _font(size)
    w = draw.textlength(label, font=font)
    draw.text(((rect[0] + rect[2] - w) / 2, rect[1] + 2), label, font=font, fill=color)


def render() -> Image.Image:
    image = Image.new("RGB", (WIDTH, HEIGHT), BG)
    draw = ImageDraw.Draw(image)
    e = ELEMENTS

    # Top bar: title, transport, tempo, export.
    draw.rectangle((0, 0, WIDTH, 64), fill=(30, 32, 42))
    draw.text((24, 20), "Sample Mixer", font=_font(24), fill=TEXT)
    _button(draw, e["button:Play"], "Play", fill=(40, 70, 52), color=(200, 255, 215))
    _button(draw, e["button:Stop"], "Stop")
    _button(draw, e["button:Record"], "Record", fill=(84, 36, 40), color=(255, 205, 205))
    _button(draw, e["tempo"], f"{TEMPO} BPM", fill=(28, 30, 38), color=ACCENT)
    _button(draw, e["button:Export"], "Export", fill=(66, 52, 30), color=(255, 222, 180))

    draw.text((100, 110), "Mixer", font=_font(20), fill=MUTED)
    draw.rounded_rectangle(e["mixer"], radius=10, outline=PANEL_EDGE, width=1)

    for i, name in enumerate(CHANNELS):
        _draw_strip(draw, i, name, LEVELS[i])

    # Master strip.
    draw.rounded_rectangle(e["master"], radius=8, fill=(40, 36, 52), outline=PANEL_EDGE)
    _centred(draw, (960, 190, 1100, 212), "Master", 18, TEXT)
    fx0, fy0, fx1, fy1 = e["fader:Master"]
    draw.rounded_rectangle((fx0 + 16, fy0, fx1 - 16, fy1), radius=3, fill=(16, 17, 22))
    draw.rounded_rectangle((fx0 - 14, 352, fx1 + 14, 370), radius=4, fill=(210, 212, 220))
    for meter, level in ((975, 0.7), (1072, 0.66)):
        draw.rectangle((meter, FADER_TOP, meter + 10, FADER_BOTTOM), fill=(16, 17, 22))
        draw.rectangle((meter, FADER_BOTTOM - level * (FADER_BOTTOM - FADER_TOP), meter + 10, FADER_BOTTOM), fill=GREEN)
    _centred(draw, (960, 528, 1100, 552), "0.0 dB", 15, MUTED)

    # Effects panel.
    draw.rounded_rectangle(e["effects"], radius=8, fill=PANEL, outline=PANEL_EDGE)
    draw.text((1142, 190), "Effects", font=_font(17), fill=MUTED)
    for effect in ("Reverb", "Delay", "Compressor"):
        _button(draw, e[f"effect:{effect}"], effect, size=15)

    # Status bar.
    draw.rectangle(e["status"], fill=(30, 32, 42))
    draw.text((24, 692), f"Project: demo_song    48 kHz    {len(CHANNELS)} tracks    Saved", font=_font(16), fill=MUTED)
    return image


def _draw_strip(draw, index, name, level):
    e = ELEMENTS
    draw.rounded_rectangle(e[f"strip:{name}"], radius=8, fill=PANEL, outline=PANEL_EDGE)
    _centred(draw, e[f"label:{name}"], name, 17, TEXT)
    _button(draw, e[f"mute:{name}"], "M", size=14)
    _button(draw, e[f"solo:{name}"], "S", size=14)
    px0, py0, px1, py1 = e[f"pan:{name}"]
    draw.ellipse((px0, py0, px1, py1), fill=(22, 24, 30), outline=MUTED, width=2)
    cx, cy = (px0 + px1) / 2, (py0 + py1) / 2
    draw.line((cx, cy, cx, py0 + 4), fill=ACCENT, width=3)
    fx0, fy0, fx1, fy1 = e[f"fader:{name}"]
    draw.rounded_rectangle((fx0 + 16, fy0, fx1 - 16, fy1), radius=3, fill=(16, 17, 22))
    # Level meter beside the fader.
    draw.rectangle((fx1 + 4, fy0, fx1 + 10, fy1), fill=(16, 17, 22))
    draw.rectangle((fx1 + 4, fy1 - level * (fy1 - fy0), fx1 + 10, fy1), fill=GREEN if level < 0.8 else ACCENT)
    kx0, ky0, kx1, ky1 = e[f"knob:{name}"]
    draw.rounded_rectangle((kx0, ky0, kx1, ky1), radius=4, fill=(210, 212, 220))
    draw.line((kx0 + 6, (ky0 + ky1) / 2, kx1 - 6, (ky0 + ky1) / 2), fill=(90, 92, 100), width=2)
    db = round((level - 0.7) * 20, 1)
    x = _strip_x(index)
    _centred(draw, (x, 528, x + STRIP_WIDTH, 552), f"{db:+.1f}", 15, MUTED)


@lru_cache(maxsize=1)
def sample_png() -> bytes:
    """The sample screenshot as PNG bytes (rendered once per process)."""
    buffer = BytesIO()
    render().save(buffer, format="PNG", optimize=True)
    return buffer.getvalue()
