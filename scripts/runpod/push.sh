#!/usr/bin/env bash
# Copy the project (code + datasets definitions, no .venv / .data / caches) to a RunPod pod over SSH.
#     bash scripts/runpod/push.sh <ip> <port> [ssh-key]
# The IP and port are the pod's "SSH over exposed TCP" values in the RunPod console.
# REMOTE_DIR: where the project goes (default /workspace/edi; /root/edi on the container disk).
set -euo pipefail
cd "$(dirname "$0")/../.."
IP="$1"; PORT="$2"; KEY="${3:-$HOME/.ssh/runpod_airt}"; REMOTE="${REMOTE_DIR:-/workspace/edi}"
SSH=(ssh -p "$PORT" -i "$KEY" -o StrictHostKeyChecking=accept-new "root@$IP")
ARCHIVE="$(mktemp -d)/edi.tgz"
tar --exclude=./.venv --exclude=./.data --exclude=./.bench --exclude=./.bench-load --exclude=./.env \
    --exclude='*/__pycache__' --exclude=./.mypy_cache --exclude=./.ruff_cache --exclude=./.pytest_cache \
    -czf "$ARCHIVE" .
echo "archive: $(du -h "$ARCHIVE" | cut -f1)"
scp -P "$PORT" -i "$KEY" -o StrictHostKeyChecking=accept-new "$ARCHIVE" "root@$IP:$REMOTE.tgz"
# --no-same-owner: the RunPod network volume refuses the Windows uid/gid stored in the archive
"${SSH[@]}" "mkdir -p $REMOTE && tar --no-same-owner -xzf $REMOTE.tgz -C $REMOTE && rm $REMOTE.tgz && echo 'code in $REMOTE'"
