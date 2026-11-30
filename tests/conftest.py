import io
import shutil

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

from server.main import app

needs_tesseract = pytest.mark.skipif(shutil.which("tesseract") is None, reason="Tesseract is not installed")
needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")


@pytest.fixture
def client(monkeypatch):
    """A client in mock mode, whatever the developer's own environment holds."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("MOCK_DELAY_SECONDS", "0")
    return TestClient(app)


@pytest.fixture
def uploaded_png():
    """A plain screenshot-like image with a few readable labels."""
    image = Image.new("RGB", (900, 500), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=28)
    draw.text((40, 40), "File   Edit   View   Help", font=font, fill="black")
    draw.text((40, 200), "def factorial(n): return 1", font=font, fill="black")
    draw.text((600, 400), "Export Settings", font=font, fill="black")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def assert_valid_box(step, screen):
    left, top, right, bottom = step["box"]
    assert 0 <= left < right <= screen["width"]
    assert 0 <= top < bottom <= screen["height"]
    cx, cy = step["centre"]
    assert left <= cx <= right and top <= cy <= bottom
