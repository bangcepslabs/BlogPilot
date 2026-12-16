#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
export TZ=Asia/Seoul
export PYTHONUTF8=1
export PYTHONUNBUFFERED=1

if [[ $# -ne 1 ]]; then
  echo "Usage: run_codex_job_linux.sh JOB_ID|--check" >&2
  exit 2
fi
if [[ "$1" != "--check" && ! "$1" =~ ^[0-9]+$ ]]; then
  echo "Pass an explicit job ID; the Linux wrapper does not poll the queue." >&2
  exit 2
fi

exec python3 "$SCRIPT_DIR/run_codex_job.py" "$1"
