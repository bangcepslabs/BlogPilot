#!/usr/bin/env bash
set -Eeuo pipefail

umask 077
authority_file=/var/lib/blogpilot-publisher/Xauthority
install -m 0600 /dev/null "$authority_file"
cookie="$(mcookie)"
printf 'add :99 . %s\n' "$cookie" | xauth -f "$authority_file" -q
unset cookie
export DISPLAY=:99
export XAUTHORITY="$authority_file"

/usr/bin/Xvfb :99 -auth "$XAUTHORITY" -screen 0 1440x1000x24 -nolisten tcp &
xvfb_pid=$!
worker_pid=
cleanup() {
  exit_code=$?
  trap - EXIT INT TERM
  if [[ -n "${worker_pid}" ]]; then kill "${worker_pid}" 2>/dev/null || true; fi
  if [[ -n "${worker_pid}" ]]; then wait "${worker_pid}" 2>/dev/null || true; fi
  kill "${xvfb_pid}" 2>/dev/null || true
  wait "${xvfb_pid}" 2>/dev/null || true
  rm -f -- "$authority_file"
  exit "$exit_code"
}
trap cleanup EXIT
trap 'exit 130' INT
# A systemd stop is an expected termination of the supervisor. If only the
# child exits 143, `wait` still propagates that non-zero status as a failure.
trap 'exit 0' TERM

for attempt in {1..50}; do
  if ! kill -0 "$xvfb_pid" 2>/dev/null; then
    wait "$xvfb_pid"
    exit 1
  fi
  if xdpyinfo >/dev/null 2>&1; then
    break
  fi
  sleep 0.1
done
if ! xdpyinfo >/dev/null 2>&1; then
  echo "Xvfb did not become ready" >&2
  exit 1
fi

/opt/blogpilot-publisher/venv/bin/python /opt/blogpilot/scripts/run_tistory_publisher.py --watch &
worker_pid=$!
wait "${worker_pid}"
