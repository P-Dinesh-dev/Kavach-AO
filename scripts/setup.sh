#!/usr/bin/env bash
# One-command local setup: checks the tools, creates .env from .env.example (never overwrites an existing .env),
# installs the Python packages (uv sync) and the dashboard packages (pnpm install in apps/web), then prints the
# next steps.
#
# Usage:  scripts/setup.sh            # check and install
#         scripts/setup.sh --check    # only check the prerequisites, change nothing
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT" || exit 2
CHECK_ONLY=0
[ "${1:-}" = "--check" ] && CHECK_ONLY=1

MIN_PY_MAJOR=3
MIN_PY_MINOR=14
problems=0

have() { command -v "$1" >/dev/null 2>&1; }
note() { echo "[setup] $*"; }
bad() { echo "[setup] MISSING: $*"; problems=$((problems + 1)); }

note "checking prerequisites in $ROOT"

# Python 3.14 or newer (pyproject.toml: requires-python >=3.14). uv can fetch its own Python when it is missing.
PY_OK=0
for cand in python3 python; do
  if have "$cand" && "$cand" -c "import sys; raise SystemExit(sys.version_info < ($MIN_PY_MAJOR, $MIN_PY_MINOR))" 2>/dev/null; then
    PY_OK=1
    note "python: $("$cand" --version 2>&1) ($cand)"
    break
  fi
done
if have uv; then
  note "uv: $(uv --version 2>/dev/null)"
elif [ "$PY_OK" = 0 ]; then
  bad "Python ${MIN_PY_MAJOR}.${MIN_PY_MINOR}+ or uv (https://docs.astral.sh/uv/getting-started/installation/)"
fi

# Node.js and pnpm for the dashboard (apps/web).
if have node; then
  note "node: $(node --version)"
else
  bad "Node.js 20+ (https://nodejs.org)"
fi
if have pnpm; then
  note "pnpm: $(pnpm --version)"
elif have corepack; then
  note "pnpm: not installed; run 'corepack enable' once, then rerun this script"
else
  bad "pnpm (npm install -g pnpm, or corepack enable)"
fi

# Docker is optional: it runs the full stack (lab, Redis, live desktops, API). Without it, run the API directly.
if have docker && docker compose version >/dev/null 2>&1; then
  note "docker: $(docker --version) (optional, for the full stack)"
else
  note "docker: not found (optional; without it, run the API and dashboard directly, see below)"
fi

if [ "$problems" -gt 0 ]; then
  echo "[setup] $problems prerequisite(s) missing. Install them and run this script again."
  exit 1
fi
if [ "$CHECK_ONLY" = 1 ]; then
  note "prerequisites OK (check only, nothing changed)"
  exit 0
fi

# .env: copy the template once. An existing .env is never touched.
if [ -f .env ]; then
  note ".env exists: kept as it is"
else
  cp .env.example .env
  note ".env created from .env.example (blank secrets; fill in the keys you use)"
fi

# Python packages (uv creates .venv and installs everything in pyproject.toml, including dev tools).
if have uv; then
  note "uv sync (Python packages)"
  uv sync || { echo "[setup] uv sync failed"; exit 1; }
else
  note "uv is not installed: install the packages with 'python -m pip install -e .' or install uv and rerun"
fi

# Dashboard packages.
note "pnpm install (apps/web)"
(cd apps/web && pnpm install) || { echo "[setup] pnpm install failed"; exit 1; }

cat <<'EOF'

[setup] done. Next steps:

  Run the tests (one command, with coverage):
      scripts/test.sh

  Run the full local stack (lab site, Redis, live desktops, API), needs Docker:
      docker compose --profile full up -d --build
    The API is not published to the host in docker-compose.yml; use the local run below for the dashboard.

  Run the API and the dashboard without Docker:
      uv run python -m apps.api.kavach_api.cli serve --port 8001
      NEXT_PUBLIC_API_URL=http://localhost:8001 pnpm --dir apps/web dev     # then open http://localhost:3000

  Optional lab site (a fictional hacked college site for demos and tests):
      LAB_PORT=8088 uv run python lab/server.py
      # and in .env: ALLOW_LAB_TARGETS=true, then scan http://127.0.0.1:8088/

  Environment variables: see README.md ("Environment variables") and .env.example.
EOF
