"""HeyArro Web: FastAPI app serving the API and the static web UI on one port."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

WEB_DIR = Path(__file__).resolve().parents[1] / "web"

app = FastAPI(title="HeyArro Web", version="0.1.0")


@app.get("/health")
def health():
    return {"ok": True}


app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
