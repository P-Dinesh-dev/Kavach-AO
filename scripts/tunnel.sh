#!/usr/bin/env bash
# Forwards the remote Docker host's Kavach ports to this PC. Keep it running while the backend runs.
#   3001-3003  Playwright ws endpoints (desktop1..3)
#   6081-6083  noVNC (desktop1..3)
#   8088       lab replica
#   6379       redis
# Usage: scripts/tunnel.sh [ssh-host]     (default mokshith-pc, or KAVACH_SSH_HOST)
set -euo pipefail

HOST="${1:-${KAVACH_SSH_HOST:-mokshith-pc}}"
PORTS=(3001 3002 3003 6081 6082 6083 8088 6379 8090)

args=()
for p in "${PORTS[@]}"; do
  args+=(-L "${p}:127.0.0.1:${p}")
done

echo "Tunnelling ${PORTS[*]} via ${HOST} (Ctrl+C to stop)"
exec ssh -N -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 -o ServerAliveCountMax=3 \
  "${args[@]}" "${HOST}"
