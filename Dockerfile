# Expense Claim Checker API image.
#   make docker-build             (passes GIT_SHA so /version reports the commit)
#   make docker-run               (uses .env; LLM_PROVIDER=none needs no key)
# Python 3.10, the lowest version we support, so the image runs exactly what CI tests.
FROM python:3.10-slim

ARG GIT_SHA=unknown
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    GIT_SHA=${GIT_SHA}

WORKDIR /app

# Dependencies first: this layer is rebuilt only when requirements.txt changes.
COPY requirements.txt .
RUN pip install -r requirements.txt

# Only what the API reads at runtime: the code and the contracts (JSON Schemas, samples for /docs).
COPY contracts ./contracts
COPY src ./src

# Run as a non-root user; data/cache is the extractor's LLM cache and must be writable.
RUN useradd --create-home --uid 10001 app \
    && mkdir -p data/cache \
    && chown -R app:app data
USER app

# Port 8000, or the one a host assigns in PORT (Render, Railway, Fly.io).
ENV PORT=8000
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ[\"PORT\"]}/health', timeout=4)"

# exec: uvicorn becomes PID 1 and receives the host's stop signal directly.
CMD ["sh", "-c", "exec uvicorn src.api.main:app --host 0.0.0.0 --port \"$PORT\" --proxy-headers --forwarded-allow-ips='*'"]
