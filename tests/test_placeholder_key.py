import re
from pathlib import Path

import pytest

from server.config import get_settings, is_placeholder

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    "value",
    [None, "", "   ", "your-gemini-api-key", "YOUR-GEMINI-API-KEY", "'your-gemini-api-key'", '"your-key"', "your_key", "changeme"],
)
def test_placeholders_count_as_not_set(value):
    assert is_placeholder(value)


@pytest.mark.parametrize("value", ["AIzaSyD-not-a-placeholder", "abc123", "yourself-is-not-a-prefix-match?"])
def test_real_values_are_kept(value):
    # "yourself..." does not start with "your-" or "your_", so it is a value.
    assert not is_placeholder(value)


def test_placeholder_key_reports_false(client, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "your-gemini-api-key")
    assert get_settings().gemini_key_set is False
    status = client.get("/api/status").json()
    assert status["gemini_key_set"] is False
    assert status["mode"] == "mock"
    body = client.post("/api/ask", data={"text": "bass ko soft kaise karu?", "screenshot": "sample"}).json()
    assert body["mode"] == "mock"


def test_placeholder_numbers_fall_back_to_defaults(monkeypatch):
    monkeypatch.setenv("GEMINI_TIMEOUT_SECONDS", "your-timeout")
    monkeypatch.setenv("MAX_UPLOAD_MB", "not-a-number")
    settings = get_settings()
    assert settings.gemini_timeout_seconds == 60.0
    assert settings.max_upload_bytes == 10 * 1024 * 1024


def test_env_example_lists_every_variable():
    example = (ROOT / ".env.example").read_text(encoding="utf-8")
    listed = dict(re.findall(r"^([A-Z][A-Z0-9_]*)=(.*)$", example, flags=re.M))
    used = set(re.findall(r'_read\("([A-Z0-9_]+)"', (ROOT / "server" / "config.py").read_text(encoding="utf-8")))
    assert used, "config.py should read its settings with _read()"
    assert used <= set(listed), f"missing from .env.example: {sorted(used - set(listed))}"
    # The key in the example is a placeholder, so copying the file keeps mock mode.
    assert is_placeholder(listed["GEMINI_API_KEY"])


def test_env_file_is_git_ignored():
    gitignore = ROOT / ".gitignore"
    if not gitignore.exists():
        pytest.skip(".gitignore is not copied into the Docker image")
    ignored = gitignore.read_text(encoding="utf-8").splitlines()
    assert ".env" in ignored
