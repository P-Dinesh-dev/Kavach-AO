# API + orchestrator image (compose profile "full"). Build context is the repo root (see docker-compose.yml).
# Needs uv.lock at the repo root; generate it with the main session's `uv lock`, not from here.
FROM python:3.14-slim

# WeasyPrint system libraries for PDF reports. fonts-noto-core includes Noto Sans Telugu.
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz0b fonts-noto-core \
 && rm -rf /var/lib/apt/lists/*

# uv, copied from the official image. Pin a version here once the team settles on one.
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /usr/local/bin/

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PATH="/app/.venv/bin:${PATH}"

WORKDIR /app

# Dependencies first, so code changes do not reinstall everything. --python pins the base interpreter,
# which overrides the repo's .python-version.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project --python /usr/local/bin/python

COPY agents ./agents
COPY tools ./tools
COPY apps ./apps
COPY mcp_server ./mcp_server
COPY evals ./evals
COPY config ./config
RUN uv sync --frozen --no-dev --python /usr/local/bin/python

RUN useradd --create-home --uid 1000 kavach \
 && mkdir -p /app/data && chown kavach /app/data
USER kavach

ENV DATA_DIR=/app/data
EXPOSE 8000

CMD ["uvicorn", "apps.api.kavach_api.main:app", "--host", "0.0.0.0", "--port", "8000"]
