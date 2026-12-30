#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
if [[ "$(id -u)" -eq 0 ]]; then
  echo "Run this installer as the repository owner; it uses sudo only for fixed install operations." >&2
  exit 1
fi
[[ -x /opt/blogpilot-runtime/venv/bin/python ]] || {
  echo "The BlogPilot Python 3.12 runtime is missing." >&2
  exit 1
}
[[ -d /opt/blogpilot/.git ]] || {
  echo "Expected the existing BlogPilot checkout at /opt/blogpilot." >&2
  exit 1
}

sudo install -d -o root -g root -m 0755 /usr/local/libexec
sudo install -o root -g root -m 0640 "$ROOT/scripts/auto_deploy_release.py" \
  /usr/local/libexec/blogpilot-auto-deploy
sudo install -o root -g root -m 0750 "$ROOT/scripts/deploy_release.sh" \
  /usr/local/libexec/blogpilot-deploy-release
sudo install -o root -g root -m 0640 "$ROOT/scripts/verify_restore.py" \
  /usr/local/libexec/blogpilot-verify-restore
sudo install -o root -g root -m 0644 "$ROOT/deploy/systemd/blogpilot-auto-deploy.service" \
  /etc/systemd/system/blogpilot-auto-deploy.service
sudo install -o root -g root -m 0644 "$ROOT/deploy/systemd/blogpilot-auto-deploy.timer" \
  /etc/systemd/system/blogpilot-auto-deploy.timer
sudo install -d -o root -g root -m 0755 /etc/blogpilot
if ! sudo test -e /etc/blogpilot/auto-deploy.env; then
  sudo install -o root -g root -m 0600 "$ROOT/deploy/auto-deploy.env.example" \
    /etc/blogpilot/auto-deploy.env
else
  POLICY_OWNER_MODE="$(sudo stat -c '%U:%G:%a' /etc/blogpilot/auto-deploy.env)"
  [[ "$POLICY_OWNER_MODE" == "root:root:600" ]] || {
    echo "Existing auto-deploy policy must be root-owned with mode 0600 (found $POLICY_OWNER_MODE)." >&2
    exit 1
  }
fi
sudo systemd-analyze verify /etc/systemd/system/blogpilot-auto-deploy.service \
  /etc/systemd/system/blogpilot-auto-deploy.timer
sudo systemctl daemon-reload
sudo systemctl enable --now blogpilot-auto-deploy.timer
echo "Release watcher installed. Automatic deployment remains disabled until the root-owned policy explicitly enables it."
