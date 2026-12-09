#!/usr/bin/env bash
# Docker HEALTHCHECK for a live desktop: X socket, Playwright server port, and noVNC must all answer.
set -u

DISPLAY_NUM="${DISPLAY:-:99}"
DISPLAY_NUM="${DISPLAY_NUM#:}"

if [ ! -S "/tmp/.X11-unix/X${DISPLAY_NUM}" ]; then
  echo "X display :${DISPLAY_NUM} is down"
  exit 1
fi

if ! timeout 3 bash -c "exec 3<>/dev/tcp/127.0.0.1/${PLAYWRIGHT_PORT:-3000}" 2>/dev/null; then
  echo "playwright run-server is not accepting connections"
  exit 1
fi

if ! curl -fsS -o /dev/null --max-time 3 "http://127.0.0.1:${NOVNC_PORT:-6080}/vnc.html"; then
  echo "noVNC /vnc.html is not answering"
  exit 1
fi

exit 0
