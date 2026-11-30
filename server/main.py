"""HeyArro Web: FastAPI app serving the API and the static web UI on one port."""

import logging
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from server.config import get_settings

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
    }


app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
