#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

# Manual deployments run as the checkout owner. Scheduled deployments may only
# enter through the separately installed root-owned policy watcher and helper.
ROOT="${BLOGPILOT_DEPLOY_REPOSITORY:-$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)}"
cd "$ROOT"
TAG="${BLOGPILOT_RELEASE_TAG:-}"
EXPECTED_SHA="${BLOGPILOT_RELEASE_SHA:-}"
REPO="bangcepslabs/BlogPilot"
APP_CONTAINER="${BLOGPILOT_APP_CONTAINER:-blogpilot_app}"
APP_IMAGE_REPOSITORY="${BLOGPILOT_APP_IMAGE_REPOSITORY:-blogpilot-app}"
APP_UID_GID="${BLOGPILOT_APP_UID_GID:-999:102}"
APP_HEALTH_URL="${BLOGPILOT_APP_HEALTH_URL:-http://127.0.0.1:8091/health}"
HEALTH_CHECK_ATTEMPTS="${BLOGPILOT_DEPLOY_HEALTH_CHECK_ATTEMPTS:-60}"
STATE_DIR="${BLOGPILOT_DEPLOY_STATE_DIR:-/var/lib/blogpilot-deploy}"
LOG_DIR="$STATE_DIR/logs"
LOCK_FILE="$STATE_DIR/deploy.lock"
BACKUP_DIRECTORY="${BLOGPILOT_BACKUP_DIRECTORY:-/mnt/backup/blogpilot/automated}"
BACKUP_ENV_FILE="${BLOGPILOT_BACKUP_ENV_FILE:-/etc/blogpilot/backup.env}"
BACKUP_SERVICE="${BLOGPILOT_BACKUP_SERVICE:-blogpilot-backup.service}"
WORKER_SERVICE="${BLOGPILOT_WORKER_SERVICE:-blogpilot-worker.service}"
PUBLISHER_SERVICE="${BLOGPILOT_PUBLISHER_SERVICE:-blogpilot-tistory-publisher.service}"
CODEX_UNIT_GLOB="${BLOGPILOT_CODEX_UNIT_GLOB:-blogpilot-codex@*.service}"
RUNTIME_CONTROL_SCRIPT="${BLOGPILOT_DEPLOY_RUNTIME_CONTROL_SCRIPT:-$ROOT/scripts/deploy_runtime_control.py}"
COMPOSE_ARGS=()
if [[ -n "${BLOGPILOT_DEPLOY_COMPOSE_FILE:-}" ]]; then
  COMPOSE_ARGS=(-f "$BLOGPILOT_DEPLOY_COMPOSE_FILE")
fi
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
LOG_FILE="$LOG_DIR/deploy-$STAMP.log"
PREVIOUS_PAUSED=""
PREVIOUS_MIGRATION=""
PREVIOUS_BACKUP_SHA=""
OLD_IMAGE=""
WORKERS_STOPPED=0
DEPLOYMENT_STARTED=0
WORKER_WAS_ACTIVE=0
PUBLISHER_WAS_ACTIVE=0

fail() { echo "ERROR: $*" >&2; exit 1; }
host_run() {
  if [[ "$(id -u)" -eq 0 ]]; then "$@"; else sudo "$@"; fi
}
docker_run() { host_run docker "$@"; }
systemctl_run() { host_run systemctl "$@"; }
compose_run() { docker_run compose "${COMPOSE_ARGS[@]}" "$@"; }
[[ -n "$TAG" && -n "$EXPECTED_SHA" ]] || fail "Set BLOGPILOT_RELEASE_TAG and BLOGPILOT_RELEASE_SHA."
[[ "$EXPECTED_SHA" =~ ^[0-9a-f]{40}$ ]] || fail "Release SHA must be a full lowercase Git SHA."
[[ "$HEALTH_CHECK_ATTEMPTS" =~ ^[1-9][0-9]*$ && "$HEALTH_CHECK_ATTEMPTS" -le 60 ]] \
  || fail "Health-check attempts must be an integer from 1 to 60."
command -v git >/dev/null || fail "git is required."
if [[ "$(id -u)" -eq 0 ]]; then
  command -v runuser >/dev/null && command -v stat >/dev/null && command -v sudo >/dev/null \
    && command -v jq >/dev/null && command -v docker >/dev/null && command -v systemctl >/dev/null \
    || fail "The required host deployment commands are unavailable."
  [[ "${BLOGPILOT_DEPLOY_MODE:-}" == "scheduled-policy" ]] || fail "Root execution is reserved for the root-managed scheduled deployment service."
  [[ "${BLOGPILOT_AUTO_DEPLOY_ENABLED:-false}" == "true" ]] || fail "Automatic deployment policy is disabled."
  [[ "${BLOGPILOT_RELEASE_TAG:-}" == "${BLOGPILOT_AUTO_DEPLOY_VERIFIED_TAG:-}" ]] || fail "The release tag was not verified by the policy watcher."
  [[ "${BLOGPILOT_RELEASE_SHA:-}" == "${BLOGPILOT_AUTO_DEPLOY_VERIFIED_SHA:-}" ]] || fail "The release SHA was not verified by the policy watcher."
  REPOSITORY_OWNER="$(stat -c '%U' "$ROOT/.git")"
  [[ -n "$REPOSITORY_OWNER" && "$REPOSITORY_OWNER" != root ]] || fail "The working tree must stay owned by its dedicated non-root service account."
  git_cmd() { runuser -u "$REPOSITORY_OWNER" -- git -C "$ROOT" "$@"; }
else
  [[ "${BLOGPILOT_DEPLOY_MODE:-manual}" == "manual" ]] || fail "Scheduled-policy mode must run under the root-managed deployment service."
  command -v gh >/dev/null && command -v jq >/dev/null || fail "gh and jq are required for attended deployment."
  git_cmd() { git -C "$ROOT" "$@"; }
fi

host_run install -d -m 0700 -o "$(id -un)" -g "$(id -gn)" "$LOG_DIR"
exec 9>"$LOCK_FILE"
flock -n 9 || fail "Another BlogPilot deployment is running."
exec > >(tee -a "$LOG_FILE") 2>&1

runtime_control() {
  local action="$1" previous="${2:-}" event_kind="${3:-}" event_severity="${4:-}" event_details="${5:-}"
  docker_run exec -i --user "$APP_UID_GID" \
    -e "BLOGPILOT_DEPLOY_ACTION=$action" \
    -e "BLOGPILOT_DEPLOY_PREVIOUS_PAUSED=$previous" \
    -e "BLOGPILOT_DEPLOY_EVENT_KIND=$event_kind" \
    -e "BLOGPILOT_DEPLOY_EVENT_SEVERITY=$event_severity" \
    -e "BLOGPILOT_DEPLOY_EVENT_DETAILS=$event_details" \
    -e "BLOGPILOT_RELEASE_TAG=$TAG" \
    -e "BLOGPILOT_RELEASE_SHA=$EXPECTED_SHA" \
    "$APP_CONTAINER" python - < "$RUNTIME_CONTROL_SCRIPT"
}

record_deploy_event() {
  runtime_control event "" "$1" "$2" "tag=$TAG sha=$EXPECTED_SHA" >/dev/null 2>&1 || true
}

service_restore_prior_state() {
  if (( WORKER_WAS_ACTIVE )); then systemctl_run start "$WORKER_SERVICE"; fi
  if (( PUBLISHER_WAS_ACTIVE )); then systemctl_run start "$PUBLISHER_SERVICE"; fi
}

set_backup_sha() {
  local value="$1"
  if [[ -f "$BACKUP_ENV_FILE" ]] && host_run grep -q '^BLOGPILOT_GIT_COMMIT=' "$BACKUP_ENV_FILE"; then
    if [[ -n "$value" ]]; then
      host_run sed -i "s/^BLOGPILOT_GIT_COMMIT=.*/BLOGPILOT_GIT_COMMIT=$value/" "$BACKUP_ENV_FILE"
    else
      host_run sed -i '/^BLOGPILOT_GIT_COMMIT=/d' "$BACKUP_ENV_FILE"
    fi
  elif [[ -n "$value" ]]; then
    printf 'BLOGPILOT_GIT_COMMIT=%s\n' "$value" | host_run tee -a "$BACKUP_ENV_FILE" >/dev/null
  fi
}

on_exit() {
  local code=$?
  trap - EXIT ERR INT TERM
  (( code == 0 )) && return 0
  record_deploy_event DEPLOY_FAILED ERROR
  if (( DEPLOYMENT_STARTED )); then
    echo "Deployment failed. Database is preserved; no database restore is attempted."
    local current_migration=""
    current_migration="$(runtime_control state 2>/dev/null | jq -r .migration || true)"
    if [[ -n "$OLD_IMAGE" && "$current_migration" == "$PREVIOUS_MIGRATION" ]]; then
      echo "Schema revision is unchanged; restoring the previous app image."
      docker_run tag "$OLD_IMAGE" "$APP_IMAGE_REPOSITORY"
      compose_run up -d --no-deps --no-build app || true
      if [[ -n "$PREVIOUS_PAUSED" ]]; then
        runtime_control restore "$PREVIOUS_PAUSED" || true
      fi
      set_backup_sha "$PREVIOUS_BACKUP_SHA" || true
      git_cmd checkout --detach "$PRIOR_SHA" || true
      service_restore_prior_state || true
    else
      echo "Schema revision changed or could not be read; leaving automation paused and workers stopped for attended recovery."
    fi
  elif [[ -n "$PREVIOUS_PAUSED" ]]; then
    # Failure before the app image was replaced: undo only the temporary pause.
    runtime_control restore "$PREVIOUS_PAUSED" || true
    if (( WORKERS_STOPPED )); then service_restore_prior_state || true; fi
  fi
  echo "Deployment failed with exit $code; log: $LOG_FILE"
  exit "$code"
}
trap on_exit EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

[[ -z "$(git_cmd status --porcelain)" ]] || fail "Git working tree is not clean."
git_cmd fetch --tags origin
git_cmd cat-file -e "$TAG^{commit}" 2>/dev/null || fail "Requested release tag is not present locally after fetch."
TAG_SHA="$(git_cmd rev-parse "$TAG^{commit}")"
[[ "$TAG_SHA" == "$EXPECTED_SHA" ]] || fail "Tag target does not match BLOGPILOT_RELEASE_SHA."
if [[ "${BLOGPILOT_DEPLOY_MODE:-manual}" == "scheduled-policy" ]]; then
  [[ "$TAG" == "$BLOGPILOT_AUTO_DEPLOY_VERIFIED_TAG" && "$EXPECTED_SHA" == "$BLOGPILOT_AUTO_DEPLOY_VERIFIED_SHA" ]] || fail "Verified release identity changed."
  "${BLOGPILOT_AUTO_DEPLOY_PYTHON:-/opt/blogpilot-runtime/venv/bin/python}" \
    "${BLOGPILOT_AUTO_DEPLOY_HELPER:-/usr/local/libexec/blogpilot-auto-deploy}" \
    --verify-policy "$TAG" "$EXPECTED_SHA" || fail "Release is outside the enabled automatic deployment policy."
else
  gh release view "$TAG" --repo "$REPO" >/dev/null || fail "GitHub Release is missing."
  CHECKS_JSON="$(gh api "repos/$REPO/commits/$EXPECTED_SHA/check-runs?per_page=100")"
  [[ "$(jq -r '.total_count == (.check_runs | length)' <<<"$CHECKS_JSON")" == "true" ]] || fail "GitHub returned only part of the release check-runs."
  CHECKS="$(jq '[.check_runs[] | {name, status, conclusion}]' <<<"$CHECKS_JSON")"
  [[ "$(jq 'length' <<<"$CHECKS")" -gt 0 ]] || fail "No GitHub check runs were found for the release SHA."
  jq -e 'all(.[]; .status == "completed" and .conclusion == "success")' <<<"$CHECKS" >/dev/null || fail "GitHub checks are incomplete or failed."
  APPROVAL="$(runtime_control release-approval)"
  jq -e '.approved == true' <<<"$APPROVAL" >/dev/null || fail "An administrator has not approved this exact release tag and SHA in BlogPilot."
fi

PRIOR_SHA="$(git_cmd rev-parse HEAD)"
echo "Release $TAG ($EXPECTED_SHA), previous checkout $PRIOR_SHA"
OLD_IMAGE="$(docker_run inspect "$APP_CONTAINER" --format '{{.Image}}')"
ROLLBACK_TAG="${APP_IMAGE_REPOSITORY}:rollback-$STAMP"
docker_run tag "$OLD_IMAGE" "$ROLLBACK_TAG"
systemctl_run is-active --quiet "$WORKER_SERVICE" && WORKER_WAS_ACTIVE=1 || true
systemctl_run is-active --quiet "$PUBLISHER_SERVICE" && PUBLISHER_WAS_ACTIVE=1 || true

PRE_STATE="$(runtime_control state)"
PREVIOUS_PAUSED="$(jq -r '.automation_paused | if . then "1" else "0" end' <<<"$PRE_STATE")"
PREVIOUS_MIGRATION="$(jq -r '.migration' <<<"$PRE_STATE")"
PREVIOUS_AUTO_PUBLISH="$(jq -r '.host_auto_publish | if . then "True" else "False" end' <<<"$PRE_STATE")"
PREVIOUS_AUTO_PUBLICATION_CONFIGURED="$(jq -r '.automatic_publication_enabled | if . then "true" else "false" end' <<<"$PRE_STATE")"
PREVIOUS_PUBLICATION_MODE="$(jq -r '.publication_mode' <<<"$PRE_STATE")"
PREVIOUS_BACKUP_SHA="$(host_run awk -F= '$1 == "BLOGPILOT_GIT_COMMIT" {print $2; exit}' "$BACKUP_ENV_FILE" 2>/dev/null || true)"
[[ "$PREVIOUS_MIGRATION" != "null" && -n "$PREVIOUS_MIGRATION" ]] || fail "Current Alembic revision is unavailable."
[[ "$PREVIOUS_AUTO_PUBLISH" != "null" && "$PREVIOUS_PUBLICATION_MODE" != "null" ]] || fail "Current publication safety settings are unavailable."
PAUSE_RESULT="$(runtime_control pause)"
[[ "$(jq -r '.automation_paused' <<<"$PAUSE_RESULT")" == "true" ]] || fail "Could not pause automation."

echo "Waiting for active AI and Publisher work to drain (maximum 30 minutes)."
deadline=$((SECONDS + 1800))
while :; do
  STATE="$(runtime_control state)"
  if [[ "$(jq -r '.active_ai or .active_publisher' <<<"$STATE")" == "false" ]]; then break; fi
  (( SECONDS < deadline )) || fail "Active work did not drain; refusing to stop workers."
  sleep 5
done

systemctl_run stop "$WORKER_SERVICE" "$PUBLISHER_SERVICE"
WORKERS_STOPPED=1
ACTIVE="$(systemctl_run list-units "$CODEX_UNIT_GLOB" --state=active,activating,deactivating --no-legend --plain)"
[[ -z "$ACTIVE" ]] || fail "A one-shot Codex service is still active."

BACKUP_STARTED="$(date +%s)"
systemctl_run start "$BACKUP_SERVICE"
[[ "$(systemctl_run show "$BACKUP_SERVICE" -p Result --value)" == "success" ]] || fail "Verified backup service failed."
MARKER="$(find "$BACKUP_DIRECTORY" -maxdepth 1 -type f -name 'blogpilot-*.complete.json' -printf '%T@ %p\n' | sort -nr | head -1 | cut -d' ' -f2-)"
[[ -n "$MARKER" && -f "$MARKER" ]] || fail "A completed backup marker was not found."
[[ "$(stat -c %Y "$MARKER")" -ge "$BACKUP_STARTED" ]] || fail "Backup service did not create a fresh completion marker."
BACKUP="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1], encoding="utf-8"))["backup_file"])' "$MARKER")"
RESTORE_DIR="$STATE_DIR/verify-$STAMP"
sudo install -d -m 0700 -o "$(id -un)" -g "$(id -gn)" "$RESTORE_DIR"
if [[ -n "${BLOGPILOT_VERIFY_RESTORE_SCRIPT:-}" ]]; then
  "${BLOGPILOT_VERIFY_RESTORE_PYTHON:-/opt/blogpilot-runtime/venv/bin/python}" \
    "$BLOGPILOT_VERIFY_RESTORE_SCRIPT" "$(dirname "$MARKER")/$BACKUP" "$MARKER" \
    --restore-dir "$RESTORE_DIR"
else
  "${BLOGPILOT_VERIFY_RESTORE_PYTHON:-/opt/blogpilot-runtime/venv/bin/python}" scripts/verify_restore.py \
    "$(dirname "$MARKER")/$BACKUP" "$MARKER" --restore-dir "$RESTORE_DIR"
fi

DEPLOYMENT_STARTED=1
git_cmd checkout --detach "$EXPECTED_SHA"
compose_run build app
compose_run up -d --no-deps app

for _ in $(seq 1 "$HEALTH_CHECK_ATTEMPTS"); do
  if curl --fail --silent "$APP_HEALTH_URL" >/dev/null; then break; fi
  sleep 5
done
curl --fail --silent "$APP_HEALTH_URL"
echo
NEW_STATE="$(runtime_control state)"
NEW_MIGRATION="$(jq -r '.migration' <<<"$NEW_STATE")"
[[ -n "$NEW_MIGRATION" && "$NEW_MIGRATION" != "null" ]] || fail "The app did not report an Alembic revision."
[[ "$(jq -r '.host_auto_publish | if . then "True" else "False" end' <<<"$NEW_STATE")" == "$PREVIOUS_AUTO_PUBLISH" ]] || fail "Host AUTO_PUBLISH changed during deployment."
[[ "$(jq -r '.automatic_publication_enabled | if . then "true" else "false" end' <<<"$NEW_STATE")" == "$PREVIOUS_AUTO_PUBLICATION_CONFIGURED" ]] || fail "The administrator's automatic-publication setting changed during deployment."
[[ "$(jq -r '.publication_mode' <<<"$NEW_STATE")" == "$PREVIOUS_PUBLICATION_MODE" ]] || fail "The configured publication mode changed during deployment."

SAFETY="$(docker_run exec "$APP_CONTAINER" python -c 'from app.core.config import get_settings; s=get_settings(); print("%s %s %s %s" % (s.allow_api_fallback, s.allow_auto_credit_purchase, s.auto_publish, s.image_generation))')"
read -r API_FALLBACK AUTO_CREDIT AUTO_PUBLISH IMAGE_GENERATION <<<"$SAFETY"
[[ "$API_FALLBACK" == "False" && "$AUTO_CREDIT" == "False" && "$IMAGE_GENERATION" == "False" ]] || fail "Paid fallback, auto-credit, or image generation is enabled: $SAFETY"
[[ "$AUTO_PUBLISH" == "$PREVIOUS_AUTO_PUBLISH" ]] || fail "Host AUTO_PUBLISH changed inside the replacement app: $SAFETY"
grep -q 'chromium_sandbox=True' scripts/run_tistory_publisher.py || fail "Publisher Chromium sandbox is not explicitly enabled."

set_backup_sha "$EXPECTED_SHA"
FINAL_BACKUP_STARTED="$(date +%s)"
systemctl_run start "$BACKUP_SERVICE"
[[ "$(systemctl_run show "$BACKUP_SERVICE" -p Result --value)" == "success" ]] || fail "Post-deployment metadata backup failed."
FINAL_MARKER="$(find "$BACKUP_DIRECTORY" -maxdepth 1 -type f -name 'blogpilot-*.complete.json' -printf '%T@ %p\n' | sort -nr | head -1 | cut -d' ' -f2-)"
[[ -n "$FINAL_MARKER" ]] || fail "Post-deployment backup marker is missing."
[[ "$(stat -c %Y "$FINAL_MARKER")" -ge "$FINAL_BACKUP_STARTED" ]] || fail "Post-deployment backup marker is not fresh."
[[ "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1], encoding="utf-8")).get("git_commit", ""))' "$FINAL_MARKER")" == "$EXPECTED_SHA" ]] || fail "Post-deployment backup metadata SHA does not match the deployed release."
runtime_control restore "$PREVIOUS_PAUSED"
service_restore_prior_state
WORKERS_STOPPED=0
DEPLOYMENT_STARTED=0
record_deploy_event DEPLOY_SUCCEEDED INFO
echo "Deployment completed. Tag=$TAG SHA=$EXPECTED_SHA rollback_image=$ROLLBACK_TAG backup=$BACKUP"
echo "Database was not restored or overwritten. Keep the verified backup and rollback image until manual post-deployment validation."
