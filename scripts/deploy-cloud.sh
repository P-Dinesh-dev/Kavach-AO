#!/usr/bin/env bash
# Deploy Kavach to the Azure VM. Runbook: infra/cloud/README.md.
#
#   scripts/deploy-cloud.sh azureuser@1.2.3.4              ship code, rebuild and start the stack
#   scripts/deploy-cloud.sh azureuser@1.2.3.4 --sync-data  also copy data/{evidence,reports,replays} into the volume
#
# Ships committed code only (git archive HEAD), plus uv.lock when it is untracked. Never copies .env
# (the main session puts it at /opt/kavach/.env) and never copies data/ as code. Needs git, tar, gzip, ssh, scp.
set -euo pipefail

REMOTE_DIR="/opt/kavach"
COMPOSE_FILE="docker-compose.cloud.yml"
DATA_VOLUME="kavach_kavach-data"   # compose project "kavach" + volume "kavach-data"

usage() {
  echo "usage: $0 <user@host> [--sync-data]" >&2
  exit 2
}

die() {
  echo "error: $*" >&2
  exit 1
}

[ $# -ge 1 ] || usage
TARGET="$1"
shift
case "$TARGET" in
  -*|"") usage ;;
esac

SYNC_DATA=0
for arg in "$@"; do
  case "$arg" in
    --sync-data) SYNC_DATA=1 ;;
    *) usage ;;
  esac
done

for tool in git tar gzip ssh scp; do
  command -v "$tool" >/dev/null 2>&1 || die "missing tool on this machine: $tool"
done

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
TAR="$WORK/kavach-src.tar"
ARCHIVE="$WORK/kavach-src.tar.gz"

# SSH first: a firewall that no longer allows this PC's IP used to show up as "the .env is missing".
echo "Checking SSH to $TARGET"
ssh -o ConnectTimeout=15 "$TARGET" true \
  || die "cannot reach $TARGET over SSH. If this PC's public IP changed, update the Azure NSG rule allow-ssh-admin (kavach-vmNSG) first."

# The VM must already hold its .env before any code lands there.
echo "Checking $TARGET for $REMOTE_DIR/.env"
ssh "$TARGET" "mkdir -p '$REMOTE_DIR' && test -f '$REMOTE_DIR/.env'" \
  || die "$REMOTE_DIR/.env is missing on the VM. The main session must copy it there before deploying."

echo "Packing committed source (HEAD)"
git archive --format=tar HEAD -- . ':(exclude).env' ':(exclude)data' > "$TAR"

if [ -f uv.lock ] && ! git ls-files --error-unmatch uv.lock >/dev/null 2>&1; then
  echo "Adding untracked uv.lock"
  tar -C "$ROOT" -rf "$TAR" uv.lock
fi

gzip -9 -n -c "$TAR" > "$ARCHIVE"
echo "Uploading $(du -h "$ARCHIVE" | cut -f1) to $TARGET:$REMOTE_DIR"
scp -q "$ARCHIVE" "$TARGET:$REMOTE_DIR/kavach-src.tar.gz"

echo "Extracting on the VM"
ssh "$TARGET" "cd '$REMOTE_DIR' && tar -xzf kavach-src.tar.gz && rm -f kavach-src.tar.gz"

echo "Building and starting the stack"
ssh "$TARGET" "cd '$REMOTE_DIR' && docker compose -f '$COMPOSE_FILE' up -d --build && docker compose -f '$COMPOSE_FILE' ps"

if [ "$SYNC_DATA" -eq 1 ]; then
  SYNC_DIRS=()
  for d in evidence reports replays; do
    if [ -d "$ROOT/data/$d" ]; then
      SYNC_DIRS+=("$d")
    fi
  done

  if [ ${#SYNC_DIRS[@]} -eq 0 ]; then
    echo "No data/{evidence,reports,replays} found locally; nothing to sync"
  else
    # Extract-only: existing files with the same name are overwritten, nothing on the VM is deleted.
    # Files must belong to uid 1000 (the API user) or the Translator cannot write reports.
    echo "Syncing ${SYNC_DIRS[*]} into volume $DATA_VOLUME"
    tar -C "$ROOT/data" -czf - "${SYNC_DIRS[@]}" \
      | ssh "$TARGET" "docker run --rm -i -v $DATA_VOLUME:/data alpine sh -c 'tar -xzf - -C /data --no-same-owner && chown -R 1000:1000 /data'"
  fi
fi

echo "Done."
