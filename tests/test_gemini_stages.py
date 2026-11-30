"""The Gemini path, end to end, against a fake SDK client (no network, no key)."""

from types import SimpleNamespace

import pytest

from tests.conftest import assert_valid_box

CANNED = {
    "_Selection": {
        "response_category": "teaching",
        "confidence": 0.92,
        "reason": "Asks what a concept on screen means.",
        "segments": [{"segment_id": 1, "score": 9}, {"segment_id": 999, "score": 5}],
    },
    "_Plan": {
        "goal": "Understand the base case.",
        "approach": "Point at it, then say what it does.",
        "steps": [
            {"purpose": "Show the base case", "target": "the line 'return 1'", "segment_ids": [1],
             "visual_action": "underline", "key_points": ["base case"]},
            {"purpose": "Say why it matters", "target": "the line 'return 1'", "segment_ids": [1],
             "visual_action": "draw", "key_points": ["stops recursion"],
             "write": ["Stops recursion"], "write_kind": "note"},
            {"purpose": "Glow the function", "target": "the function name", "segment_ids": [],
             "visual_action": "beacon", "key_points": []},
        ],
        "caveats": [],
    },
    # [ymin, xmin, ymax, xmax] on a 0-1000 scale of whatever image was sent.
    "_Located": {"found": True, "box_2d": [300, 100, 700, 900]},
    "_Response": {
        "sentences": [
            {"step": 1, "text": "This line is the base case."},
            {"step": 2, "text": "It stops the recursion."},
            {"step": 3, "text": "And this is the function."},
            {"step": 42, "text": "A sentence for a step that does not exist."},
        ]
    },
}


class FakeModels:
    def __init__(self):
        self.calls = []

    def generate_content(self, model, contents, config):
        name = config.response_schema.__name__
        self.calls.append((name, config.system_instruction))
        return SimpleNamespace(parsed=CANNED[name], usage_metadata=None)


@pytest.fixture
def fake_gemini(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaSyFakeButRealLookingKey123")
    monkeypatch.setenv("MOCK_DELAY_SECONDS", "0")
    models = FakeModels()
    monkeypatch.setattr("server.gemini.client.build_client", lambda *a, **k: SimpleNamespace(models=models))
    return models


def test_gemini_pipeline_shape(client, fake_gemini, monkeypatch, uploaded_png):
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaSyFakeButRealLookingKey123")
    body = client.post(
        "/api/ask",
        data={"text": "what is base case again?"},
        files={"screenshot": ("code.png", uploaded_png, "image/png")},
    ).json()

    assert body["mode"] == "gemini" and body["warning"] is None
    assert body["language"] == "english" and body["category"] == "teaching"
    first, second, third = body["steps"]  # the sentence for unknown step 42 is dropped

    assert first["sentence"] == "This line is the base case." and first["mark"] == "underline"
    assert second["mark"] == "write"
    assert second["write"] == {"kind": "note", "lines": ["Stops recursion"]}
    assert third["mark"] == "circle" and third["original_mark"] == "beacon"
    for step in body["steps"]:
        assert_valid_box(step, body["screen"])

    names = [name for name, _ in fake_gemini.calls]
    assert names[0] == "_Selection" and names[1] == "_Plan" and names[-1] == "_Response"
    assert "_Located" in names


def test_compose_prompt_asks_for_hinglish(client, fake_gemini, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaSyFakeButRealLookingKey123")
    body = client.post("/api/ask", data={"text": "export kaise karu?"}).json()
    assert body["mode"] == "gemini" and body["language"] == "hinglish"
    compose_instruction = [instruction for name, instruction in fake_gemini.calls if name == "_Response"][0]
    assert "Hinglish" in compose_instruction
    assert "Export button pe click karo" in compose_instruction


def test_gemini_fallback_category_skips_planning(client, fake_gemini, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaSyFakeButRealLookingKey123")
    monkeypatch.setitem(CANNED, "_Selection", {**CANNED["_Selection"], "response_category": "fallback"})
    body = client.post("/api/ask", data={"text": "tell me a joke"}).json()
    assert body["category"] == "fallback"
    assert [name for name, _ in fake_gemini.calls] == ["_Selection"]
    assert body["steps"][0]["mark"] is None
