# BlogPilot 운영 백업 및 복구

이 절차는 Docker named volume의 SQLite 파일을 호스트에서 온라인 백업한다. `blogpilot-backup`은 Docker group에 넣지 않으며 Docker socket과 Chromium/Codex 자격 증명에 접근하지 않는다. 백업 스크립트는 root로 실행하지 않는다.

## 백업 동작과 보호 범위

`scripts/backup_sqlite.py`는 SQLite Backup API를 사용한다. WAL 상태의 DB를 읽고 백업본의 `integrity_check`, 테이블별 행 수, Alembic revision, SHA-256, 크기, 시각, 앱 버전, 배포 시 주입한 전체 Git commit을 검증·기록한다. 마지막에 `.complete.json`을 원자적으로 생성하며, `.partial`은 완료 백업으로 인정하지 않는다. 백업 성공·실패 이벤트는 `DATABASE_URL`로 설정된 같은 운영 DB에 기록한다. 이벤트 DB와 원본 DB 경로가 다르면 완료 마커 없이 실패한다.

대상 `/mnt/backup`이 실제 마운트가 아니면 중단한다. 백업 계정은 `/mnt/backup/blogpilot/automated`에만 쓰며 디렉터리와 파일은 `0700`/`0600`에 해당하는 접근으로 제한한다. 자동 보존 삭제는 하지 않는다. 운영 SQLite 파일은 **암호화되지 않는다**. 완료 마커의 SHA-256은 무결성 확인이지 암호화가 아니다. 민감 설정 아카이브는 GPG 수신자가 명시된 경우에만 암호화해 만든다. `.env`, OAuth, Codex 및 Chromium 프로필은 대상에서 제외한다.

## NAS 최초 설치

아래 명령은 운영자가 NAS에서 검토 후 순서대로 실행한다. 이 작업은 이번 개발 단계에서 실제 NAS에 실행하지 않았다.

```sh
sudo test "$(findmnt -n -o TARGET --target /mnt/backup)" = /mnt/backup
sudo install -d -o root -g root -m 0755 /etc/blogpilot
sudo getent passwd blogpilot-backup >/dev/null || \
  sudo useradd --system --home-dir /var/lib/blogpilot-backup --create-home \
    --shell /usr/sbin/nologin blogpilot-backup
sudo install -d -o blogpilot-backup -g blogpilot-backup -m 0700 \
  /mnt/backup/blogpilot/automated /var/lib/blogpilot-backup/restore
sudo -u blogpilot-backup test -x /mnt/backup
id blogpilot-backup
```

`id` 결과에 `docker` group이 없어야 한다. Git SHA는 서비스 계정 권한을 넓히지 않고 root가 읽기 전용 Git 명령으로 확인한다. 이 명령은 저장소 코드를 실행하지 않는다.

`test -x /mnt/backup`이 실패하면 mountpoint 자체에 해당 계정의 traverse ACL만 추가하고 확인한다. mount 아래 전체 소유권 변경은 하지 않는다.

```sh
sudo setfacl -m u:blogpilot-backup:--x /mnt/backup
sudo -u blogpilot-backup test -x /mnt/backup
```

```sh
sudo git -C /opt/blogpilot rev-parse --verify HEAD
```

출력한 전체 SHA를 root 전용 운영 설정에 `BLOGPILOT_GIT_COMMIT`으로 넣는다. `DATABASE_URL`은 아래 운영 파일 경로와 정확히 일치시킨다. GPG recipient는 설치·검증된 공개키가 있을 때만 설정한다.

```sh
sudo install -o root -g blogpilot-backup -m 0640 /dev/null /etc/blogpilot/backup.env
sudoedit /etc/blogpilot/backup.env
```

The backup account also needs read/execute access to the fixed root-managed script, imported `app` modules, Compose file and `deploy` unit templates. Grant only those source paths; do not grant `.env` or `.git` access. These files must not be writable by the backup account.

```sh
sudo setfacl -m u:blogpilot-backup:--x /opt
sudo setfacl -m u:blogpilot-backup:r-x /opt/blogpilot
sudo setfacl -R -m u:blogpilot-backup:r-X \
  /opt/blogpilot/app /opt/blogpilot/scripts /opt/blogpilot/deploy
sudo setfacl -m u:blogpilot-backup:r-- /opt/blogpilot/docker-compose.yml
sudo -u blogpilot-backup test -r /opt/blogpilot/scripts/backup_sqlite.py
sudo -u blogpilot-backup test -r /opt/blogpilot/deploy/systemd/blogpilot-backup.service
sudo -u blogpilot-backup test ! -w /opt/blogpilot/scripts/backup_sqlite.py
```

파일 형식 예시(실제 commit 값과 recipient는 관리자가 채운다):

```dotenv
DATABASE_URL=sqlite:////var/lib/docker/volumes/blogpilot_data/_data/blogpilot.db
BLOGPILOT_GIT_COMMIT=<full-40-or-64-character-commit-sha>
BLOGPILOT_BACKUP_GPG_RECIPIENT=<optional-installed-public-key-fingerprint>
```

백업 계정은 DB 백업 외 운영 이벤트를 같은 DB에 기록해야 하므로 SQLite 파일과 해당 DB 전용 디렉터리에만 ACL을 부여한다. Docker 볼륨 전체에 `chmod`/`chown`을 적용하지 않는다. `_data`에 다른 파일이 존재하면 중단하고 권한 범위를 다시 설계한다.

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

이 ACL은 named volume 디렉터리에 한정되지만 DB와 SQLite sidecar를 수정할 권한을 부여한다. 계정에 Docker 제어 권한을 주는 것보다 범위가 좁다. Docker가 볼륨 권한을 다시 만들거나 DB를 교체하면 백업을 실행하기 전에 ACL을 재확인한다. 백업이 끝나면 운영 담당자는 `getfacl` 출력과 사용자 그룹을 점검한다.

```sh
sudo install -o root -g root -m 0644 deploy/systemd/blogpilot-backup.service \
  /etc/systemd/system/blogpilot-backup.service
sudo install -o root -g root -m 0644 deploy/systemd/blogpilot-backup.timer \
  /etc/systemd/system/blogpilot-backup.timer
sudo systemctl daemon-reload
sudo systemd-analyze verify /etc/systemd/system/blogpilot-backup.service \
  /etc/systemd/system/blogpilot-backup.timer
sudo systemctl enable --now blogpilot-backup.timer
systemctl list-timers blogpilot-backup.timer
```

Service는 `User=blogpilot-backup`, `UMask=0077`, `NoNewPrivileges=true`, 읽기 전용 `/opt/blogpilot`, 쓰기 가능한 백업 디렉터리와 해당 DB 디렉터리로 제한한다. `RequiresMountsFor`가 backup mount와 Docker volume 경로를 요구한다. 04:30 Asia/Seoul timer가 실제 등록된 것으로 관제 API가 증명하지는 않는다.

## 최초 수동 실행 및 확인

```sh
sudo systemctl start blogpilot-backup.service
sudo systemctl status --no-pager blogpilot-backup.service
sudo journalctl -u blogpilot-backup.service -n 50 --no-pager
sudo find /mnt/backup/blogpilot/automated -maxdepth 1 -type f \
  \( -name 'blogpilot-*.sqlite3' -o -name 'blogpilot-*.complete.json' \) -printf '%M %u:%g %f\n'
```

가장 최근 DB 백업과 같은 timestamp의 완료 마커를 선택해 별도 복원 디렉터리에서 검증한다. 복원본은 실제 서비스에 연결하지 않는다.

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

출력의 `integrity`, `checksum_match`, `record_counts_match`, `migration_version`을 기록하고 예상 migration `0013_operational_events` 및 운영 count와 비교한다. 이 테스트가 통과하기 전에는 운영 백업을 검증 완료로 표시하지 않는다. 자동 삭제나 운영 DB 덮어쓰기는 하지 않는다.

## 수동 로컬 fixture 검증

개발 테스트용 명령은 host mount 검사에 `/`를 지정한다. 운영 service는 항상 `/mnt/backup` 검사를 유지한다.

```sh
DATABASE_URL=sqlite:////tmp/blogpilot-fixture.db \
BLOGPILOT_GIT_COMMIT="$(git rev-parse --verify HEAD)" \
python scripts/backup_sqlite.py --output /tmp/blogpilot-backups --require-mounted-at /
backup=$(find /tmp/blogpilot-backups -maxdepth 1 -type f -name 'blogpilot-*.sqlite3' -printf '%f\n' | sort | tail -n 1)
python scripts/verify_restore.py "/tmp/blogpilot-backups/$backup" \
  "/tmp/blogpilot-backups/${backup%.sqlite3}.complete.json" --restore-dir /tmp/blogpilot-restore
```

로컬 fixture에서도 백업 DB가 migration된 BlogPilot DB여야 success event 기록을 시험할 수 있다. 빈 임의 SQLite 파일로 실행하면 백업 event schema가 없어 완료 마커가 생기지 않는 것이 정상이다.

## 상태 API

`/api/v1/monitoring/status`의 `backup` 객체는 운영 DB에 기록된 마지막 성공·실패 event, 시각, 파일 크기 및 integrity를 읽는다. 다음 04:30 KST 시간은 `BLOGPILOT_BACKUP_TIMER_ENABLED=1` 설정일 때 계산값으로 제공될 수 있지만 systemd를 직접 조회하지 않는다. 파일 경로, 체크섬, 키, 인증자료는 API에 반환하지 않는다.
