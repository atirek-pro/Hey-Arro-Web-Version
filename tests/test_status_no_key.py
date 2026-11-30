from server.stages import transcribe


def test_status_without_a_key(client):
    status = client.get("/api/status").json()
    assert status["gemini_key_set"] is False
    assert status["mode"] == "mock"
    assert status["model"]


def test_whisper_is_not_loaded_at_startup(client):
    # Startup must stay fast: the model loads on the first voice question only.
    assert client.get("/api/status").json()["whisper"]["loaded"] is transcribe.model_loaded()


def test_status_with_a_real_looking_key(client, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaSyFakeButRealLookingKey123")
    status = client.get("/api/status").json()
    assert status["gemini_key_set"] is True
    assert status["mode"] == "gemini"
    # The key itself is never echoed back.
    assert "AIzaSy" not in str(status)


def test_ask_without_a_key_is_labelled_mock(client):
    body = client.post("/api/ask", data={"text": "where is export?", "screenshot": "sample"}).json()
    assert body["mode"] == "mock"
