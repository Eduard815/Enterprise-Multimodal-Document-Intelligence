#!/usr/bin/env bash
# Copy the benchmark reports made on the pod back into benchmarks/reports/ (only *_runpod* files).
#     bash scripts/runpod/pull_reports.sh <ip> <port> [ssh-key]
# REMOTE_DIR: the project folder on the pod (default /workspace/edi; /root/edi on the container disk).
set -euo pipefail
cd "$(dirname "$0")/../.."
IP="$1"; PORT="$2"; KEY="${3:-$HOME/.ssh/runpod_airt}"; REMOTE="${REMOTE_DIR:-/workspace/edi}"
ssh -p "$PORT" -i "$KEY" "root@$IP" "cd $REMOTE/benchmarks/reports && tar -czf - *runpod*" \
  | tar -xzf - -C benchmarks/reports
ls -1 benchmarks/reports | grep runpod
