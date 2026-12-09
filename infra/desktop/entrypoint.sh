#!/usr/bin/env bash
# Starts one live agent desktop inside its container.
#   Xvfb (display :99)  ->  fluxbox (window manager)  ->  x11vnc (localhost:5900, view-only)
#   ->  websockify/noVNC (0.0.0.0:6080)  ->  playwright run-server (0.0.0.0:3000, headed Chromium)
# Every process logs to the container's stdout/stderr. If any one of them exits, this script exits
# too, and the compose restart policy brings the whole desktop back up.
set -Eeuo pipefail

DISPLAY_NUM="${DISPLAY:-:99}"
DISPLAY_NUM="${DISPLAY_NUM#:}"
export DISPLAY=":${DISPLAY_NUM}"
GEOMETRY="${SCREEN_GEOMETRY:-1366x768x24}"
PW_PORT="${PLAYWRIGHT_PORT:-3000}"
VNC_PORT="${VNC_PORT:-5900}"
NOVNC_PORT="${NOVNC_PORT:-6080}"

# A restarted container keeps its filesystem, so remove a stale X lock from the last run.
rm -f "/tmp/.X${DISPLAY_NUM}-lock" "/tmp/.X11-unix/X${DISPLAY_NUM}"

shutdown() {
  echo "[desktop] stopping"
  kill -TERM $(jobs -p) 2>/dev/null || true
  exit 0
}
trap shutdown TERM INT

echo "[desktop] Xvfb ${DISPLAY} ${GEOMETRY}"
Xvfb "${DISPLAY}" -screen 0 "${GEOMETRY}" -nolisten tcp -ac +extension RANDR &

for _ in $(seq 1 100); do
  [ -S "/tmp/.X11-unix/X${DISPLAY_NUM}" ] && break
  sleep 0.2
done
[ -S "/tmp/.X11-unix/X${DISPLAY_NUM}" ] || { echo "[desktop] X server did not start"; exit 1; }

echo "[desktop] fluxbox"
fluxbox &

echo "[desktop] x11vnc on localhost:${VNC_PORT} (view-only, reached through noVNC)"
x11vnc -display "${DISPLAY}" -rfbport "${VNC_PORT}" -localhost -nopw \
  -shared -forever -viewonly -noxdamage -quiet &

echo "[desktop] noVNC on 0.0.0.0:${NOVNC_PORT}"
websockify --web /usr/share/novnc/ "${NOVNC_PORT}" "localhost:${VNC_PORT}" &

echo "[desktop] playwright run-server on 0.0.0.0:${PW_PORT} (headed Chromium per client connection)"
playwright run-server --port "${PW_PORT}" --host 0.0.0.0 &

# Block until the first child exits, then fail so Docker restarts the container.
set +e
wait -n
status=$?
echo "[desktop] a process exited with status ${status}; stopping desktop"
kill -TERM $(jobs -p) 2>/dev/null || true
exit "${status:-1}"
