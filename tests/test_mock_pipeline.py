import io
import tempfile
import wave
from pathlib import Path

import pytest

from server import pipeline
from server.gemini.composer import attach_pointers, usable_action
from server.gemini.schema import GeminiStageError
from server.lang import detect_language
from server.mock.sample import render
from server.stages import segment, transcribe
from tests.conftest import assert_valid_box, needs_ffmpeg, needs_tesseract


def ask(client, **data):
    files = data.pop("files", None)
    return client.post("/api/ask", data=data, files=files)


# --- the sample screen ------------------------------------------------------------


def test_example_a_bass_ko_soft(client):
    body = ask(client, text="bass ko soft kaise karu?", screenshot="sample").json()
    assert body["ok"] is True
    assert body["mode"] == "mock"
    assert body["transcript"] == "bass ko soft kaise karu?"
    assert body["language"] == "hinglish"
    assert body["category"] == "instructing"
    assert [(s["sentence"], s["mark"], s["box"], s["centre"]) for s in body["steps"]] == [
        ("Yeh aapka Bass channel hai.", "circle", [412, 180, 488, 560], [450, 370]),
        ("Is fader ko thoda neeche kheencho.", "arrow", [430, 300, 470, 520], [450, 410]),
    ]


@pytest.mark.parametrize(
    "question, language, category",
    [
        ("How do I export this?", "english", "instructing"),
        ("What is a fader?", "english", "teaching"),
        ("where is the reverb?", "english", "guiding"),
        ("kitne channels hain?", "hinglish", "informative"),
        ("is anything clipping?", "english", "informative"),
        ("बास को कैसे कम करूँ", "hindi", "instructing"),
    ],
)
def test_sample_answers_have_valid_marks(client, question, language, category):
    body = ask(client, text=question).json()  # no screenshot field: the sample is the default
    assert body["language"] == language
    assert body["category"] == category
    assert body["steps"]
    for step in body["steps"]:
        assert step["sentence"]
        assert step["mark"] in pipeline.WEB_MARKS
        assert_valid_box(step, body["screen"])


def test_hindi_question_gets_a_devanagari_answer(client):
    body = ask(client, text="बास को कैसे कम करूँ").json()
    assert any("ऀ" <= ch <= "ॿ" for ch in body["steps"][0]["sentence"])
    assert "Bass" in body["steps"][0]["sentence"]  # on-screen labels stay in English
    assert body["voice"] == "hi-IN"


def test_greeting_is_a_fallback(client):
    body = ask(client, text="hello").json()
    assert body["category"] == "fallback"
    assert len(body["steps"]) == 1 and body["steps"][0]["mark"] is None
    assert [s["mode"] for s in body["stages"] if s["name"] in ("plan", "ground", "compose")] == ["skipped"] * 3


def test_every_stage_is_reported(client):
    body = ask(client, text="what is the tempo?").json()
    assert [s["name"] for s in body["stages"]] == list(pipeline.STAGE_NAMES)
    assert all("ms" in s for s in body["stages"])


def test_write_step_carries_a_board(client):
    body = ask(client, text="pan kya hota hai?").json()
    written = [s for s in body["steps"] if s.get("write")]
    assert written and 1 <= len(written[0]["write"]["lines"]) <= 3


# --- uploaded screenshots ----------------------------------------------------------


@needs_tesseract
def test_upload_circles_and_underlines_the_match(client, uploaded_png):
    body = ask(client, text="Export Settings kahan hai?", files={"screenshot": ("shot.png", uploaded_png, "image/png")}).json()
    assert body["mode"] == "mock" and body["screen"]["source"] == "upload"
    assert [s["mark"] for s in body["steps"]] == ["circle", "underline"]
    assert body["steps"][0]["sentence"] == "Yeh 'Export Settings' wala hissa hai."
    for step in body["steps"]:
        assert_valid_box(step, body["screen"])
    # The match is in the bottom-right corner where it was drawn.
    assert body["steps"][0]["box"][0] > 500 and body["steps"][0]["box"][1] > 350


@needs_tesseract
def test_upload_without_a_match_still_answers(client, uploaded_png):
    body = ask(client, text="where is the zebra?", files={"screenshot": ("shot.png", uploaded_png, "image/png")}).json()
    assert body["ok"] is True
    assert body["steps"][0]["mark"] is None
    assert "zebra" in body["steps"][0]["sentence"]


@needs_tesseract
def test_ocr_reads_the_sample_screen():
    # Spacing differs between Tesseract builds ("120 BPM" vs "120BPM"), so compare without it.
    texts = {s["text"].replace(" ", "") for s in segment.segment_screenshot(render())}
    for label in ("Export", "Bass", "Vocals", "Master", "120BPM"):
        assert label in texts


# --- errors are readable, never a stack trace --------------------------------------


def test_not_an_image(client):
    response = ask(client, text="hi", files={"screenshot": ("x.png", b"not an image", "image/png")})
    assert response.status_code == 422
    error = response.json()["error"]
    assert "PNG or JPG" in error["message"]
    assert "Traceback" not in response.text


def test_no_question(client):
    response = ask(client, screenshot="sample")
    assert response.status_code == 422
    assert "question" in response.json()["error"]["message"].lower()


def test_bad_screenshot_value(client):
    response = ask(client, text="hi", screenshot="desktop")
    assert response.status_code == 422
    assert response.json()["ok"] is False


def test_gemini_failure_falls_back_to_mock(client, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaSyFakeButRealLookingKey123")
    monkeypatch.setattr("server.gemini.client.build_client", lambda *a, **k: object())

    def broken(*args, **kwargs):
        raise GeminiStageError("Gemini request failed during select: 403 API key not valid")

    monkeypatch.setattr("server.stages.select.select", broken)
    body = ask(client, text="bass ko soft kaise karu?").json()
    assert body["ok"] is True
    assert body["mode"] == "mock"
    assert "403" in body["warning"]
    assert body["steps"][0]["box"] == [412, 180, 488, 560]


# --- audio ------------------------------------------------------------------------


def _wav_bytes(seconds=1.0, rate=16000):
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(b"\x00\x00" * int(seconds * rate))
    return buffer.getvalue()


@pytest.mark.parametrize(
    "no_speech, logprob, low",
    [(0.7, -0.2, True), (0.1, -1.3, True), (0.1, -0.2, False), (None, None, False)],
)
def test_low_confidence_rule(no_speech, logprob, low):
    assert transcribe.is_low_confidence(no_speech, logprob) is low


def test_noisy_audio_asks_to_repeat(client, monkeypatch):
    seen = {}

    def fake_to_wav(data, folder, content_type=None):
        seen["folder"] = Path(folder)
        path = Path(folder) / "question.wav"
        path.write_bytes(data)
        return path

    monkeypatch.setattr(pipeline.audio, "to_wav", fake_to_wav)
    monkeypatch.setattr(
        pipeline.transcribe,
        "transcribe_wav",
        lambda path, settings: {
            "text": "bass ko", "whisper_language": "hi", "duration": 1.2,
            "no_speech_prob": 0.82, "avg_logprob": -1.4, "low_confidence": True,
        },
    )
    body = ask(client, files={"audio": ("q.webm", b"fake-audio-bytes", "audio/webm")}).json()
    assert body["category"] == "fallback"
    assert body["language"] == "hinglish"
    assert body["steps"] == [{"sentence": "Thoda clearly dobara bolo?", "mark": None, "box": None, "centre": None}]
    # Privacy: the recording's temporary folder is gone once the answer is ready.
    assert not seen["folder"].exists()


@needs_ffmpeg
def test_silent_recording_end_to_end(client):
    """Real ffmpeg + real Whisper: silence must never be guessed into a question."""
    try:
        body = ask(client, files={"audio": ("q.wav", _wav_bytes(), "audio/wav")}).json()
    except Exception as exc:  # pragma: no cover
        pytest.fail(f"request crashed: {exc}")
    if not body.get("ok") and "could not be loaded" in body["error"]["message"]:
        pytest.skip("Whisper model not available offline")
    assert body["category"] == "fallback"
    assert body["steps"][0]["mark"] is None
    leftovers = list(Path(tempfile.gettempdir()).glob("heyarro-*"))
    assert leftovers == []


# --- small pure pieces ------------------------------------------------------------


@pytest.mark.parametrize(
    "text, language",
    [
        ("bass ko soft kaise karu?", "hinglish"),
        ("Export button kahan hai", "hinglish"),
        ("show me how to export this", "english"),
        ("what is base case again?", "english"),
        ("यह क्या है", "hindi"),
        ("", "english"),
    ],
)
def test_detect_language(text, language):
    assert detect_language(text) == language


@pytest.mark.parametrize(
    "action, has_box, has_write, expected",
    [
        ("circle", True, False, "circle"),
        ("beacon", True, False, "circle"),
        ("magnifier", True, False, "circle"),
        ("draw", True, False, "rectangle"),
        ("draw", True, True, "write"),
        ("none", False, True, "write"),
        ("arrow", False, False, None),
    ],
)
def test_unsupported_marks_become_circles(action, has_box, has_write, expected):
    assert pipeline.web_mark(action, has_box, has_write) == expected


def test_callout_without_label_falls_back_to_highlight():
    assert usable_action("callout", {"label": ""}) == "highlight"
    assert usable_action("callout", {"label": "Export"}) == "callout"


def test_pointers_are_attached_in_code():
    steps = [{"order": 1, "visual_action": "circle", "target": "Export button"}]
    pointers = {1: {"found": True, "box": {"left": 10, "top": 20, "width": 30, "height": 40}, "point": {"x": 25, "y": 40}}}
    result = attach_pointers([(0, "Sure."), (1, "Click Export.")], steps, pointers)
    opening, first = result["sentences"]
    assert opening["pointer"] is None
    assert first["pointer"]["box"] == {"left": 10, "top": 20, "width": 30, "height": 40}
    assert result["uncovered_steps"] == []
