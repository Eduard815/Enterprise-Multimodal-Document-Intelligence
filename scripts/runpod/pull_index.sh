#!/usr/bin/env bash
# Copy a benchmark index built on the pod (for example with FIGURE_READER=ollama, charts read by the
# 27B vision model) back to the laptop, so the laptop uses it without running that model.
#     bash scripts/runpod/pull_index.sh <ip> <port> [index-dir] [ssh-key]
# index-dir defaults to data-real-fastembed (under .bench/). The download goes to a temporary folder
# first; only a complete copy replaces the laptop's, which is kept as <index-dir>.before-pull-<time>.
# REMOTE_DIR: the project folder on the pod (default /workspace/edi; /root/edi on the container disk).
set -euo pipefail
cd "$(dirname "$0")/../.."
IP="$1"; PORT="$2"; DIR="${3:-data-real-fastembed}"; KEY="${4:-$HOME/.ssh/runpod_airt}"
REMOTE="${REMOTE_DIR:-/workspace/edi}"
SSH=(ssh -p "$PORT" -i "$KEY" -o ServerAliveInterval=15 -o StrictHostKeyChecking=accept-new "root@$IP")
REMOTE_FILES="$("${SSH[@]}" "find $REMOTE/.bench/$DIR -type f | wc -l")"
TMP=".bench/.pull-$DIR"
rm -rf "$TMP" && mkdir -p "$TMP"
"${SSH[@]}" "cd $REMOTE/.bench && tar -czf - '$DIR'" | tar -xzf - -C "$TMP"
LOCAL_FILES="$(find "$TMP/$DIR" -type f | wc -l)"
if [ ! -f "$TMP/$DIR/edi.sqlite3" ] || [ "$LOCAL_FILES" -ne "$REMOTE_FILES" ]; then
  echo "incomplete copy ($LOCAL_FILES of $REMOTE_FILES files); the laptop index was not touched" >&2
  exit 1
fi
if [ -d ".bench/$DIR" ]; then
  BACKUP=".bench/$DIR.before-pull-$(date +%Y%m%d-%H%M%S)"
  mv ".bench/$DIR" "$BACKUP"
  echo "previous laptop index kept as $BACKUP"
fi
mv "$TMP/$DIR" ".bench/$DIR" && rmdir "$TMP"
echo "copied .bench/$DIR: $LOCAL_FILES files"
