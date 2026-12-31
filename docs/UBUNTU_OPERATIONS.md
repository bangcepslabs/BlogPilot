# Ubuntu operations guide

## 2026-12-30 unreleased audit-fix branch note

`feature/unattended-operations` is not yet a release. It adds `publisher_draft_identity_20261230` after `auto_publish_ui_20261230`; review and upgrade a backup copy before applying it to any host. The updated release script snapshots both the host `AUTO_PUBLISH` gate and persisted admin publication mode, pauses scheduling, waits for active work, and restores the prior automation state only after health and safety checks. Isolation verification on Ubuntu WSL2 exercised a successful deployment with `AUTO_PUBLISH=true` and `AUTO_PRIVATE`, plus backup, image-build, and health-check failure rollback. No NAS was accessed. Do not treat this exercise as live Tistory UI validation or production deployment approval. Details: [INDEPENDENT_AUDIT_FIXES.md](INDEPENDENT_AUDIT_FIXES.md).

## Phase 8-3 Publisher service hardening

The Publisher uses its own `blogpilot-publisher` account, `/opt/blogpilot-publisher/venv`, and `/var/lib/blogpilot-publisher` profile/state directory. It does not receive access to the Codex worker's authentication directory or the app's SQLite volume. Install both `/opt/blogpilot/requirements.lock` and `/opt/blogpilot/requirements-publisher.lock` into that separate venv because the host process imports the shared publication-mode and URL-verification modules before claiming work. Grant ACL read/execute only on `/opt/blogpilot/app` and `/opt/blogpilot/scripts`, plus read access to both lockfiles; never grant access to `/opt/blogpilot/.env` or `/srv/blogpilot/data`. The systemd unit sets `PYTHONPATH=/opt/blogpilot` explicitly.

The Xvfb wrapper creates a mode `0600` Xauthority cookie in the private state directory, disables TCP listening, verifies readiness with `xdpyinfo`, and removes the cookie on shutdown. Install `xvfb`, `xauth`, `x11-utils`, `x11vnc`, and Playwright's documented browser libraries. The Publisher service restarts only after a non-zero exit, waits 10 seconds, and is limited to three starts in five minutes. A normal stop is not restarted; a claimed uncertain entry is never replayed.

For an attended login, run VNC as the dedicated account with `DISPLAY=:99`, the unit's Xauthority file, and `-localhost`; connect only through an SSH local forward such as `ssh -N -L 5900:127.0.0.1:5900 operator@server`. Do not open an inbound VNC port. Verify `systemd-analyze verify` and `systemctl show` before separately approved deployment. The repository's unit is a source example and has not been installed on the Ubuntu NAS during Phase 8-3.

The test suite now exercises `VACUUM INTO`, SQLite integrity checks, file restoration, and article-row recovery against an isolated database. This is a code-level recovery check, not a restore drill against the NAS backup or production volume. The NAS reboot and its service recovery remain unverified in this checkout.

The operator reported a working host with Ubuntu 26.04.1 LTS, Intel i7-8700 and about 16 GB RAM. BlogPilot is installed at `/opt/blogpilot`; the app container is `blogpilot_app` on `blogpilot_net`, its SQLite volume is `blogpilot_data`, and its admin port is `127.0.0.1:8091`. The deployed schema is reported at `0005_scheduled_operations`; the worker account is `blogpilot`, Codex CLI 0.178.0 is at `/usr/local/bin/codex`, and its persistent home is `/var/lib/blogpilot-worker/codex`. The worker environment file is `/etc/blogpilot/worker.env`. These host details and the Phase 6 operational results were supplied by the operator and were not independently checked during Phase 7-1. This repository contains an additional migration for the approved queue; it has not been applied to that host. Keep the service loopback-only and preserve the existing `blogpilot_data` volume.

Compose binds to `127.0.0.1:8091`, runs the app as non-root with a read-only root filesystem and bounded CPU, memory, PID, and log use. It uses `/tmp` as a small tmpfs; do not use that path as the staging location for backups that must survive container operations.

## Collection scheduler

The scheduler configuration is stored in SQLite and survives app restarts. It starts disabled, uses `Asia/Seoul`, and defaults to 06:00 and 18:00. Sign in to the local admin UI and open `/operations` to edit times and enable or disable feed collection. Collection and recommendation scoring are one schedule. Scheduled runs store their start/end time, result counts, and a short failure category. Duplicate slot keys are ignored. A process restart marks an unfinished collection as failed; a later scheduled slot can still run.

The schedule only collects configured official feeds and computes scores for new sources. It does not create `GenerationJob` records, invoke Codex, publish articles, or create images. AI scheduling is deliberately locked off. OpenAI documents a non-interactive Codex CLI mode for scripts and CI, but those documents do not confirm that unattended scheduled blog-content generation is covered for this account or plan. Codex usage is plan-limited and varies by plan. Keep AI scheduling off unless the account owner separately verifies the applicable terms, plan, and usage allowance.

## Dedicated worker account

Install the repository under `/opt/blogpilot` and use the reported Python 3.12 virtual environment at `/opt/blogpilot-runtime/venv`. A setup example is:

```sh
sudo install -d -o blogpilot -g blogpilot /opt/blogpilot-runtime
sudo -u blogpilot python3.12 -m venv /opt/blogpilot-runtime/venv
sudo -u blogpilot /opt/blogpilot-runtime/venv/bin/python -m pip install \
  -r /opt/blogpilot/requirements.lock
```

Create a dedicated `blogpilot` service account with no interactive login; do not add it to the Docker group. Run the host CLI worker only as this account. Restrict the worker environment file to `root:blogpilot` with mode `0640`; it contains `BLOGPILOT_WORKER_TOKEN` and must stay outside Git. Do not pass API keys or Codex credentials into the container.

The worker uses the official Codex CLI, `shell=False`, the read-only sandbox, and a 180-second timeout. It resolves `codex` through `PATH`, or uses the absolute path in `BLOGPILOT_CODEX_CLI`. Set `CODEX_HOME` to the persistent systemd state directory so the service account's official ChatGPT CLI login survives restarts. Complete the interactive Codex login as that same service account before enabling any manual job. Run the check mode to report CLI/authentication availability; check mode sends no generation request:

```sh
sudo -u blogpilot env \
  CODEX_HOME=/var/lib/blogpilot-worker/codex \
  BLOGPILOT_WORKER_TOKEN='(read from the protected local environment file)' \
  BLOGPILOT_CODEX_CLI=/usr/local/bin/codex \
  bash /opt/blogpilot/scripts/run_codex_job_linux.sh --check
```

The token placeholder above is explanatory, not a value to copy. Prefer loading it from the protected environment file instead of putting it in shell history. The wrapper accepts `--check` or one explicit numeric job ID; it does not poll the queue. It rejects non-loopback app URLs.

## systemd one-shot worker

`deploy/systemd/blogpilot-codex@.service` is the manual one-shot example. It requires an explicit numeric instance ID, is not enabled at boot, uses `/opt/blogpilot-runtime/venv/bin/python`, and sets `Restart=no`. A durable request reservation is committed before Codex starts. An interrupted/ambiguous request must not be automatically claimed again. If the app still shows a running request after a worker stopped, inspect `/operations` and mark it uncertain only after confirming the old process has stopped.

`deploy/systemd/blogpilot-worker.service` is the long-running queue watcher. It also uses the dedicated Python 3.12 venv, polls only localhost, and has `Restart=no`; a process failure stays stopped until an operator inspects it and runs `systemctl start blogpilot-worker`. Admin pause/resume controls only whether the worker may claim the next item. An in-flight Codex call is not safely cancellable by that toggle and can finish or become an uncertain request. The service processes only individually approved requests, at most one at a time. The global queue switch and per-request approval both default off. Starting the systemd service alone cannot enable generation. Before enabling it in the admin page, verify account terms and usage; the page asks for confirmation and scheduled AI generation remains locked off.

The unit runs as `blogpilot`, uses a private temporary directory, a restrictive umask, `NoNewPrivileges`, `ProtectSystem=strict`, `ProtectHome`, and a writable state directory only for Codex authentication. The app remains responsible for scheduled feed collection inside Docker; no separate collection worker is required.

## Credentials and file permissions

- Keep `ADMIN_PASSWORD_HASH`, `APP_SESSION_SECRET`, and `WORKER_TOKEN` in the ignored local `.env` or a root-managed secret file. Never put plaintext passwords, OAuth files, or tokens in Git, Docker image layers, command-line arguments, or logs.
- Create the admin values with `scripts/create_admin_secrets.py`; protect the resulting environment file as `0600` for the app owner or `0640` for root plus the dedicated group as appropriate.
- Log in to Codex CLI as `blogpilot` with its persistent `CODEX_HOME`. Do not copy a developer's Codex home directory or tokens onto the server. The app does not mount the Docker socket and the host worker does not use an API-key fallback.
- Keep admin port 8091 on loopback. Do not add a reverse proxy or public firewall rule as part of this guide.
- The minimum password accepted by `scripts/create_admin_secrets.py` is now 8 characters at the operator's request. This is only a minimum, not a recommendation: use a unique, high-entropy password of 14 or more characters. The hash is scrypt; login attempts are rate limited and sessions expire. Loopback binding is required and does not make a weak/reused password safe.

## Logs, disk, backups, and recovery

Compose caps app JSON logs at three 10 MiB files. The systemd workers write to journald and do not log prompts, generated output, authorization headers, CLI stdout/stderr, or exception text. Set a journald disk quota through host administration, monitor Docker storage and the SQLite volume, and alert before disk exhaustion. The repository does not set a host-wide log policy or delete SQLite records.

The operator reports that an SQLite online backup and `PRAGMA integrity_check` succeeded during Phase 6, but restore testing is still outstanding. For another backup, write the snapshot into the persistent app data volume, not container `/tmp`, then extract it directly to a persistent host directory:

```sh
set -euo pipefail
backup_dir=/opt/blogpilot-backups
backup_name="blogpilot-$(date -u +%Y%m%dT%H%M%SZ).sqlite3"
sudo install -d -o "$(id -un)" -g "$(id -gn)" -m 0700 "$backup_dir"

docker compose exec -T app python - "$backup_name" <<'PY'
import sqlite3
import sys
from pathlib import Path
from sqlalchemy.engine import make_url
from app.core.config import get_settings

url = make_url(get_settings().database_url)
source = url.database
if not source:
    raise SystemExit("SQLite database path is not configured")
target = Path("/srv/blogpilot/data") / sys.argv[1]
if target.exists():
    raise SystemExit("Backup target already exists")
connection = sqlite3.connect(source)
connection.execute("PRAGMA busy_timeout=10000")
connection.execute(f"VACUUM INTO '{str(target).replace(chr(39), chr(39) * 2)}'")
connection.close()
check = sqlite3.connect(target)
print(check.execute("PRAGMA integrity_check").fetchone()[0])
check.close()
PY

docker cp "blogpilot_app:/srv/blogpilot/data/$backup_name" "$backup_dir/$backup_name"
python3.12 - "$backup_dir/$backup_name" <<'PY'
import sqlite3
import sys
connection = sqlite3.connect(sys.argv[1])
print(connection.execute("PRAGMA integrity_check").fetchone()[0])
connection.close()
PY
sha256sum "$backup_dir/$backup_name"
docker compose exec -T app python -c \
  'from pathlib import Path; Path("/srv/blogpilot/data").joinpath(__import__("sys").argv[1]).unlink()' \
  "$backup_name"
```

The persistent host target avoids `/tmp` tmpfs behavior during container copy. If any step fails, keep the in-volume snapshot for diagnosis and do not treat the backup as complete. The documented procedure still needs a restore drill before it is considered recoverable.

On app restart, the scheduler restores feed collection times from SQLite. APScheduler jobs are single-instance and coalesced; a persistent unique key prevents the same slot running twice. The queue worker does not restart automatically under systemd. A task whose outcome is ambiguous is recorded as failed and is not automatically retried. Review `/operations` before approving another request.

## Status API and HomePilot boundary

`GET /api/v1/system/status` keeps its existing fields and adds only service/DB health, collection schedule state and times, last/next collection times, pending count, current generation state, last success/failure times, daily reserved request count/limit, and worker online/offline/paused state. It never returns passwords, bearer tokens, prompts, raw worker error text, or internal logs. Health and readiness responses remain small. The status API is read-only; no HomePilot, Discord, or Kakao integration is included.

## Codex references

- [Codex non-interactive mode](https://learn.chatgpt.com/docs/non-interactive-mode) describes running Codex from scripts such as CI jobs.
- [Using Codex with a ChatGPT plan](https://help.openai.com/en/articles/11369540-using-codex-with-your-chatgpt-plan) explains that CLI activity uses plan limits and that limits vary. It does not establish this account's allowance or authorize unattended content-generation schedules.

Before any future Ubuntu deployment, separately review the current Docker configuration, host firewall, backup restore, filesystem ownership, service unit, account usage settings, and security scan results. No deployment is authorized or performed by this guide.

## Phase 10 NAS deployment and verification record

The operator reports that the NAS was upgraded to the Phase 10 source, migration `0013_operational_events` is active, an online SQLite backup with SHA-256 and completion marker was created and restored to an isolated directory, the 04:30 KST backup timer was enabled, and the Publisher Chromium binary was moved to a root-managed path and launched with Chromium Sandbox. Codex Worker and Publisher restarted, while BlogPilot, PublicHub, and Immich were reported healthy. These are operator-provided results; this checkout did not connect to or independently inspect the NAS.

The DB is `/var/lib/docker/volumes/blogpilot_data/_data/blogpilot.db` in named volume `blogpilot_data`; the app remains loopback-bound at port `8091`. Do not use `docker compose down -v`, alter the named volume, or apply recursive permission changes to Docker data. Preserve `.env`, worker environment, Codex state, Publisher environment, and `/var/lib/blogpilot-publisher/chromium`.

### Install backup service

The deployed backup service uses `blogpilot-backup`, `/mnt/backup/blogpilot/automated`, `/etc/blogpilot/backup.env`, and `WorkingDirectory=/var/lib/blogpilot-backup/work`. It sets `PYTHONPATH=/opt/blogpilot`, `PYTHONDONTWRITEBYTECODE=1`, and keeps `ProtectSystem=strict` and `ProtectHome=true`. The account is not in Docker group. Its ACL is limited to the fixed script/app source, runtime venv read/execute, the required SQLite `_data` directory for backup plus same-DB events, backup output, work directory, and optional GPG home. It must not read the repository `.env`, Codex OAuth, or Publisher state and must not access the Docker socket.

Before installing the unit, verify that the repository script, imported `app` modules, runtime Python, and lock/config files are root-owned or otherwise not writable by the service account. The unit runs the script as `blogpilot-backup`, never as root. It requires the `/mnt/backup` mount and checks it at runtime; no timer run should fall through to the root filesystem.

```sh
sudo namei -l /opt/blogpilot/scripts/backup_sqlite.py
sudo namei -l /opt/blogpilot-runtime/venv/bin/python
sudo -u blogpilot-backup test -r /opt/blogpilot/scripts/backup_sqlite.py
sudo -u blogpilot-backup test -x /opt/blogpilot-runtime/venv/bin/python
sudo -u blogpilot-backup test ! -w /opt/blogpilot/scripts/backup_sqlite.py
sudo -u blogpilot-backup test ! -w /opt/blogpilot/app
sudo test "$(findmnt -n -o TARGET --target /mnt/backup)" = /mnt/backup
sudo systemctl daemon-reload
sudo systemd-analyze verify /etc/systemd/system/blogpilot-backup.service \
  /etc/systemd/system/blogpilot-backup.timer
sudo systemctl start blogpilot-backup.service
sudo systemctl status --no-pager blogpilot-backup.service
```

The operator reports the timer is enabled. The first scheduled 04:30 run remains unverified; after installation or systemd changes, manually verify the next trigger and service result:

```sh
sudo systemctl enable --now blogpilot-backup.timer
systemctl list-timers --all blogpilot-backup.timer
systemctl show blogpilot-backup.timer -p ActiveState -p NextElapseUSecRealtime
```

### Chromium sandbox and AppArmor

The operator reports Playwright `1.66.0`, Chromium `160.0.8195.19`, and a root-managed browser path `/opt/blogpilot-browser`. The unit uses `PLAYWRIGHT_BROWSERS_PATH=/opt/blogpilot-browser` and makes that path read-only. It permits writes only to `/var/lib/blogpilot-publisher` and `/tmp`. Preserve the existing authenticated profile at `/var/lib/blogpilot-publisher/chromium`. Keep `kernel.apparmor_restrict_unprivileged_userns=1`, `chromium_sandbox=True`, and `NoNewPrivileges=true`; do not use `--no-sandbox` or relax the kernel setting.

Before running a browser installer as root, inspect every parent of the installer Python and lock file. If any are writable by `blogpilot-publisher` or another service account, stop; do not execute that interpreter as root. Use a root-owned installer environment with the reviewed, pinned Playwright version if the current Publisher venv is not root-managed. Install the pinned Playwright `1.66.0` Chromium `160.0.8195.19` build to the root-managed path `/opt/blogpilot-browser`; never delete or overwrite the persistent login profile.

```sh
sudo systemctl stop blogpilot-tistory-publisher.service
sudo namei -l /opt/blogpilot-publisher/venv/bin/python
sudo namei -l /opt/blogpilot/requirements.lock
sudo namei -l /opt/blogpilot/requirements-publisher.lock
sudo install -d -o root -g root -m 0755 /opt/blogpilot-browser
# Continue only when the interpreter and reviewed lock are not service-writable.
sudo env PLAYWRIGHT_BROWSERS_PATH=/opt/blogpilot-browser \
  /opt/blogpilot-publisher/venv/bin/python -m playwright install chromium
sudo find /opt/blogpilot-browser -xdev \
  \( ! -user root -o -perm /022 \) -print
```

The operator reports that the AppArmor user-namespace exceptions name only the root-managed Chromium and Headless Shell executables below `/opt/blogpilot-browser`. Where those exception entries use `flags=(unconfined)`, they are user-namespace permission exceptions, **not enforcing confinement profiles**. Do not describe them as such. Preserve the separate Chromium sandbox and seccomp layers. Do not add a global AppArmor relaxation. On browser upgrades, review/update only these exact executable paths, reload the dedicated rules, and confirm Publisher cannot write the binaries or ancestors. The operator reports successful sandbox startup and renderer `NoNewPrivs=1`, `Seccomp=2`; this is not independently re-observed here.

The wrapper previously returned 143 on a supervisor `SIGTERM`, causing systemd to record the expected service stop as a failure. It now exits successfully when the wrapper itself receives `SIGTERM`; a worker child that independently exits non-zero still propagates its status. A subprocess regression test checks both paths. The renderer’s MESA-EGL GPU warning did not block browser operation, so no GPU permissions were added.

For a host-side recheck, inspect the Renderer process fields:

```sh
sudo systemctl start blogpilot-tistory-publisher.service
sudo systemctl status --no-pager blogpilot-tistory-publisher.service
sysctl kernel.apparmor_restrict_unprivileged_userns
ps -eo pid,args | grep '[c]hrome.*--type=renderer'
renderer_pid=$(ps -eo pid,args | awk '/[c]hrome.*--type=renderer/ {print $1; exit}')
test -n "$renderer_pid"
sudo grep -E '^(NoNewPrivs|Seccomp):' "/proc/$renderer_pid/status"
```

Expected values are `kernel.apparmor_restrict_unprivileged_userns = 1`, `NoNewPrivs: 1`, and `Seccomp: 2`. Check the service log and AppArmor audit log for denials. On each Playwright/Chromium revision update, install into a new root-managed revision directory, update only the exact AppArmor user-namespace exception paths, reload and review those exceptions, verify Chromium sandbox and renderer seccomp properties, and only then switch the service. Keep the old browser directory and profile until the new version is confirmed; never copy or reset the login profile during this change.

Still unverified on the NAS: Publisher login/session persistence after restart, unattended scheduled AI, full NAS reboot recovery, the first scheduled backup run, GPG-encrypted backup, and HomePilot integration. A user-authorized public test post was verified from Windows on 2026-12-31; Tistory's permission for unattended Playwright publication remains unconfirmed. The operator reports manual backup and isolated restore success; this checkout did not repeat them.

## Phase 9-7 업그레이드 체크리스트

이 단계에서는 운영 NAS에 접속하지 않는다. 별도 유지보수 시 다음 순서를 지킨다.

1. `/opt/blogpilot`의 branch/commit/diff, container mounts/ports, service definitions 및 `/etc/blogpilot` 권한을 읽기 전용으로 기록한다.
2. 현재 서비스 상태와 SQLite URL을 확인하고 기존 `.env`, Codex worker env, Chromium 프로필 경로/ACL, 현재 image ID를 메타데이터만 기록한다. 인증파일 내용을 로그/터미널에 출력하지 않는다.
3. 운영 DB에 `scripts/backup_sqlite.py`를 실행하고 complete marker, checksum, integrity, counts, Alembic revision 및 격리 restore 결과를 검토한다. 이 검증이 실패하면 업그레이드를 중단한다.
4. 실행 중인 이미지를 삭제하지 않고 image ID/tag와 systemd unit/timer를 보존한다. 신규 image build와 migration은 별도 복제 DB에서 먼저 시험한다.
5. Phase 9 코드와 0011–0013 migration 차이를 비교하고 worker/publisher env file·프로필 bind path가 유지되는지 확인한다. migration을 실제 DB에 적용하기 직전 백업을 다시 만든다.
6. BlogPilot app만 maintenance window에서 정지하고 백업을 다시 확인한 뒤 앱을 올려 migration을 적용한다. Codex/Publisher worker는 자동 재실행하지 않는다. 필요하면 운영자 확인 후 기존 방식대로 각각 재시작한다.
7. Health, migration head, SQLite integrity, 기존 source/article/job/event counts, worker/publisher heartbeat, loopback bind, resource/security options를 검증한다.
8. 실패하면 BlogPilot만 정지하고 보존 이미지와 원본 DB 백업으로 되돌린다. Phase 9 DB를 기존 앱이 직접 열기 전 schema downgrade 호환을 확인한다. PublicHub/Immich/HomePilot은 조작하지 않는다.
9. 백업 timer는 service user와 GPG 키 권한을 별도로 확인한 뒤 등록한다. Timer 상태, 수동 1회 백업, 격리 복원, 재부팅 후 자동 시작 확인을 완료해야 운영 검증으로 기록한다.

이 체크리스트의 각 단계가 이후 운영자 보고로 확인된 범위와 아직 미검증인 항목은 위 Phase 10 절 및 [Phase 10 report](PHASE_10_REPORT.md)에 구분해 기록한다. 이번 checkout에서는 NAS에 접속하지 않았다.


## Phase 13 예약 생성 및 Publisher 큐 운영

기본값은 예약 생성, 자동 승인, Worker 큐, Publisher 자동 큐가 모두 비활성이다. 관리자 `/operations`에서 소재 수집 및 생성 일정을 설정한다. AI 예약 생성은 계정 지원 범위와 과금 조건을 운영자가 확인한 경우에만 활성화한다. 호스트의 공식 Codex CLI Worker는 `blogpilot-worker.service`의 `--watch` 모드로 대기하며 한 번에 하나의 승인된 요청만 가져온다. 앱 컨테이너가 Codex를 실행하거나 유료 API로 전환하지 않는다.

자동 승인 값은 현재 `AUTO_APPROVAL_ENABLED` 환경변수에서 읽는다. 기본값은 false다. 이 설정은 DB에 저장되지 않고 관리자 UI에서 토글할 수 없으며, 앱 프로세스를 재시작해야 반영된다. 자동 검증이 승인되어도 `fact_checked_at`을 기록하지 않는다. 자동 검증 조건과 그 한계는 관리자 승인 또는 원문 대조 이력을 대신하지 않는다.

Publisher 자동 큐와 전체 중지는 `/operations`의 통합 자동화 제어에서 바꾼다. Publisher 큐는 생성 완료 후 검증된 글을 전달한다. 공개 발행 경로는 소스에 있으나 운영 NAS의 자동 발행 설정은 비활성으로 유지한다. Tistory 자동화 정책 허용 여부와 NAS 실환경 호환성이 확인되기 전 활성화하지 않는다. 인증, 사용 한도, 알 수 없는 실행 실패 또는 검증 실패 시 중단하고 자동 재시도하지 않는다. 사용 한도 또는 일반 Worker 오류 뒤에는 관리자 확인 및 안전한 stop acknowledgment가 필요하다.

예약 슬롯에서 적격 소재가 없으면 `SKIPPED_NO_CANDIDATE` 상태로 끝난다. 생성 요청, Worker claim, Codex 호출을 만들지 않는다. 기존 소재의 생성 요청이 어떤 상태든 다시 등록하지 않는다. 생성 요청 #4 중복 방지는 isolated fixture로 검증했으며 운영 DB에 직접 접근하거나 수정하지 않았다.

운영 확인:

```sh
curl -fsS http://127.0.0.1:8091/health
curl -fsS http://127.0.0.1:8091/api/v1/system/status
sudo systemctl status --no-pager blogpilot-worker.service
sudo journalctl -u blogpilot-worker.service -n 100 --no-pager
```

인증된 Worker API의 `GET /api/v1/worker/queue/status` 응답에는 queue enabled, 대기 여부와 영속 queue state가 포함된다. stop state `LIMIT_REACHED`, `PAUSED`, `AUTH_REQUIRED`에서는 watch Worker가 새 작업을 claim하지 않는다. 중지 상태를 해소하기 전에 계정 인증 및 사용 조건을 직접 확인한다. 이 checkout에서는 NAS 서비스나 운영 DB를 변경하지 않았다.

## 검토된 릴리스 배포 스크립트

`/opt/blogpilot`에서 일반 서비스 저장소 소유자로 실행한다. `BLOGPILOT_RELEASE_TAG`와 `BLOGPILOT_RELEASE_SHA`를 명시하고 `bash scripts/deploy_release.sh`를 실행한다. 스크립트는 tag와 GitHub check-runs, clean 상태 및 lock을 확인하고, 일시중지 후 현재 작업 종료를 기다린다. 전용 backup service 결과를 확인하고 `verify_restore.py`로 별도 디렉터리에 복원 검증한 후 BlogPilot 앱만 교체한다. DB는 자동 복원하지 않는다. 실패하고 Alembic revision이 그대로인 경우에만 이전 앱 이미지를 복구하며, revision이 바뀌면 worker를 중단 상태로 둔다. 실행 전 sudoers, `gh` 로그인, Docker Compose image 이름, backup mount 및 systemd 권한을 테스트 환경에서 확인해야 한다. 실제 NAS 적용은 이 변경에서 수행하지 않았다. 자세한 조건은 `FINAL_INTEGRATION_REPORT.md`를 본다.

## Final integration branch settings and migration

`feature/final-integration` introduces Alembic revision `final_auto_settings_20261229` (28 characters) after `0013_operational_events`. It adds database-backed controls for automatic approval, score/age selection, daily generation/scheduled-generation/publication caps, and Discord notification enablement. Default values keep automatic approval and notification off. The one-time scheduler initialization copies the existing `AUTO_APPROVAL_ENABLED` value only for rows not yet initialized; subsequent changes come from the administrator UI.

### HomePilot read-only status contract

Configure a separate random `HOMEPILOT_STATUS_TOKEN` (32 or more characters) in the protected app environment. It is not the worker token and is never returned by the API. `GET /api/v1/monitoring/homepilot` requires `X-HomePilot-Token`; absent configuration returns 503 and an incorrect token returns 401. The JSON contains service/version/health, scheduler and next run times, worker/publisher states and counts, automation pause, recent collection/generation summaries, review/publisher counts, backup timestamps, redacted operational event kind/severity/time, and the most recent GitHub update check. It deliberately omits event details, prompts, article text, secrets, login material, and browser profile paths. Example:

```json
{
  "service": "BlogPilot",
  "version": "0.4.2",
  "health": "ok",
  "database": "ok",
  "scheduler": {"state": "RUNNING", "collection_enabled": true, "next_collection_at": "2026-12-30T06:00:00+09:00"},
  "worker": {"status": "offline", "queue_state": "OFFLINE", "pending_count": 0, "running_count": 0},
  "publisher": {"status": "OFFLINE", "pending_count": 0, "uncertain_count": 0},
  "automation_paused": false,
  "counts": {"sources": 0, "review_pending": 0, "approved": 0, "publisher_pending": 0, "publisher_failed": 0},
  "backup": {"last_success_at": null, "last_failure_at": null, "next_scheduled_at": null},
  "recent_events": [],
  "admin_action_required": true,
  "update": null
}
```

The endpoint is read-only and requires a dedicated token. HomePilot has not consumed it in a live integration test. `BLOGPILOT_BACKUP_TIMER_ENABLED=1` is required for the app to report the configured 04:30 KST next backup time; the application does not inspect host systemd itself.

### GitHub release approval and deployment handoff

The administrator operations page checks only GitHub's stable latest-release API, resolves the annotated/lightweight tag to a full commit SHA, and reads check-runs for that SHA. Missing, incomplete, failed, malformed, or non-newer releases cannot be approved. The approval is persisted as an operational event. The host-side `scripts/deploy_release.sh` requires a matching open approval event for the exact tag/SHA in addition to its existing GitHub Release and all-checks-success checks. The web app does not receive Docker or sudo access. After a successful deploy, repeating the same tag/SHA is refused by the host helper. A failed deploy is recorded with the tag/SHA; resolving the cause and retrying requires a new administrator approval event.

Scheduled automatic updating remains unimplemented and disabled. An operator still invokes the release script manually after administrator approval. No GitHub token is stored by the app for public release checks; no arbitrary branch or user-supplied URL is followed.

### Migration branch convergence

This feature adds `final_auto_settings_20261229` with `down_revision=0013_operational_events`. The separate Phase 11 worktree has an uncommitted `0014_phase11_publication_settings`; do not edit it or copy one revision over the other. When both branches are intentionally integrated, first review both migration contents and existing data, then add an Alembic merge revision whose `down_revision` is the tuple `("final_auto_settings_20261229", "0014_phase11_publication_settings")`. Run `alembic upgrade heads` against a disposable copy of an 0013 database and verify both sets of columns/rows before any production migration. A downgrade across either branch is not an app-only rollback: stop both Workers, keep the new DB and backup, and require an attended compatibility/data-loss decision. Never auto-restore the old DB over new writes.

The UI stores settings through CSRF-protected admin endpoints. Effective server limits are clamped to two total AI requests, one scheduled request, and one publication per KST day. Reaching the AI request budget persists `LIMIT_REACHED` and stops new claims until an administrator acknowledges it. The publication cap is visible for future operator planning, while live automatic publication remains blocked.

`DISCORD_WEBHOOK_URL` is optional and is never stored in SQLite. The webhook allowlist accepts only Discord HTTPS webhook URLs. Notifications are emitted asynchronously after commit; failures are logged by exception type/status only and cannot fail the pipeline. Keep the URL in a protected environment file with restrictive permissions.

This migration has not been applied to the NAS. Do not deploy until a reviewed branch integration resolves the separate uncommitted Phase 11 revision `0014_phase11_publication_settings`; if both histories are combined, create and verify an Alembic merge revision. No production settings, database, worker, or Publisher were changed.

### Final integration follow-up

The administrator operations page checks the latest stable release and records approval for one exact tag and commit SHA. The host deployment script independently verifies the public GitHub release and successful check-runs before it proceeds. The app does not have Docker or sudo access. An operator must run the script on the host.

The read-only HomePilot route is `GET /api/v1/monitoring/homepilot`, authenticated with `X-HomePilot-Token`. Configure a separate random token in the protected application environment as `HOMEPILOT_STATUS_TOKEN`, with at least 32 characters. The response omits event details and article content. The route has passed an isolated app test, but no HomePilot client has consumed it.

The new migration is `final_auto_settings_20261229`, down from `0013_operational_events`. A v0.4.2 image cannot start on a DB that already has this revision. If deployment fails after migration, keep the database and verified backup, stop Worker and Publisher, and leave automation paused for attended recovery. Do not restore the old DB over new writes automatically. The actual host deployment script and systemd rollback were not end-to-end tested on this PC.


## Root-managed unattended release deployment (optional, disabled by default)

The release watcher is a separate host-side systemd oneshot and six-hour timer. The application container receives neither `/run/docker.sock` nor host service privileges. The service runs a root-owned copy of the watcher and deployment helper; Git commands against `/opt/blogpilot` run as the checkout owner. Docker access is confined to this root-managed host unit. The timer can be enabled while deployments remain disabled.

Install from a reviewed, clean release checkout as the normal BlogPilot checkout owner (not with `sudo`):

```sh
cd /opt/blogpilot
git status --short
git rev-parse HEAD
./scripts/install_auto_deploy.sh
systemctl status blogpilot-auto-deploy.timer --no-pager
systemctl cat blogpilot-auto-deploy.service
sudo stat -c '%U:%G %a %n' /usr/local/libexec/blogpilot-auto-deploy /usr/local/libexec/blogpilot-deploy-release /etc/blogpilot/auto-deploy.env
```

The installer does not overwrite an existing `/etc/blogpilot/auto-deploy.env`. On first install it copies the example with mode `0600`, whose policy is `BLOGPILOT_AUTO_DEPLOY_ENABLED=false`. It verifies systemd unit syntax and enables the timer. Existing policy must be reviewed separately. To authorize unattended updates, an administrator edits that root-owned policy file and chooses an explicit supported release window, for example: `sudoedit /etc/blogpilot/auto-deploy.env`. Keep the default false until the host-specific rollback, migration, backup, and service checks have been accepted. Never enable an unbounded version range.

The watcher uses GitHub's public latest-release, tag, and commit check-runs APIs. It requires a stable semantic version newer than the installed app, within both configured bounds, a tag resolving to a full commit SHA, and a non-empty complete set of successful check-runs. It does not accept arbitrary branches or user-provided URLs. The deployment helper then runs the existing host deployment procedure, including pausing automation, draining current work, verified online backup/restore, image preservation, health and safety checks, and no-overwrite DB recovery rules. Automatic public Tistory publication remains blocked.

Each release gets one terminal attempt. A nonzero deployment result records `FAILED`; a service restart after a persisted `RUNNING` record changes it to `BLOCKED_UNCERTAIN`. Both states stop later unattended deployments until an administrator reviews the journal, state file, app/DB/image compatibility, and any new writes. Do not clear the state or replay a release merely to make the timer green. An administrator may disable the timer with `sudo systemctl disable --now blogpilot-auto-deploy.timer`. The state is root-owned under `/var/lib/blogpilot-auto-deploy/state.json`; do not edit it while the unit is active.

The installed helpers are static root-owned copies. When a later approved release changes deployment logic, reinstall/refresh those helpers through the reviewed installer before authorizing that release. The watcher does not self-replace its root helper. The example range ends at `0.4.99`; update it deliberately before a later minor/major series.

This host setup, systemd hardening, service account permissions, Docker operations, release polling, automatic deployment, and failure recovery have not been exercised on the NAS or an Ubuntu host from this Windows environment. The fixture tests validate policy decisions and at-most-once state transitions only. Keep automatic deployment disabled until the separate host acceptance procedure is completed.
