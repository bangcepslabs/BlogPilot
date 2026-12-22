# Phase 10 운영 배포 최종 마무리

기준 브랜치 `feature/phase-9-autonomous-pipeline`, 작업 시작 기준 `1c45e21`.

## 운영자가 제공한 환경 정보

운영 컨테이너 `blogpilot_app`, named volume `blogpilot_data`, 호스트 DB `/var/lib/docker/volumes/blogpilot_data/_data/blogpilot.db`, DB revision `0013_operational_events`, 컨테이너 UID/GID `999:102`, 서비스 포트 `127.0.0.1:8091`, Publisher `AUTH_REQUIRED`, Chromium revision `1259`, 백업 저장소 `/mnt/backup`의 여유 공간 1.6 TB를 운영자 제공 정보로 사용했다. NAS에서 독립 확인하거나 시스템/DB/권한/서비스를 변경하지 않았다.

## 백업 보완

- SQLite Backup API/WAL 온라인 백업, integrity, 테이블별 count, Alembic revision, SHA-256, 크기 및 marker를 유지한다.
- `/mnt/backup`이 mount인지 검사하고 backup destination이 해당 mount 안에 있는지 확인한다. destination 권한이 group/other에 열려 있으면 중단한다. backup DB, GPG archive 및 marker 파일은 `0600`으로 제한하며, timestamp는 microsecond UTC이고 기존 산출물 덮어쓰기를 거부한다.
- success/failure event는 환경에 구성한 `DATABASE_URL`과 원본 DB 경로가 일치하는 경우에만 동일 운영 DB에 기록한다. event write나 DB 일치 검사에 실패하면 완료 마커는 만들지 않는다.
- Git SHA는 root가 수행한 read-only `git rev-parse --verify HEAD` 값을 `BLOGPILOT_GIT_COMMIT`으로 주입한다. 백업 계정에는 Git 저장소 접근을 허용하지 않는다.
- systemd 예시는 `blogpilot-backup` 계정으로 동작하며 Docker group/socket 접근이 없다. ACL은 지정 `_data` 디렉터리 및 필요한 DB 측면에서만 설정한다. named volume 전체 chmod/chown과 자동 삭제는 없다.
- SQLite 백업은 암호화되지 않는다. SHA-256은 암호화를 대체하지 않는다. 인증정보와 Chromium/Codex 프로필은 백업에서 제외한다.

## Publisher 보안 준비

Systemd 예시의 `PLAYWRIGHT_BROWSERS_PATH`를 `/opt/blogpilot-runtime/pw-browsers`로 분리하고 read-only로 설정했다. 기존 로그인 프로필(`/var/lib/blogpilot-publisher/chromium`)은 변경하지 않는다. 사용자 전용 브라우저 경로에서 root 관리 실행 경로로 옮기는 설치, AppArmor 예외 경로 갱신, Chromium revision 갱신 및 renderer 확인 절차를 문서화했다. `kernel.apparmor_restrict_unprivileged_userns=1`, Chromium sandbox, `NoNewPrivs=1`, `Seccomp=2`를 유지하도록 안내한다. `--no-sandbox` 또는 전역 AppArmor 완화는 하지 않는다.

## 검증 및 미검증

- Pytest: 187 passed. mount 강제, Git SHA 형식, 동일 DB 이벤트 저장, 기존 백업/restore 및 전체 회귀를 포함한다.
- Ruff: 통과.
- 두 requirements lockfile pip-audit: 알려진 취약점 없음.
- Docker Compose 구성: 통과.
- Gitleaks: 이력 58개 commit scan, 누출 없음.
- 최종 앱 이미지 Trivy 검사: High/Critical 0건.
- GitHub Actions run `50943379309`: 전체 CI 통과(2분 3초).
- CI는 Node.js 20 지원 중단 경고를 출력했지만 모든 작업은 통과했다.
- NAS `systemd-analyze verify`, 실제 mount/ACL, 최초 운영 백업 및 격리 복원, timer 실행, Chromium/AppArmor 적용, sandbox renderer 상태는 이 Windows checkout에서 실행하지 않았다.

NAS 적용 순서와 안전한 복원 명령은 [BACKUP_RECOVERY.md](BACKUP_RECOVERY.md), 운영 업그레이드·Publisher/AppArmor 절차는 [UBUNTU_OPERATIONS.md](UBUNTU_OPERATIONS.md)다. 이는 적용 준비 문서이며 NAS 배포 완료를 뜻하지 않는다.

미검증: 첫 운영 backup/restore, timer의 실동작/다음 시각, 운영 DB 이벤트 권한, root-managed Chromium/AppArmor 프로파일 전환, 재부팅 복구, 실제 공개 발행, 무인 AI 생성, HomePilot 연동. 이번 단계에서 AI 추론·유료 API·실제 공개 발행·NAS 배포는 수행하지 않았다.
