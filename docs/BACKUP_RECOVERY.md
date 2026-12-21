# BlogPilot 백업 및 복구 운영 안내

## 백업 산출물

`scripts/backup_sqlite.py`는 파일 기반 SQLite에 연결해 SQLite Backup API로 DB를 일관되게 복사한다. 원본 DB에 WAL이 있어도 SQLite가 필요한 페이지를 온라인 백업한다. 백업 파일에 `PRAGMA integrity_check`를 수행한 뒤 테이블별 행 수, Alembic revision, SHA-256, 크기, UTC 생성 시각, Git SHA 및 앱 버전을 기록한다. 모든 검증 후 `.complete.json` 완료 마커를 쓴다. 중간 `.partial` 파일은 완료 백업으로 취급하지 않는다.

운영 설정 아카이브는 `BLOGPILOT_BACKUP_GPG_RECIPIENT`가 설정된 경우 GPG 공개키로 암호화한다. 개인 복호화 키는 BlogPilot 운영 호스트/백업 대상과 분리해 관리한다. `.env` 및 OAuth/Chromium 인증 프로필은 기본 입력 대상에서 제외한다. 민감한 환경 파일을 별도로 보관하려면 명시적으로 암호화 아카이브에 넣고 평문 임시본을 남기지 말아야 한다. GPG 실패 시 완료 마커가 생성되지 않는다.

기본 백업 경로는 `/mnt/backup/blogpilot/automated`다. 대상 파일시스템 마운트와 권한을 먼저 준비한다. 가용 공간 128 MiB 미만이면 중단한다. 서비스는 겹치지 않는 systemd oneshot이며 보존 파일 자동 삭제는 하지 않는다.

## 예약 실행

`deploy/systemd/blogpilot-backup.service`와 `.timer` 예시를 사용한다. Timer는 Asia/Seoul 매일 04:30, `Persistent=true`로 기록한다. systemd `User`와 `ReadWritePaths`는 운영 DB 위치와 백업 볼륨에 맞게 설정한다. `EnvironmentFile=/etc/blogpilot/backup.env`에는 `DATABASE_URL` 및 GPG 수신자만 두며 파일 권한을 제한한다. Codex 토큰이나 Publisher 프로필은 넣지 않는다. 예시 unit을 설치하거나 운영 DB에 적용하는 작업은 이 Phase에서 수행하지 않았다.

수동 격리 테스트:

```sh
DATABASE_URL=sqlite:////tmp/blogpilot-fixture.db \
  python scripts/backup_sqlite.py --output /tmp/blogpilot-backups
python scripts/verify_restore.py /tmp/blogpilot-backups/blogpilot-<stamp>.sqlite3 \
  /tmp/blogpilot-backups/blogpilot-<stamp>.complete.json --restore-dir /tmp/blogpilot-restore
```

복구 검증은 완료 마커, SHA-256, 복원 파일 integrity, 모든 기록 테이블 건수 및 Alembic revision을 확인한다. 불일치 시 복원 대상 파일을 제거한다. 실제 서비스 DB에 복원하거나 운영 앱을 바꾸는 작업은 별도 유지보수 절차로만 수행한다. 복구 후 서비스 기동은 예약 생성·Publisher 작업을 비활성화한 격리 Compose 구성으로 검증한다.

## 관제

`/api/v1/monitoring/status`의 `backup` 객체는 완료/실패 이벤트 기준 최신 상태, 성공/실패 시각, 백업 크기와 integrity, 다음 예약 시각 필드를 제공한다. 다음 실행 값은 이 빌드가 timer를 직접 조회하지 않으므로 현재 `null`이다. 파일 경로, 체크섬, 암호화 키 및 인증자료는 상태 API에 노출하지 않는다.

Timer status requires the administrator to set `BLOGPILOT_BACKUP_TIMER_ENABLED=1` in the app environment only after the systemd timer is installed and verified. The API then calculates the next 04:30 KST slot; it does not inspect systemd directly. A returned schedule is configuration-derived, not proof the timer is active.
