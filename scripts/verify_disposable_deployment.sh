#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

if [[ "$(id -u)" -ne 0 ]]; then
  echo "Run this verifier in the disposable Ubuntu test VM as root." >&2
  exit 2
fi
[[ "${1:-}" == "--confirm-disposable-test" ]] || {
  echo "Pass --confirm-disposable-test to create uniquely named disposable Docker resources." >&2
  exit 2
}
for command_name in docker systemctl systemd-run systemd-analyze runuser git jq curl python3; do
  command -v "$command_name" >/dev/null || {
    echo "Required disposable-test command is unavailable: $command_name" >&2
    exit 2
  }
done
docker info >/dev/null

SOURCE_REPOSITORY="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
TEST_UID="${BLOGPILOT_DISPOSABLE_TEST_UID:-1000}"
TEST_OWNER="$(getent passwd "$TEST_UID" | cut -d: -f1)"
[[ -n "$TEST_OWNER" && "$TEST_OWNER" != root ]] || {
  echo "A non-root Ubuntu test owner is required." >&2
  exit 2
}
run_as_test_owner() { runuser -u "$TEST_OWNER" -- "$@"; }
SOURCE_SHA="$(run_as_test_owner git -C "$SOURCE_REPOSITORY" rev-parse HEAD)"
PREFIX="blogpilot-disposable-$(date -u +%Y%m%d%H%M%S)-$$"
WORK_DIR="/var/tmp/$PREFIX"
REPOSITORY="$WORK_DIR/repository"
TOOLS_DIR="$WORK_DIR/tools"
BACKUP_DIR="$WORK_DIR/backups"
STATE_DIR="$WORK_DIR/state"
BACKUP_ENV="$WORK_DIR/backup.env"
BACKUP_RUNNER="$WORK_DIR/run-backup.sh"
COMPOSE_FILE="$WORK_DIR/compose.yaml"
BACKUP_UNIT="$PREFIX-backup.service"
WORKER_UNIT="$PREFIX-worker.service"
PUBLISHER_UNIT="$PREFIX-publisher.service"
CODEX_UNIT_GLOB="$PREFIX-codex@*.service"
APP_CONTAINER="$PREFIX-app"
APP_IMAGE="$PREFIX-app"
DATA_VOLUME="$PREFIX-data"
PROJECT="$PREFIX"
UNIT_FILE="/run/systemd/system/$BACKUP_UNIT"
WORKER_UNIT_FILE="/run/systemd/system/$WORKER_UNIT"
PUBLISHER_UNIT_FILE="/run/systemd/system/$PUBLISHER_UNIT"
VERIFY_STATUS=running

for name in "$APP_CONTAINER" "$DATA_VOLUME" "$BACKUP_UNIT" "$WORKER_UNIT" "$PUBLISHER_UNIT"; do
  if docker container inspect "$name" >/dev/null 2>&1 || docker volume inspect "$name" >/dev/null 2>&1 \
    || systemctl cat "$name" >/dev/null 2>&1; then
    echo "Disposable resource name already exists: $name" >&2
    exit 2
  fi
done
[[ ! -e "$WORK_DIR" && ! -e "$UNIT_FILE" && ! -e "$WORKER_UNIT_FILE" && ! -e "$PUBLISHER_UNIT_FILE" ]] || {
  echo "Disposable test path already exists." >&2
  exit 2
}

test_cleanup() {
  local result=$?
  local resolved_work_dir
  trap - EXIT INT TERM
  systemctl stop "$WORKER_UNIT" "$PUBLISHER_UNIT" "$BACKUP_UNIT" >/dev/null 2>&1 || true
  if [[ "$VERIFY_STATUS" == passed ]]; then
    docker rm -f "$APP_CONTAINER" >/dev/null 2>&1 || true
    docker volume rm "$DATA_VOLUME" >/dev/null 2>&1 || true
    docker network rm "${PROJECT}_default" >/dev/null 2>&1 || true
    docker image rm -f "$APP_IMAGE" >/dev/null 2>&1 || true
    while IFS= read -r image; do
      [[ -n "$image" ]] && docker image rm -f "$image" >/dev/null 2>&1 || true
    done < <(docker image ls --format '{{.Repository}}:{{.Tag}}' | awk -v prefix="$APP_IMAGE:rollback-" 'index($0, prefix) == 1')
    rm -f -- "$UNIT_FILE"
    rm -f -- "$WORKER_UNIT_FILE" "$PUBLISHER_UNIT_FILE"
    systemctl daemon-reload
    resolved_work_dir="$(realpath -m -- "$WORK_DIR")"
    [[ "$resolved_work_dir" == "$WORK_DIR" && "$resolved_work_dir" == /var/tmp/blogpilot-disposable-* ]] || {
      echo "Refusing cleanup outside the uniquely named disposable test directory." >&2
      exit 1
    }
    rm -rf -- "$WORK_DIR"
    echo "Disposable deployment and rollback verification passed; test resources were removed."
  else
    echo "Disposable verification stopped. Its isolated artifacts are preserved at $WORK_DIR for diagnosis." >&2
  fi
  exit "$result"
}
trap test_cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

install -d -o "$TEST_OWNER" -g "$(id -gn "$TEST_OWNER")" -m 0755 "$WORK_DIR"
install -d -o "$TEST_OWNER" -g "$(id -gn "$TEST_OWNER")" -m 0700 "$TOOLS_DIR" "$STATE_DIR"
install -d -o 999 -g 102 -m 0700 "$BACKUP_DIR"
install -o "$TEST_OWNER" -g "$(id -gn "$TEST_OWNER")" -m 0644 \
  "$SOURCE_REPOSITORY/scripts/deploy_release.sh" "$TOOLS_DIR/deploy_release.sh"
install -o "$TEST_OWNER" -g "$(id -gn "$TEST_OWNER")" -m 0644 \
  "$SOURCE_REPOSITORY/scripts/auto_deploy_release.py" "$TOOLS_DIR/auto_deploy_release.py"
install -o "$TEST_OWNER" -g "$(id -gn "$TEST_OWNER")" -m 0644 \
  "$SOURCE_REPOSITORY/scripts/deploy_runtime_control.py" "$TOOLS_DIR/deploy_runtime_control.py"
install -o "$TEST_OWNER" -g "$(id -gn "$TEST_OWNER")" -m 0644 \
  "$SOURCE_REPOSITORY/scripts/verify_restore.py" "$TOOLS_DIR/verify_restore.py"

run_as_test_owner git clone --quiet --single-branch --branch feature/unattended-operations \
  https://github.com/bangcepslabs/BlogPilot.git "$REPOSITORY"
chmod 0755 "$REPOSITORY"
chmod -R a+rX "$REPOSITORY/scripts" "$REPOSITORY/deploy"
chmod 0644 "$REPOSITORY/docker-compose.yml"
run_as_test_owner git -C "$REPOSITORY" fetch --quiet --tags origin
run_as_test_owner git -C "$REPOSITORY" checkout --quiet --detach "$SOURCE_SHA"
run_as_test_owner git -C "$REPOSITORY" config user.name "BlogPilot disposable test"
run_as_test_owner git -C "$REPOSITORY" config user.email "blogpilot-disposable-test@localhost"

# Create local-only test release identities. They never leave this disposable clone.
run_as_test_owner python3 - "$REPOSITORY/app/version.py" <<'PY'
import re
import sys
from pathlib import Path

path = Path(sys.argv[1])
value = path.read_text(encoding="utf-8")
updated, count = re.subn(r'APP_VERSION = "0\.4\.3"', 'APP_VERSION = "0.4.4"', value, count=1)
if count != 1:
    raise SystemExit("expected the source release version to be 0.4.3")
path.write_text(updated, encoding="utf-8")
PY
run_as_test_owner git -C "$REPOSITORY" add app/version.py
run_as_test_owner git -C "$REPOSITORY" commit --quiet -m "Disposable release integration fixture v0.4.4"
run_as_test_owner git -C "$REPOSITORY" tag -a v0.4.4 -m "Disposable integration fixture only"
SUCCESS_SHA="$(run_as_test_owner git -C "$REPOSITORY" rev-parse HEAD)"

run_as_test_owner python3 - "$REPOSITORY/app/version.py" "$REPOSITORY/Dockerfile" <<'PY'
import re
import sys
from pathlib import Path

version, dockerfile = map(Path, sys.argv[1:])
text = version.read_text(encoding="utf-8")
updated, count = re.subn(r'APP_VERSION = "0\.4\.4"', 'APP_VERSION = "0.4.5"', text, count=1)
if count != 1:
    raise SystemExit("expected the disposable release version to be 0.4.4")
version.write_text(updated, encoding="utf-8")
with dockerfile.open("a", encoding="utf-8") as stream:
    stream.write("\nCOPY blogpilot-disposable-missing-file /tmp/missing\n")
PY
run_as_test_owner git -C "$REPOSITORY" add app/version.py Dockerfile
run_as_test_owner git -C "$REPOSITORY" commit --quiet -m "Disposable failed-build fixture v0.4.5"
run_as_test_owner git -C "$REPOSITORY" tag -a v0.4.5 -m "Disposable integration fixture only"
FAILED_BUILD_SHA="$(run_as_test_owner git -C "$REPOSITORY" rev-parse HEAD)"
run_as_test_owner git -C "$REPOSITORY" checkout --quiet v0.4.4
run_as_test_owner python3 - "$REPOSITORY/app/version.py" <<'PY'
import re
import sys
from pathlib import Path

path = Path(sys.argv[1])
value, count = re.subn(r'APP_VERSION = "0\.4\.4"', 'APP_VERSION = "0.4.6"', path.read_text(encoding="utf-8"), count=1)
if count != 1:
    raise SystemExit("expected the clean v0.4.4 fixture source")
path.write_text(value, encoding="utf-8")
PY
run_as_test_owner git -C "$REPOSITORY" add app/version.py
run_as_test_owner git -C "$REPOSITORY" commit --quiet -m "Disposable health failure fixture v0.4.6"
run_as_test_owner git -C "$REPOSITORY" tag -a v0.4.6 -m "Disposable integration fixture only"
HEALTH_FAILURE_SHA="$(run_as_test_owner git -C "$REPOSITORY" rev-parse HEAD)"
run_as_test_owner git -C "$REPOSITORY" checkout --quiet --detach "$SOURCE_SHA"
BASE_SHA="$(run_as_test_owner git -C "$REPOSITORY" rev-parse HEAD)"

run_as_test_owner python3 - "$REPOSITORY/.env.example" "$REPOSITORY/.env" <<'PY'
import secrets
import sys
from pathlib import Path

source, destination = map(Path, sys.argv[1:])
values = {
    "APP_ENV": "integration-test",
    "ADMIN_PASSWORD_HASH": "",
    "APP_SESSION_SECRET": secrets.token_hex(32),
    "WORKER_TOKEN": secrets.token_hex(32),
    "HOMEPILOT_STATUS_TOKEN": secrets.token_hex(32),
    "AI_PROVIDER": "disabled",
    "AI_EXTERNAL_REQUESTS_ENABLED": "false",
    "ALLOW_PAID_API": "false",
    "ALLOW_API_FALLBACK": "false",
    "ALLOW_AUTO_CREDIT_PURCHASE": "false",
    "AUTO_APPROVAL_ENABLED": "false",
    "AUTO_PUBLISH": "true",
    "IMAGE_GENERATION": "false",
}
lines = source.read_text(encoding="utf-8").splitlines()
seen = set()
for index, line in enumerate(lines):
    key = line.partition("=")[0]
    if key in values:
        lines[index] = f"{key}={values[key]}"
        seen.add(key)
if seen != set(values):
    raise SystemExit("test environment template is missing required keys")
destination.write_text("\n".join(lines) + "\n", encoding="utf-8")
destination.chmod(0o600)
PY
chown "$TEST_OWNER:$(id -gn "$TEST_OWNER")" "$REPOSITORY/.env"

HEALTH_PORT="$(python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1]); s.close()')"
APP_HEALTH_URL="http://127.0.0.1:$HEALTH_PORT/health"

cat > "$COMPOSE_FILE" <<EOF
name: $PROJECT
services:
  app:
    build:
      context: $REPOSITORY
    image: $APP_IMAGE
    container_name: $APP_CONTAINER
    restart: unless-stopped
    env_file:
      - $REPOSITORY/.env
    environment:
      APP_PORT: "8091"
      TZ: Asia/Seoul
      DATABASE_URL: sqlite:////srv/blogpilot/data/blogpilot.db
    ports:
      - "127.0.0.1:$HEALTH_PORT:8000"
    volumes:
      - data:/srv/blogpilot/data
      - $BACKUP_DIR:/backups
      - $REPOSITORY/scripts:/test-source/scripts:ro
      - $REPOSITORY/docker-compose.yml:/test-source/docker-compose.yml:ro
      - $REPOSITORY/deploy:/test-source/deploy:ro
    read_only: true
    tmpfs:
      - /tmp:size=32m,noexec,nosuid
    security_opt:
      - no-new-privileges:true
    cap_drop: [ALL]
    mem_limit: 512m
    cpus: 1.0
    pids_limit: 100
    healthcheck:
      test: ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)"]
      interval: 2s
      timeout: 3s
      retries: 15
      start_period: 10s
volumes:
  data:
    name: $DATA_VOLUME
EOF
chmod 0644 "$COMPOSE_FILE"
run_as_test_owner docker compose -f "$COMPOSE_FILE" build app
run_as_test_owner docker compose -f "$COMPOSE_FILE" up -d app

PORT_BINDING="$(docker port "$APP_CONTAINER" 8000/tcp)"
[[ "$PORT_BINDING" == "127.0.0.1:$HEALTH_PORT" ]] || {
  echo "The disposable health port changed unexpectedly." >&2
  exit 1
}
for _ in $(seq 1 60); do
  if curl --fail --silent "$APP_HEALTH_URL" >/dev/null; then break; fi
  sleep 1
done
curl --fail --silent "$APP_HEALTH_URL"
echo

docker exec -i "$APP_CONTAINER" python - <<'PY'
from app.db.session import SessionLocal
from app.models.article import Article
from app.services.scheduler import ensure_scheduler_config

with SessionLocal() as db:
    config = ensure_scheduler_config(db)
    config.collection_enabled = True
    config.collection_times = ["03:17", "18:42"]
    config.automation_paused = False
    config.automatic_publication_enabled = True
    config.publication_mode = "AUTO_PRIVATE"
    db.add(Article(title="Disposable deployment preservation fixture", body="test-only data"))
    db.commit()
PY

cat > "$BACKUP_RUNNER" <<'EOF'
#!/usr/bin/env bash
set -Eeuo pipefail
if [[ "${BLOGPILOT_TEST_BACKUP_FAIL:-false}" == "true" ]]; then
  exit 31
fi
exec /usr/bin/docker exec -i --user 999:102 \
  --env DATABASE_URL=sqlite:////srv/blogpilot/data/blogpilot.db \
  --env PYTHONPATH=/srv/blogpilot \
  --env "BLOGPILOT_GIT_COMMIT=$BLOGPILOT_GIT_COMMIT" \
  "$BLOGPILOT_APP_CONTAINER" python /test-source/scripts/backup_sqlite.py \
  --output /backups --require-mounted-at /backups
EOF
chmod 0700 "$BACKUP_RUNNER"
cat > "$BACKUP_ENV" <<EOF
BLOGPILOT_APP_CONTAINER=$APP_CONTAINER
BLOGPILOT_GIT_COMMIT=$BASE_SHA
BLOGPILOT_TEST_BACKUP_FAIL=false
EOF
chmod 0600 "$BACKUP_ENV"
cat > "$UNIT_FILE" <<EOF
[Unit]
Description=Disposable BlogPilot backup integration service

[Service]
Type=oneshot
EnvironmentFile=$BACKUP_ENV
ExecStart=/usr/bin/bash $BACKUP_RUNNER
TimeoutStartSec=10min
UMask=0077
NoNewPrivileges=true
EOF
chmod 0644 "$UNIT_FILE"
systemctl daemon-reload

for unit_file in "$WORKER_UNIT_FILE" "$PUBLISHER_UNIT_FILE"; do
  cat > "$unit_file" <<'EOF'
[Unit]
Description=Disposable BlogPilot worker integration service

[Service]
Type=simple
ExecStart=/usr/bin/sleep infinity
Restart=no
EOF
  chmod 0644 "$unit_file"
done
systemctl daemon-reload
systemctl start "$WORKER_UNIT" "$PUBLISHER_UNIT"
systemctl is-active --quiet "$WORKER_UNIT"
systemctl is-active --quiet "$PUBLISHER_UNIT"

systemctl start "$BACKUP_UNIT"
[[ "$(systemctl show "$BACKUP_UNIT" -p Result --value)" == success ]]

export BLOGPILOT_RELEASE_TAG=v0.4.4
export BLOGPILOT_RELEASE_SHA="$SUCCESS_SHA"
export BLOGPILOT_DEPLOY_MODE=scheduled-policy
export BLOGPILOT_AUTO_DEPLOY_ENABLED=true
export BLOGPILOT_AUTO_DEPLOY_VERIFIED_TAG=v0.4.4
export BLOGPILOT_AUTO_DEPLOY_VERIFIED_SHA="$SUCCESS_SHA"
export BLOGPILOT_AUTO_DEPLOY_MIN_VERSION=0.4.4
export BLOGPILOT_AUTO_DEPLOY_MAX_VERSION=0.4.99
export BLOGPILOT_AUTO_DEPLOY_PYTHON=/usr/bin/python3
export BLOGPILOT_AUTO_DEPLOY_HELPER="$TOOLS_DIR/auto_deploy_release.py"
export BLOGPILOT_REPOSITORY="$REPOSITORY"
export BLOGPILOT_DEPLOY_REPOSITORY="$REPOSITORY"
export BLOGPILOT_DEPLOY_RUNTIME_CONTROL_SCRIPT="$TOOLS_DIR/deploy_runtime_control.py"
export BLOGPILOT_VERIFY_RESTORE_SCRIPT="$TOOLS_DIR/verify_restore.py"
export BLOGPILOT_VERIFY_RESTORE_PYTHON=/usr/bin/python3
export BLOGPILOT_DEPLOY_COMPOSE_FILE="$COMPOSE_FILE"
export BLOGPILOT_APP_CONTAINER="$APP_CONTAINER"
export BLOGPILOT_APP_IMAGE_REPOSITORY="$APP_IMAGE"
export BLOGPILOT_APP_UID_GID=999:102
export BLOGPILOT_APP_HEALTH_URL="$APP_HEALTH_URL"
export BLOGPILOT_DEPLOY_STATE_DIR="$STATE_DIR"
export BLOGPILOT_BACKUP_DIRECTORY="$BACKUP_DIR"
export BLOGPILOT_BACKUP_ENV_FILE="$BACKUP_ENV"
export BLOGPILOT_BACKUP_SERVICE="$BACKUP_UNIT"
export BLOGPILOT_WORKER_SERVICE="$WORKER_UNIT"
export BLOGPILOT_PUBLISHER_SERVICE="$PUBLISHER_UNIT"
export BLOGPILOT_CODEX_UNIT_GLOB="$CODEX_UNIT_GLOB"

run_deployment() {
  local unit="$1" health_url="${2:-$BLOGPILOT_APP_HEALTH_URL}" health_attempts="${3:-60}"
  systemd-run --quiet --wait --pipe --collect --unit="$unit" \
    --setenv="BLOGPILOT_RELEASE_TAG=$BLOGPILOT_RELEASE_TAG" \
    --setenv="BLOGPILOT_RELEASE_SHA=$BLOGPILOT_RELEASE_SHA" \
    --setenv="BLOGPILOT_DEPLOY_MODE=$BLOGPILOT_DEPLOY_MODE" \
    --setenv="BLOGPILOT_AUTO_DEPLOY_ENABLED=$BLOGPILOT_AUTO_DEPLOY_ENABLED" \
    --setenv="BLOGPILOT_AUTO_DEPLOY_VERIFIED_TAG=$BLOGPILOT_AUTO_DEPLOY_VERIFIED_TAG" \
    --setenv="BLOGPILOT_AUTO_DEPLOY_VERIFIED_SHA=$BLOGPILOT_AUTO_DEPLOY_VERIFIED_SHA" \
    --setenv="BLOGPILOT_AUTO_DEPLOY_MIN_VERSION=$BLOGPILOT_AUTO_DEPLOY_MIN_VERSION" \
    --setenv="BLOGPILOT_AUTO_DEPLOY_MAX_VERSION=$BLOGPILOT_AUTO_DEPLOY_MAX_VERSION" \
    --setenv="BLOGPILOT_AUTO_DEPLOY_PYTHON=$BLOGPILOT_AUTO_DEPLOY_PYTHON" \
    --setenv="BLOGPILOT_AUTO_DEPLOY_HELPER=$BLOGPILOT_AUTO_DEPLOY_HELPER" \
    --setenv="BLOGPILOT_REPOSITORY=$BLOGPILOT_REPOSITORY" \
    --setenv="BLOGPILOT_DEPLOY_REPOSITORY=$BLOGPILOT_DEPLOY_REPOSITORY" \
    --setenv="BLOGPILOT_DEPLOY_RUNTIME_CONTROL_SCRIPT=$BLOGPILOT_DEPLOY_RUNTIME_CONTROL_SCRIPT" \
    --setenv="BLOGPILOT_VERIFY_RESTORE_SCRIPT=$BLOGPILOT_VERIFY_RESTORE_SCRIPT" \
    --setenv="BLOGPILOT_VERIFY_RESTORE_PYTHON=$BLOGPILOT_VERIFY_RESTORE_PYTHON" \
    --setenv="BLOGPILOT_DEPLOY_COMPOSE_FILE=$BLOGPILOT_DEPLOY_COMPOSE_FILE" \
    --setenv="BLOGPILOT_APP_CONTAINER=$BLOGPILOT_APP_CONTAINER" \
    --setenv="BLOGPILOT_APP_IMAGE_REPOSITORY=$BLOGPILOT_APP_IMAGE_REPOSITORY" \
    --setenv="BLOGPILOT_APP_UID_GID=$BLOGPILOT_APP_UID_GID" \
    --setenv="BLOGPILOT_APP_HEALTH_URL=$health_url" \
    --setenv="BLOGPILOT_DEPLOY_HEALTH_CHECK_ATTEMPTS=$health_attempts" \
    --setenv="BLOGPILOT_DEPLOY_STATE_DIR=$BLOGPILOT_DEPLOY_STATE_DIR" \
    --setenv="BLOGPILOT_BACKUP_DIRECTORY=$BLOGPILOT_BACKUP_DIRECTORY" \
    --setenv="BLOGPILOT_BACKUP_ENV_FILE=$BLOGPILOT_BACKUP_ENV_FILE" \
    --setenv="BLOGPILOT_BACKUP_SERVICE=$BLOGPILOT_BACKUP_SERVICE" \
    --setenv="BLOGPILOT_WORKER_SERVICE=$BLOGPILOT_WORKER_SERVICE" \
    --setenv="BLOGPILOT_PUBLISHER_SERVICE=$BLOGPILOT_PUBLISHER_SERVICE" \
    --setenv="BLOGPILOT_CODEX_UNIT_GLOB=$BLOGPILOT_CODEX_UNIT_GLOB" \
    /usr/bin/bash "$TOOLS_DIR/deploy_release.sh"
}

run_deployment "$PREFIX-deploy-success.service"
[[ "$(docker exec "$APP_CONTAINER" python -c 'from app.version import APP_VERSION; print(APP_VERSION)')" == 0.4.4 ]]
[[ "$(docker exec "$APP_CONTAINER" python -c 'import sqlite3; c=sqlite3.connect("/srv/blogpilot/data/blogpilot.db"); print(c.execute("select version_num from alembic_version").fetchone()[0])')" == "auto_publish_ui_20261230" ]]
[[ "$(docker exec "$APP_CONTAINER" python -c 'from app.db.session import SessionLocal; from app.models.records import SchedulerConfig; d=SessionLocal(); c=d.get(SchedulerConfig,1); print(",".join(c.collection_times), c.automation_paused); d.close()')" == "03:17,18:42 False" ]]
[[ "$(docker exec "$APP_CONTAINER" python -c 'from app.db.session import SessionLocal; from app.models.records import SchedulerConfig; d=SessionLocal(); c=d.get(SchedulerConfig,1); print(c.automatic_publication_enabled, c.publication_mode); d.close()')" == "True AUTO_PRIVATE" ]]
[[ "$(docker exec "$APP_CONTAINER" python -c 'from app.db.session import SessionLocal; from app.models.article import Article; d=SessionLocal(); print(d.query(Article).filter_by(title="Disposable deployment preservation fixture").count()); d.close()')" == 1 ]]
systemctl is-active --quiet "$WORKER_UNIT"
systemctl is-active --quiet "$PUBLISHER_UNIT"
[[ "$(grep '^BLOGPILOT_GIT_COMMIT=' "$BACKUP_ENV" | cut -d= -f2)" == "$SUCCESS_SHA" ]]
[[ "$(docker exec "$APP_CONTAINER" python -c 'from app.core.config import get_settings; print(get_settings().auto_publish)')" == True ]]
echo "SUCCESS_DEPLOYMENT=verified app=0.4.4 preserved_article=1 scheduling_settings=preserved auto_publish=true mode=AUTO_PRIVATE workers=active publisher=active"

# Failure before image replacement: the old image, DB, pause state and workers must return.
export BLOGPILOT_RELEASE_TAG=v0.4.5
export BLOGPILOT_RELEASE_SHA="$FAILED_BUILD_SHA"
export BLOGPILOT_AUTO_DEPLOY_VERIFIED_TAG=v0.4.5
export BLOGPILOT_AUTO_DEPLOY_VERIFIED_SHA="$FAILED_BUILD_SHA"
printf 'BLOGPILOT_APP_CONTAINER=%s\nBLOGPILOT_GIT_COMMIT=%s\nBLOGPILOT_TEST_BACKUP_FAIL=true\n' \
  "$APP_CONTAINER" "$SUCCESS_SHA" > "$BACKUP_ENV"
chmod 0600 "$BACKUP_ENV"
systemctl reset-failed "$BACKUP_UNIT" >/dev/null 2>&1 || true
if run_deployment "$PREFIX-deploy-backup-failure.service"; then
  echo "Expected backup failure was accepted." >&2
  exit 1
fi
[[ "$(docker exec "$APP_CONTAINER" python -c 'from app.version import APP_VERSION; print(APP_VERSION)')" == 0.4.4 ]]
[[ "$(systemctl show "$BACKUP_UNIT" -p Result --value)" == exit-code ]]
[[ "$(docker exec "$APP_CONTAINER" python -c 'from app.db.session import SessionLocal; from app.models.records import SchedulerConfig; d=SessionLocal(); c=d.get(SchedulerConfig,1); print(c.automation_paused); d.close()')" == False ]]
[[ "$(docker exec "$APP_CONTAINER" python -c 'from app.db.session import SessionLocal; from app.models.records import SchedulerConfig; d=SessionLocal(); c=d.get(SchedulerConfig,1); print(c.automatic_publication_enabled, c.publication_mode); d.close()')" == "True AUTO_PRIVATE" ]]
systemctl is-active --quiet "$WORKER_UNIT"
systemctl is-active --quiet "$PUBLISHER_UNIT"
echo "BACKUP_FAILURE=blocked_before_deploy automation_restored=true worker_restored=true publisher_restored=true"

# Real BuildKit COPY failure after checkout, before schema change: restore the old image and checkout.
printf 'BLOGPILOT_APP_CONTAINER=%s\nBLOGPILOT_GIT_COMMIT=%s\nBLOGPILOT_TEST_BACKUP_FAIL=false\n' \
  "$APP_CONTAINER" "$SUCCESS_SHA" > "$BACKUP_ENV"
chmod 0600 "$BACKUP_ENV"
systemctl reset-failed "$BACKUP_UNIT" >/dev/null 2>&1 || true
if run_deployment "$PREFIX-deploy-build-failure.service"; then
  echo "Expected Docker build failure was accepted." >&2
  exit 1
fi
[[ "$(docker exec "$APP_CONTAINER" python -c 'from app.version import APP_VERSION; print(APP_VERSION)')" == 0.4.4 ]]
[[ "$(run_as_test_owner git -C "$REPOSITORY" rev-parse HEAD)" == "$SUCCESS_SHA" ]]
[[ "$(docker exec "$APP_CONTAINER" python -c 'from app.db.session import SessionLocal; from app.models.records import SchedulerConfig; d=SessionLocal(); c=d.get(SchedulerConfig,1); print(c.automation_paused); d.close()')" == False ]]
[[ "$(docker exec "$APP_CONTAINER" python -c 'from app.db.session import SessionLocal; from app.models.records import SchedulerConfig; d=SessionLocal(); c=d.get(SchedulerConfig,1); print(c.automatic_publication_enabled, c.publication_mode); d.close()')" == "True AUTO_PRIVATE" ]]
systemctl is-active --quiet "$WORKER_UNIT"
systemctl is-active --quiet "$PUBLISHER_UNIT"
curl --fail --silent "$APP_HEALTH_URL" >/dev/null
echo "BUILD_FAILURE=rolled_back_to_previous_image_and_sha database_preserved=true automation_restored=true workers_restored=true publisher_restored=true"

# A reachable test app with an intentionally invalid probe URL must fail closed and roll back.
export BLOGPILOT_RELEASE_TAG=v0.4.6
export BLOGPILOT_RELEASE_SHA="$HEALTH_FAILURE_SHA"
export BLOGPILOT_AUTO_DEPLOY_VERIFIED_TAG=v0.4.6
export BLOGPILOT_AUTO_DEPLOY_VERIFIED_SHA="$HEALTH_FAILURE_SHA"
printf 'BLOGPILOT_APP_CONTAINER=%s\nBLOGPILOT_GIT_COMMIT=%s\nBLOGPILOT_TEST_BACKUP_FAIL=false\n' \
  "$APP_CONTAINER" "$SUCCESS_SHA" > "$BACKUP_ENV"
chmod 0600 "$BACKUP_ENV"
systemctl reset-failed "$BACKUP_UNIT" >/dev/null 2>&1 || true
if run_deployment "$PREFIX-deploy-health-failure.service" "http://127.0.0.1:1/health" 2; then
  echo "An unreachable health endpoint was accepted." >&2
  exit 1
fi
[[ "$(docker exec "$APP_CONTAINER" python -c 'from app.version import APP_VERSION; print(APP_VERSION)')" == 0.4.4 ]]
[[ "$(run_as_test_owner git -C "$REPOSITORY" rev-parse HEAD)" == "$SUCCESS_SHA" ]]
[[ "$(docker exec "$APP_CONTAINER" python -c 'from app.db.session import SessionLocal; from app.models.records import SchedulerConfig; d=SessionLocal(); c=d.get(SchedulerConfig,1); print(c.automation_paused); d.close()')" == False ]]
[[ "$(docker exec "$APP_CONTAINER" python -c 'from app.db.session import SessionLocal; from app.models.records import SchedulerConfig; d=SessionLocal(); c=d.get(SchedulerConfig,1); print(c.automatic_publication_enabled, c.publication_mode); d.close()')" == "True AUTO_PRIVATE" ]]
systemctl is-active --quiet "$WORKER_UNIT"
systemctl is-active --quiet "$PUBLISHER_UNIT"
curl --fail --silent "$BLOGPILOT_APP_HEALTH_URL" >/dev/null
echo "HEALTH_FAILURE=rolled_back_to_previous_image_and_sha database_preserved=true automation_restored=true workers_restored=true publisher_restored=true"

VERIFY_STATUS=passed
