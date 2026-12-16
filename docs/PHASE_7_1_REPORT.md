# BlogPilot Phase 7-1 보고서 — Ubuntu 무인 운영 기반

## 작업 기준

- 시작 브랜치 / 커밋: `feature/phase-5-automation` / `929163754f3cd893c300fa3608b0d0f46f47d246`
- 작업 브랜치: `feature/phase-7-autonomous-worker`
- 기존 운영 Ubuntu 서비스는 사용자 제공 결과만 참고했다. 이번 작업에서는 서버, 운영 SQLite, Docker volume, PublicHub를 읽거나 변경하지 않았다.

## 구현 내용

- `0006_approved_worker_queue` migration은 생성 요청별 queue 승인, 전체 queue worker enable 상태, heartbeat queue 상태를 추가하며 모두 안전한 기본값으로 비활성화한다.
- 관리자 `/operations`에서 worker queue를 중지·재개하고, 대기 생성 요청을 하나씩 승인 또는 승인 취소하며, 최근 생성 이력과 worker 상태·마지막 heartbeat·일일 한도를 확인한다. 자동 처리에는 global enable과 요청별 승인이 모두 필요하다. 예약 AI 생성은 계속 잠금 상태다.
- Linux host worker는 `--watch` 모드에서 localhost API를 확인하며 승인된 요청만 claim한다. 요청은 KST 일일 한도 및 동시 1건 claim 보호를 적용하고, 중복/불명확 실행은 재시도하지 않는다. worker 오류, 인증 오류, 한도 도달 시 중단하며 stdout/stderr와 토큰을 로그에 남기지 않는다.
- Host worker용 one-shot 및 queue watcher systemd 예제는 `/opt/blogpilot-runtime/venv/bin/python`을 사용하고 `Restart=no`로 둔다. 장기 실행 queue watcher는 시작 시 자동으로 활성화되지 않는다.
- 상태 API에 queue enable, worker 마지막 확인 시간, 대기·실행·성공·실패 수, 생성 성공/실패 시각을 추가했다. 기존 필드는 유지하고 인증정보·prompt·내부 로그는 반환하지 않는다. `last_success_at`은 소재 수집 성공과 생성 성공 중 최신 시각을 나타낸다.
- 관리자 암호 생성기의 최솟값을 요청대로 8자로 조정했다. 로컬 loopback 제한과 로그인 rate limit을 유지하고, 14자 이상 고유 비밀번호 사용을 문서에서 권고한다.
- SQLite `VACUUM INTO` 백업을 영속 volume 안에서 생성하고 `docker cp`로 영속 호스트 경로에 직접 추출하는 절차를 문서화했다. 컨테이너 `/tmp`는 tmpfs이므로 백업 staging 경로로 쓰지 않는다.

## 검증 결과

- 전체 Pytest: **95 passed** (Python 3.12 컨테이너, network none)
- 신규 테스트: 승인된 mock queue 생성 및 DB 저장, global pause/resume, unapproved claim 차단, worker token 인증, 중복/동시 claim 차단, timeout no-retry, stale heartbeat, 상태 API 성공 시각, 8자 관리자 암호, systemd 실행 설정
- Ruff: `app tests migrations` 및 `scripts` 통과. 격리 복사본이 모든 파일에 실행 비트를 부여하므로 해당 환경에서는 `EXE002`만 제외했다. CI checkout에서 파일 모드는 일반 Python 파일 기준으로 검증한다.
- Python 컴파일, Linux worker `bash -n`, `docker compose config --quiet` 통과
- 최종 Docker 이미지 빌드 성공. pinned Trivy로 이미지 아카이브 검사 시 Alpine OS 및 Python package 취약점 0건, High/Critical 0건.
- Migration 테스트에서 기존 게시글·소재·생성 요청 보존 및 신규 queue default-off 확인
- MockProvider 외 실제 AI 요청: **0회**. Codex 로그인 상태를 읽거나 actual provider를 호출하지 않았다.
- Local Ubuntu, worker systemd, 실제 브라우저, 실제 수집 예약, DB restore, server reboot는 미검증.
- GitHub Actions에서 pip-audit, Gitleaks history scan, Ruff, pytest, Docker Compose, 이미지 빌드 및 Trivy가 모두 통과했다. 로컬 Docker Desktop이 `G:` 경로 bind mount를 허용하지 않아 로컬 Gitleaks history scan은 실행하지 않았고 CI의 pinned scanner가 이력을 검사했다.

## 안전 상태

- 실제 Codex 자동 queue processing: 기본 비활성화
- 예약 AI 생성: 비활성화
- 자동 크레딧 구매/API fallback/Tistory 게시: 없음
- 운영 서버 자동 배포 및 DB migration: 수행하지 않음
- PublicHub/Immich: 변경하지 않음

## Git 및 CI

구현 커밋 `6af959e8f6593a4ef05a94ea249de5764f088052`를 `feature/phase-7-autonomous-worker`에 push했다. [GitHub Actions run 49817249466](https://github.com/bangcepslabs/BlogPilot/actions/runs/49817249466)은 모든 단계가 통과했다. pinned checkout/setup-python action에 Node.js 20 지원 종료 안내(annotation)가 있었지만 실행 실패는 없었다. PR 생성, `main` 병합, 운영 배포는 하지 않았다. 최종 검증 문서도 후속 커밋으로 같은 브랜치에 push한다.

## 문서

- [Phase 6 운영 환경 검증 기록](PHASE_6_REPORT.md)
- [Ubuntu 운영 가이드](UBUNTU_OPERATIONS.md)
- [Roadmap](ROADMAP.md)
- [개발 핸드오프](DEVELOPMENT_HANDOFF.md)
