#!/usr/bin/env bash
# The one test command: every offline test, with coverage (fails under 60 %, see [tool.coverage.report]),
# then the web type check. Reports land in reports/coverage/ (HTML) and reports/coverage.xml.
#
# Usage:  scripts/test.sh               # everything
#         scripts/test.sh --no-web      # Python only
#         scripts/test.sh -k rbac       # extra arguments go to pytest (coverage still applies)
#
# Python: on the Windows PC this runs through scripts/py (the venv launcher is blocked by Avast there).
# Everywhere else it runs `python` from PATH. Override with KAVACH_PYTHON=/path/to/python.
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT" || exit 2

RUN_WEB=1
PYTEST_ARGS=()
for arg in "$@"; do
  case "$arg" in
    --no-web) RUN_WEB=0 ;;
    *) PYTEST_ARGS+=("$arg") ;;
  esac
done

APPDATA_DIR="${APPDATA:-$HOME/AppData/Roaming}"
WRAPPER_PY="${KAVACH_PYTHON:-$APPDATA_DIR/uv/python/cpython-3.15-windows-x86_64-none/python.exe}"
if [ -f "$WRAPPER_PY" ] && [ -f "$ROOT/scripts/py" ]; then
  PY=(bash "$ROOT/scripts/py")
  echo "[test] Python: scripts/py (this PC)"
elif [ -n "${KAVACH_PYTHON:-}" ]; then
  PY=("$KAVACH_PYTHON")
  echo "[test] Python: $KAVACH_PYTHON"
elif command -v python3 >/dev/null 2>&1; then
  PY=(python3)
  echo "[test] Python: python3 from PATH"
else
  PY=(python)
  echo "[test] Python: python from PATH"
fi

mkdir -p reports
status=0

echo "[test] pytest with coverage"
"${PY[@]}" -m pytest --cov --cov-report=term --cov-report=html:reports/coverage \
  --cov-report=xml:reports/coverage.xml "${PYTEST_ARGS[@]+"${PYTEST_ARGS[@]}"}" || status=$?

if [ "$RUN_WEB" = 1 ]; then
  if [ -d apps/web/node_modules ] && command -v pnpm >/dev/null 2>&1; then
    echo "[test] web type check (pnpm exec tsc --noEmit in apps/web)"
    (cd apps/web && pnpm exec tsc --noEmit) || status=$?
  else
    echo "[test] web type check SKIPPED: needs apps/web/node_modules and pnpm (run scripts/setup.sh)"
  fi
fi

if [ "$status" -eq 0 ]; then
  echo "[test] PASSED. Coverage report: reports/coverage/index.html"
else
  echo "[test] FAILED (exit $status)"
fi
exit "$status"
