# Phase 10 최종 운영 검증 및 릴리스 준비

기준 브랜치 `feature/phase-9-autonomous-pipeline`, 작업 기준 커밋 `570f422`이다. 이번 작업은 신규 기능 없이 운영 템플릿, 중지 동작 회귀 테스트, 운영 문서를 실제 NAS 결과에 맞춰 정리한다. NAS에는 접속하거나 추가 변경하지 않았다.

## 운영자 제공 NAS 검증 결과

운영자가 보고한 결과로 Docker 배포와 Alembic `0013_operational_events` 적용, SQLite online backup, SHA-256 및 완료 마커 생성, 격리 디렉터리 복원 검증, 매일 04:30 KST timer 활성화를 확인했다. Chromium을 root 관리 경로로 이전한 뒤 sandbox 실행을 확인했고 Codex Worker와 Publisher를 재가동했다. BlogPilot, PublicHub, Immich도 정상으로 보고됐다. 이 결과는 운영자 제공 증거이며 이번 개발 환경에서 독립 재현하지 않았다.

백업 서비스는 `blogpilot-backup` 계정, `/etc/blogpilot/backup.env`, `/mnt/backup/blogpilot/automated`, `WorkingDirectory=/var/lib/blogpilot-backup/work`로 운영한다. `PYTHONPATH=/opt/blogpilot`, `PYTHONDONTWRITEBYTECODE=1`, `ProtectSystem=strict`, `ProtectHome=true`를 유지한다. 별도 작업 디렉터리를 써 Pydantic이 repo `.env`를 읽다가 권한 오류를 내던 경로를 피하며 `.env` 읽기 권한은 주지 않는다. 계정은 Docker group/socket에 접근하지 않고 named volume 전체 chmod/chown도 하지 않는다. DB 백업은 평문이며 SHA-256은 암호화가 아니다.

Publisher 운영자는 Playwright `1.66.0`, Chromium `160.0.8195.19`, root 관리 브라우저 `/opt/blogpilot-browser`를 보고했다. 기존 persistent profile `/var/lib/blogpilot-publisher/chromium`은 유지한다. 브라우저 경로는 service에서 read-only이며, `kernel.apparmor_restrict_unprivileged_userns=1`, Chromium sandbox, renderer `NoNewPrivs=1` 및 `Seccomp=2`를 유지한다. AppArmor 예외는 root 관리 경로의 Chromium 및 Headless Shell 실행 파일에만 한정한다. `flags=(unconfined)` 예외는 enforcing confinement profile이 아니라 user namespace 실행 허용 예외다. 전역 완화, `--no-sandbox`, GPU 권한 확대는 하지 않는다.

## 소스 변경

- Backup systemd unit을 운영 작업 디렉터리, `PYTHONDONTWRITEBYTECODE=1`, 읽기 전용 runtime venv와 명시적 쓰기 경로로 맞췄다.
- Publisher systemd unit을 `/opt/blogpilot-browser` read-only 경로에 맞췄다.
- Xvfb wrapper가 systemd의 정상 SIGTERM을 성공 종료로 처리하고, worker의 독립적인 non-zero/143 종료는 실패로 유지하도록 했다.
- wrapper 종료 코드, systemd 경로/보호 설정과 백업 unit을 검사하는 회귀 테스트를 추가했다.
- 백업 복구 문서의 `verify_restore.py` 호출에 백업 파일과 완료 marker를 모두 전달하도록 유지했다.

## 검증

- Pytest: **190 passed** (Python 3.12 격리 Docker 컨테이너).
- Ruff: `app tests migrations scripts` 통과.
- `docker compose config --quiet`: 통과.
- `pip-audit`: runtime 및 Publisher 두 lockfile 모두 알려진 취약점 없음. 네트워크 차단 실행은 pip bootstrap 단계에서 실패했으며, 네트워크 허용 일회성 컨테이너에서 재실행해 두 검사 모두 통과했다.
- Gitleaks pinned scanner: 변경 포함 tracked source snapshot 1.13 MB 검사, 누출 없음. 이 Windows Docker bind 환경에서는 Git 메타데이터를 읽을 수 없어 로컬 이력 검사는 하지 않았다. push CI에서 이력 검사를 확인한다.
- 최종 Docker 이미지 Trivy pinned scanner: HIGH/CRITICAL 0건.
- Xvfb wrapper `bash -n` 및 앱/스크립트/테스트/migration `compileall`: 통과.
- `git diff --check`: 통과.

GitHub Actions CI [run 50957015508](https://github.com/bangcepslabs/BlogPilot/actions/runs/50957015508)이 `a4b8eae20e5bf56596153c43994eaa67320051fd`에서 2분 34초 만에 전체 통과했다. 이 run은 전체 Git 이력 Gitleaks, 두 pip-audit, Ruff, Pytest, Compose, Docker build와 Trivy를 포함한다. checkout/setup-python action의 Node.js 20 지원 종료 annotation이 있었지만 모든 step은 성공했다. systemd unit의 NAS 적용과 Chromium renderer 속성은 Windows 개발 checkout에서 다시 실행하지 않았다.

## 2026-12-22 13:11 KST 최종 NAS 상태 (운영자 제공)

운영자는 NAS `/opt/blogpilot`의 HEAD가 `db31061`이고 feature 원격과 일치하며 작업 트리가 clean이라고 보고했다. Publisher는 정상 종료 시 `ActiveState=inactive`, `Result=success`, `ExecMainStatus=0`이었고 재시작 뒤 active가 됐다. Codex Worker는 active이며 Worker, Publisher, Backup Timer는 모두 enabled 상태라고 보고됐다. Health 응답은 `{"status":"ok"}`이고 서비스/DB 정상, RSS 수집 콘텐츠 130건, AI 생성 성공 이력 2건·실패 0건, 대기/실행 AI 작업 0건, Publisher 대기/불확실 작업 0건이다. 다음 백업 시각은 2026-12-23 04:30 KST로 표시됐다. PublicHub와 Immich도 정상이다.

Publisher 인증 상태는 `AUTH_REQUIRED`, AI 작업 큐는 `paused`다. 외부 AI API, 예약 AI 생성, 자동 공개 발행은 비활성화 상태다. 이 수치는 전부 운영자 제공 값이며 이번 개발 세션에서 NAS API나 DB로 독립 검증하지 않았다. 다음 예약 시각이 표시된 것과 첫 timer 실행을 확인한 것은 구분한다.

## 미검증 및 제한

운영자가 별도 복원 검증을 보고했지만 첫 예약 04:30 실행은 아직 미검증이다. GPG 암호화 백업, 실제 NAS 재부팅 복구, 최종 Tistory 로그인 및 재시작 후 세션 유지, 실제 공개 발행, 무인 예약 AI, HomePilot, 인증된 monitoring API의 최종 운영 검증은 미검증이다. 자동 공개 발행 및 예약 AI 생성은 비활성화 상태를 유지한다. PublicHub, Immich 및 NAS는 이번 checkout에서 변경하지 않았다.

## NAS 후속 적용

수정한 systemd 템플릿 또는 문서만 실제 NAS에 추가 반영해야 한다면 저장소에서 최신 feature commit을 확인한 뒤, 먼저 unit diff와 파일 소유권을 검토하고 대상 BlogPilot unit만 설치한다. 전체 운영 절차와 안전 확인 명령은 [Ubuntu 운영 가이드](UBUNTU_OPERATIONS.md), 백업/복원 순서는 [백업 복구 가이드](BACKUP_RECOVERY.md)에 있다. 이 보고서 작성 과정에서는 적용 명령을 NAS에서 실행하지 않았다.
