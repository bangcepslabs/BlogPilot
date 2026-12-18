#!/usr/bin/env bash
set -Eeuo pipefail

/usr/bin/Xvfb :99 -screen 0 1440x1000x24 -nolisten tcp &
xvfb_pid=$!
worker_pid=
cleanup() {
  if [[ -n "${worker_pid}" ]]; then kill "${worker_pid}" 2>/dev/null || true; fi
  kill "${xvfb_pid}" 2>/dev/null || true
  wait "${xvfb_pid}" 2>/dev/null || true
}
trap cleanup EXIT INT TERM
export DISPLAY=:99
/opt/blogpilot-publisher/venv/bin/python /opt/blogpilot/scripts/run_tistory_publisher.py --watch &
worker_pid=$!
wait "${worker_pid}"
