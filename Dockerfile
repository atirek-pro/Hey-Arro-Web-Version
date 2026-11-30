FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HF_HOME=/opt/hf

# Tesseract (English + Hindi) for OCR segmentation, ffmpeg for browser audio.
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-hin ffmpeg \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

# Fetch the Whisper weights at build time so the first voice question does not
# wait on a download. The model is still loaded lazily, so startup stays fast.
# A failed download never fails the build: the app then fetches it on first use.
ARG PRELOAD_WHISPER=1
ARG WHISPER_MODEL_SIZE=base
RUN if [ "$PRELOAD_WHISPER" = "1" ]; then \
      python -c "from faster_whisper.utils import download_model; download_model('${WHISPER_MODEL_SIZE}')" \
      || echo "Whisper preload skipped; it will download on first use"; \
    fi

COPY pytest.ini .env.example .gitignore ./
COPY server ./server
COPY web ./web
COPY tests ./tests

RUN useradd --create-home --uid 1000 heyarro && mkdir -p /opt/hf && chown -R heyarro /app /opt/hf
USER heyarro

EXPOSE 3000
HEALTHCHECK --interval=15s --timeout=3s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:3000/health', timeout=2)" || exit 1

CMD ["uvicorn", "server.main:app", "--host", "0.0.0.0", "--port", "3000"]
