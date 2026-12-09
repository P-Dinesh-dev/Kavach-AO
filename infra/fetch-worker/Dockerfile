# Fetch worker image. Build from the repository root:
#   docker build -f infra/fetch-worker/Dockerfile -t kavach-fetch-worker .
FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    WORKER_REGION=unset

WORKDIR /srv

RUN pip install --no-cache-dir \
        httpx pydantic pydantic-settings fastapi uvicorn selectolax dnspython rapidfuzz \
    && useradd --create-home --uid 10001 worker

# Only what the fetcher needs: the shared tools, the frozen core settings/models, and this app.
COPY tools/ ./tools/
COPY agents/__init__.py ./agents/__init__.py
COPY agents/core/ ./agents/core/
COPY infra/fetch-worker/app.py ./app.py

USER worker
EXPOSE 8080

# FETCH_WORKER_TOKEN must be set at run time (never baked into the image).
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8080"]
