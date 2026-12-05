FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    MODEL_CACHE_DIR=/app/model_cache \
    EVALUATION_OUTPUT_PATH=/app/evaluation_results \
    EVALUATION_DATASET_PATH=/app/evaluation_results/echo_eval_dataset.jsonl

WORKDIR /app

# Install minimal system dependencies for PyMuPDF, Tesseract OCR, and libpq
RUN apt-get update && apt-get install -y --no-install-recommends \
    tesseract-ocr \
    libpq5 \
    curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /app/requirements.txt
RUN pip install --upgrade pip && \
    pip install torch --index-url https://download.pytorch.org/whl/cpu && \
    pip install --extra-index-url https://download.pytorch.org/whl/cpu -r /app/requirements.txt

COPY . /app

RUN mkdir -p /app/model_cache /app/evaluation_results && \
    useradd -m -u 10001 echo && \
    chown -R echo:echo /app /app/model_cache /app/evaluation_results && \
    chmod 755 /app/model_cache /app/evaluation_results
USER echo

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD curl -f "http://localhost:${PORT:-8000}/api/v1/health" || exit 1

CMD ["sh", "-c", "exec uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000}"]
