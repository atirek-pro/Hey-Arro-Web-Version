"""HeyArro Web: FastAPI app serving the API and the static web UI on one port."""

import logging
from pathlib import Path

from fastapi import FastAPI, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.datastructures import UploadFile as StarletteUploadFile
from starlette.exceptions import HTTPException as StarletteHTTPException

from server import pipeline
from server.config import get_settings
from server.mock.sample import sample_png
from server.stages import segment, transcribe

WEB_DIR = Path(__file__).resolve().parents[1] / "web"

logging.basicConfig(
    level=get_settings().log_level,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("heyarro")

app = FastAPI(title="HeyArro Web", version="0.1.0")


def error_response(status: int, stage: str, message: str) -> JSONResponse:
    """The one error shape the UI understands: shown in the status pill."""
    return JSONResponse(status_code=status, content={"ok": False, "error": {"stage": stage, "message": message}})


@app.exception_handler(RequestValidationError)
async def _validation_error(request: Request, exc: RequestValidationError):
    return error_response(422, "request", "The request was missing something. Please try again.")


@app.exception_handler(StarletteHTTPException)
async def _http_error(request: Request, exc: StarletteHTTPException):
    if request.url.path.startswith("/api/"):
        return error_response(exc.status_code, "request", str(exc.detail))
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


@app.exception_handler(Exception)
async def _unexpected_error(request: Request, exc: Exception):
    # Log the type only: the request may carry a screenshot or audio.
    logger.error("Unhandled %s on %s", type(exc).__name__, request.url.path)
    return error_response(500, "server", "Something went wrong on the server. Please try again.")


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/api/status")
def status():
    settings = get_settings()
    return {
        "gemini_key_set": settings.gemini_key_set,
        "model": settings.gemini_model,
        "mode": settings.mode,
        "whisper": {"model": settings.whisper_model_size, "loaded": transcribe.model_loaded()},
        "ocr": {"available": segment.tesseract_available(), "languages": settings.ocr_languages},
    }


@app.get("/api/sample.png")
def sample_image():
    return Response(content=sample_png(), media_type="image/png", headers={"Cache-Control": "public, max-age=3600"})


async def _read_upload(upload: UploadFile, limit: int, what: str) -> bytes:
    data = await upload.read(limit + 1)
    if len(data) > limit:
        raise pipeline.StageFailed("request", f"The {what} is too large (limit {limit // (1024 * 1024)} MB).", 413)
    return data


@app.post("/api/ask")
async def ask(request: Request):
    """Answer one question about one screenshot.

    Multipart fields: ``text`` (typed question) and/or ``audio`` (a recording),
    and ``screenshot``: an image file, or the string ``sample`` (also the default).
    """
    settings = get_settings()
    try:
        form = await request.form()
    except Exception:
        return error_response(400, "request", "Send the question as multipart form data.")

    try:
        screenshot = form.get("screenshot")
        screenshot_bytes = None
        if isinstance(screenshot, StarletteUploadFile):
            screenshot_bytes = await _read_upload(screenshot, settings.max_upload_bytes, "screenshot")
            if not screenshot_bytes:
                screenshot_bytes = None
        elif screenshot not in (None, "", "sample"):
            raise pipeline.StageFailed("request", "screenshot must be an image file or the word 'sample'.")

        audio = form.get("audio")
        audio_bytes = audio_type = None
        if isinstance(audio, StarletteUploadFile):
            audio_bytes = await _read_upload(audio, settings.max_upload_bytes, "recording")
            audio_type = audio.content_type

        text = form.get("text")
        text = text if isinstance(text, str) else None

        image, png = await run_in_threadpool(pipeline.prepare_screenshot, screenshot_bytes)
        result = await run_in_threadpool(
            pipeline.run, settings, image, png, screenshot_bytes is None, text, audio_bytes, audio_type
        )
    except pipeline.StageFailed as exc:
        return error_response(exc.status, exc.stage, exc.message)
    finally:
        await form.close()
    return result


app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
