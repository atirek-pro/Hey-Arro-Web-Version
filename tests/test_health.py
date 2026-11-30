import io
import re

from PIL import Image


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"ok": True}


def test_root_serves_the_heyarro_page(client):
    response = client.get("/")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    title = re.search(r"<title>(.*?)</title>", response.text).group(1)
    assert "HeyArro" in title
    assert "/app.js" in response.text
    # The key banner text the UI shows in mock mode.
    assert "Gemini key not set: showing sample answers" in response.text


def test_static_assets_are_served(client):
    for path, kind in [("/app.js", "javascript"), ("/marks.js", "javascript"), ("/speech.js", "javascript"), ("/styles.css", "css")]:
        response = client.get(path)
        assert response.status_code == 200, path
        assert kind in response.headers["content-type"], path


def test_sample_image_is_a_png(client):
    response = client.get("/api/sample.png")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    image = Image.open(io.BytesIO(response.content))
    assert image.size == (1280, 720)


def test_unknown_api_route_is_readable_json(client):
    response = client.get("/api/nothing-here")
    assert response.status_code == 404
    assert response.json()["ok"] is False
    assert "message" in response.json()["error"]
