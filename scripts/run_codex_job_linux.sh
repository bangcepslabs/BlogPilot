#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
export TZ=Asia/Seoul
export PYTHONUTF8=1
export PYTHONUNBUFFERED=1

if [[ $# -ne 1 ]]; then
  echo "Usage: run_codex_job_linux.sh JOB_ID|--check|--watch" >&2
  exit 2
fi
if [[ "$1" != "--check" && "$1" != "--watch" ]]; then
  case "$1" in
    ''|*[!0-9]*)
      echo "Pass an explicit job ID, --check, or --watch." >&2
      exit 2
      ;;
  esac
fi

exec python3 "$SCRIPT_DIR/run_codex_job.py" "$1"
