# Phase 9-6 자동 백업 및 복원 체계

기준 `62057de`, 브랜치 `feature/phase-9-autonomous-pipeline`.

## 구현

- `scripts/backup_sqlite.py`는 SQLite Online Backup API로 WAL 동작 중인 DB를 백업하고 백업본 integrity, 테이블 row 수, Alembic version, SHA-256 및 크기를 검사한다. Git SHA/app 버전도 메타데이터에 기록하고 완료된 검증 뒤 marker를 쓴다.
- 운영 설정 아카이브는 GPG 공개키 수신자를 명시했을 때만 생성한다. Codex OAuth 및 브라우저 프로필은 제외한다. 실패는 `BACKUP_FAILED` 운영 이벤트로 저장한다. 자동 보존 삭제는 없다.
- systemd service/timer 예제는 `/mnt/backup/blogpilot/automated`, daily 04:30 Asia/Seoul로 구성했다. 운영 서버에 설치하지 않았다.
- `scripts/verify_restore.py`는 marker/checksum/복원 integrity/count/revision을 격리 DB에서 검증하고 불일치 파일을 거부한다.
- 관제 API `backup` 정보는 이벤트 기반 상태/시각/크기/integrity를 포함한다. Timer 실행시각은 timer API와 연결되지 않아 `next_scheduled_at=null`이다.

## 검증

여기에 Pytest/Ruff/audit/Gitleaks/Trivy/CI 결과를 최종 확인 후 기록한다. 기존 운영 DB, 백업 볼륨과 systemd timer는 변경하지 않았다. 실제 GPG 키 및 암호화 아카이브 실기동, 대용량/디스크 부족, 실제 앱 기동 복구, 운영 timer 및 재부팅은 미검증이다.

## 검증 결과

격리 SQLite/WAL fixture 백업·복원 및 손상 checksum/누락 marker 차단을 포함해 Pytest **180 passed**. Ruff, Compose 설정 검증 통과. `pip-audit` 두 lock 파일 취약점 없음. 실제 운영 DB·WAL 백업이나 앱 기동, GPG 암호화 실행, 디스크 부족, systemd timer는 수행하지 않았다. 실행 중 앱의 완전한 시스템 기동 복원과 예약 백업 next time은 아직 검증/연동 대상이다.

Security checks: Gitleaks scanned 53 commits with no leaks. Trivy scanned the final production image archive with 0 High/Critical findings. Checks cover local source/image and isolated SQLite fixture only.

GitHub Actions run [50749497244](https://github.com/bangcepslabs/BlogPilot/actions/runs/50749497244) passed the complete push workflow: Gitleaks, both pip-audit lock files, Ruff, Linux worker entrypoint, Pytest, Compose, Docker build and Trivy. Existing pinned-action Node.js deprecation annotation only. Feature commit `28d50fe879ecaebb8481e77eaf8205c2b55dfcd5` is pushed; no deployment or main merge.
