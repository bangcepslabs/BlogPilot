# BlogPilot 운영 백업 및 복구

이 절차는 Docker named volume의 SQLite 파일을 호스트에서 online backup한다. `blogpilot-backup`은 Docker group에 넣지 않으며 Docker socket과 Chromium/Codex 자격 증명에 접근하지 않는다. 백업 코드는 root로 실행하지 않는다.

## 검증 및 보호 범위

운영자가 보고한 설치 상태는 `/mnt/backup/blogpilot/automated`, 계정 `blogpilot-backup`, 매일 04:30 KST systemd timer다. 운영 DB는 `/var/lib/docker/volumes/blogpilot_data/_data/blogpilot.db`이며 Alembic revision은 `0013_operational_events`라고 보고됐다. 운영자는 백업, SHA-256/완료 마커 생성, 별도 디렉터리 복원 검증 및 timer 활성화를 완료했다고 보고했다. NAS에서 독립 확인하거나 다시 실행하지 않았다.

`scripts/backup_sqlite.py`는 SQLite Backup API를 사용해 WAL 상태의 DB를 백업한다. 백업본의 `integrity_check`, 테이블별 행 수, Alembic revision, SHA-256, 크기, UTC 시각, 앱 버전 및 전체 Git commit을 검증·기록한다. `.complete.json`은 검증과 운영 DB event 기록 뒤 원자적으로 생성한다. `.partial`은 완료 백업이 아니다. Git SHA는 root가 읽기 전용 Git 명령으로 얻은 전체 SHA를 `/etc/blogpilot/backup.env`의 `BLOGPILOT_GIT_COMMIT`에 넣는다. 백업 계정은 `.git`에 접근하지 않는다.

백업 event는 원본과 같은 `DATABASE_URL`로 설정된 운영 SQLite에 기록한다. DB 경로가 다르거나 event 기록이 실패하면 완료 마커를 만들지 않는다. 성공/실패 event 기록에 필요한 권한 때문에 백업 계정은 DB 전용 `_data` 디렉터리의 좁은 ACL을 사용한다. 전체 named volume에 `chmod`/`chown`을 적용하지 않는다.

`/mnt/backup`이 실제 mount가 아니면 중단하고, 출력 디렉터리가 해당 mount 하위가 아니거나 group/other 접근이 있으면 중단한다. 백업 DB·marker·선택적 GPG config archive는 `0600`, 대상 디렉터리는 `0700`으로 제한한다. 자동 보존 삭제는 없다. **SQLite 백업 DB는 암호화되지 않는다. SHA-256은 암호화를 대체하지 않는다.** `.env`, OAuth, Codex 및 Chromium 프로필은 백업 대상에서 제외한다. GPG config archive는 설치된 공개 recipient를 명시한 경우에만 생성되며 NAS에서 암호화 동작을 시험하지 않았다.

## 운영 설정 값

`blogpilot-backup.service`는 다음 제한을 둔다.

- `User=blogpilot-backup`, Docker group 비가입
- `WorkingDirectory=/var/lib/blogpilot-backup/work`
- `EnvironmentFile=/etc/blogpilot/backup.env`
- `PYTHONPATH=/opt/blogpilot`, `PYTHONDONTWRITEBYTECODE=1`
- root 관리 `/opt/blogpilot-runtime/venv` read-only
- `ProtectSystem=strict`, `ProtectHome=true`, `NoNewPrivileges=true`, `UMask=0077`
- 쓰기 허용 경로: backup destination, DB 전용 `_data`, work directory, 선택적 GPG home
- `/mnt/backup`과 DB 볼륨 경로가 없으면 systemd가 시작을 막고 script도 mount를 다시 검사

Work directory는 백업 계정이 접근할 수 있게 미리 만든다. 운영 `.env`를 읽게 하지 않는다. `/opt/blogpilot` 대신 `/var/lib/blogpilot-backup/work`를 working directory로 사용해 Pydantic이 repo의 `.env`를 자동 읽어 permission error를 내던 문제를 피한다.

## 최초 설치 또는 재확인 명령

운영자가 제공한 내용상 NAS에는 이미 계정, backup.env 및 timer가 설치됐다. 아래는 신규 설치/구성 재확인 순서이며, 이미 적용된 호스트에서 무심코 재실행하지 않는다.

```sh
sudo test "$(findmnt -n -o TARGET --target /mnt/backup)" = /mnt/backup
sudo getent passwd blogpilot-backup
id blogpilot-backup
sudo install -d -o blogpilot-backup -g blogpilot-backup -m 0700 \
  /mnt/backup/blogpilot/automated \
  /var/lib/blogpilot-backup/work \
  /var/lib/blogpilot-backup/restore \
  /var/lib/blogpilot-backup/gnupg
sudo -u blogpilot-backup test -x /mnt/backup
```

`id blogpilot-backup`에 `docker` group이 없어야 한다. `/mnt/backup` traverse가 막힌 경우 해당 mountpoint에만 `u:blogpilot-backup:--x` ACL을 부여한다. 전체 mount 권한이나 소유권을 바꾸지 않는다.

```sh
sudo setfacl -m u:blogpilot-backup:--x /mnt/backup
sudo -u blogpilot-backup test -x /mnt/backup
```

Git SHA 조회는 저장소 코드를 실행하지 않는 read-only 명령이다. 이를 root로 수행하고 전체 SHA를 root 관리 backup.env에 기록한다.

```sh
sudo git -C /opt/blogpilot rev-parse --verify HEAD
sudo install -o root -g blogpilot-backup -m 0640 /dev/null /etc/blogpilot/backup.env
sudoedit /etc/blogpilot/backup.env
```

`backup.env` 예시는 다음과 같다. 실제 commit ID와 필요 시 GPG fingerprint를 관리자가 채운다.

```dotenv
DATABASE_URL=sqlite:////var/lib/docker/volumes/blogpilot_data/_data/blogpilot.db
BLOGPILOT_GIT_COMMIT=<full-40-or-64-character-commit-sha>
BLOGPILOT_BACKUP_GPG_RECIPIENT=<optional-installed-public-key-fingerprint>
```

백업 계정에는 fixed root-managed script, import하는 `app` 코드, Compose 및 deploy templates를 읽을 권한만 부여한다. `.env`와 `.git` 권한은 주지 않는다.

```sh
sudo setfacl -m u:blogpilot-backup:--x /opt
sudo setfacl -m u:blogpilot-backup:r-x /opt/blogpilot
sudo setfacl -R -m u:blogpilot-backup:r-X \
  /opt/blogpilot/app /opt/blogpilot/scripts /opt/blogpilot/deploy
sudo setfacl -m u:blogpilot-backup:r-- /opt/blogpilot/docker-compose.yml
sudo -u blogpilot-backup test -r /opt/blogpilot/scripts/backup_sqlite.py
sudo -u blogpilot-backup test ! -w /opt/blogpilot/scripts/backup_sqlite.py
```

root 관리 venv는 읽기/실행만 허용한다. venv나 interpreter를 `blogpilot-backup`이 수정할 수 있게 하지 않는다.

```sh
sudo setfacl -m u:blogpilot-backup:--x /opt/blogpilot-runtime
sudo setfacl -R -m u:blogpilot-backup:r-X /opt/blogpilot-runtime/venv
sudo -u blogpilot-backup test -x /opt/blogpilot-runtime/venv/bin/python
sudo -u blogpilot-backup test ! -w /opt/blogpilot-runtime/venv/bin/python
```

SQLite backup과 event write에 필요한 ACL은 DB 전용 디렉터리에만 적용한다. `_data`에 예상하지 않은 파일이 있으면 중단하고 다시 검토한다. SQLite sidecar의 default ACL도 같은 scoped directory 안에서만 설정한다.

```sh
dbdir=/var/lib/docker/volumes/blogpilot_data/_data
db="$dbdir/blogpilot.db"
sudo test -f "$db"
sudo find "$dbdir" -mindepth 1 -maxdepth 1 -printf '%f\n'
sudo namei -l "$db"
for path in /var/lib/docker /var/lib/docker/volumes \
  /var/lib/docker/volumes/blogpilot_data; do
  sudo setfacl -m u:blogpilot-backup:--x "$path"
done
sudo setfacl -m u:blogpilot-backup:rwx,d:u:blogpilot-backup:rwx "$dbdir"
sudo setfacl -m u:blogpilot-backup:rw- "$db"
for sidecar in "$db-wal" "$db-shm" "$db-journal"; do
  if sudo test -e "$sidecar"; then
    sudo setfacl -m u:blogpilot-backup:rw- "$sidecar"
  fi
done
sudo -u blogpilot-backup test -r "$db"
sudo -u blogpilot-backup test -w "$db"
sudo -u blogpilot-backup test -w "$dbdir"
```

GPG 사용 시 공개 recipient만 `/var/lib/blogpilot-backup/gnupg`에 `blogpilot-backup`으로 가져와 fingerprint를 확인한다. private key는 이 서버에 두지 않는다. GPG 백업/복원은 미검증이다.

## Unit 설치·수동 백업·timer

```sh
sudo install -o root -g root -m 0644 deploy/systemd/blogpilot-backup.service \
  /etc/systemd/system/blogpilot-backup.service
sudo install -o root -g root -m 0644 deploy/systemd/blogpilot-backup.timer \
  /etc/systemd/system/blogpilot-backup.timer
sudo systemctl daemon-reload
sudo systemd-analyze verify /etc/systemd/system/blogpilot-backup.service \
  /etc/systemd/system/blogpilot-backup.timer
sudo systemctl start blogpilot-backup.service
sudo systemctl status --no-pager blogpilot-backup.service
sudo journalctl -u blogpilot-backup.service -n 50 --no-pager
```

운영자는 timer 활성화를 완료했다고 보고했다. 첫 예약 04:30 실행은 미검증이다. 아래 명령으로 활성 및 다음 예정 시각을 호스트에서 확인한다.

```sh
sudo systemctl enable --now blogpilot-backup.timer
systemctl list-timers --all blogpilot-backup.timer
systemctl show blogpilot-backup.timer -p ActiveState -p NextElapseUSecRealtime
```

## 별도 디렉터리 복원 확인

백업과 marker는 **둘 다** 위치 인자로 넘긴다. 복원 디렉터리는 0700이어야 하고, restore DB는 0600으로 만들어진다. 운영 DB에 복원하거나 파일을 덮어쓰지 않는다.

```sh
backup=$(find /mnt/backup/blogpilot/automated -maxdepth 1 -type f \
  -name 'blogpilot-*.sqlite3' -printf '%f\n' | sort | tail -n 1)
test -n "$backup"
marker="/mnt/backup/blogpilot/automated/${backup%.sqlite3}.complete.json"
sudo -u blogpilot-backup /opt/blogpilot-runtime/venv/bin/python \
  /opt/blogpilot/scripts/verify_restore.py \
  "/mnt/backup/blogpilot/automated/$backup" "$marker" \
  --restore-dir /var/lib/blogpilot-backup/restore
```

운영자가 별도 디렉터리 복원 검증을 완료했다고 보고했다. 다음 실행 때 checksum, `integrity`, `record_counts_match`, `migration_version=0013_operational_events` 결과를 보관하되 DB 내용은 출력/업로드하지 않는다. 자동 삭제는 없다.

## 로컬 fixture

개발용 임시 mount 검사를 위해 `/`를 명시한다. 운영 unit에서는 반드시 `/mnt/backup`을 확인한다. Fixture DB는 Alembic migration 및 operational event table을 갖춰야 성공 마커까지 확인할 수 있다.

```sh
DATABASE_URL=sqlite:////tmp/blogpilot-fixture.db \
BLOGPILOT_GIT_COMMIT="$(git rev-parse --verify HEAD)" \
python scripts/backup_sqlite.py --output /tmp/blogpilot-backups --require-mounted-at /
backup=$(find /tmp/blogpilot-backups -maxdepth 1 -type f \
  -name 'blogpilot-*.sqlite3' -printf '%f\n' | sort | tail -n 1)
python scripts/verify_restore.py "/tmp/blogpilot-backups/$backup" \
  "/tmp/blogpilot-backups/${backup%.sqlite3}.complete.json" \
  --restore-dir /tmp/blogpilot-restore
```

## 상태 API

`/api/v1/monitoring/status`의 `backup`은 운영 DB에 기록된 마지막 성공·실패 event, 시각, 파일 크기 및 integrity를 보여준다. systemd timer를 직접 조회하지 않으므로 다음 04:30 KST는 설정 기반 계산값이며 실제 timer 동작 증거가 아니다. 파일 경로, checksum, 키 및 인증자료는 반환하지 않는다.


## Release deployment watcher interaction

The optional release watcher calls the host deployment helper only after verifying a stable release tag, full target commit SHA, configured version bounds, and complete successful GitHub check-runs. The existing deploy helper creates a fresh online SQLite backup and runs the restore verifier before replacing the app. The watcher does not copy or overwrite the live database from that restore fixture. Automatic rollback may restore the prior app image and checkout only when the current DB migration remains compatible; if the schema changed or compatibility cannot be established, automation and workers stay stopped for attended recovery. Never restore an older DB over post-deployment writes.

On watcher state `FAILED` or `BLOCKED_UNCERTAIN`, preserve the backup, marker, current DB, old image, deployment log, and state JSON. Disable the timer, compare current and target Alembic revisions, verify whether the new app accepted writes, and follow the version-specific migration recovery plan before any retry. The watcher intentionally has no automatic retry or state cleanup.
