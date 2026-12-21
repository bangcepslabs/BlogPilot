# Phase 9-3 Publisher 파이프라인 연결

기준 `b891a7e`, 브랜치 `feature/phase-9-autonomous-pipeline`.

## 구현 내용

- `0011_publisher_pipeline`은 Publisher 자동 대기열과 전역 자동화 중지 설정을 기본 false로 추가한다.
- 관리자 파이프라인 API는 최근 게시글의 검토, 사실 확인, Publisher 입력, 불확실 및 발행 상태를 표시한다. 관리자 제어 API는 자동 Publisher 연결과 전역 중지를 각각 켜고 끈다.
- 자동 연결은 게시글이 승인되고 관리자가 원문 대조를 표시했으며 자동 검증 실패가 없고 삭제/기존 Publisher 상태가 없을 때만 설정 활성 상태에서 시도한다. AI 생성 예약, 실제 발행 보호와 별도로 유지한다.
- 공개 발행, AI 호출, 운영 서버 배포는 하지 않았다.

## 검증 및 남은 범위

- 신규 Mock 테스트에서 설정 기본 비활성, 중지/재개 API, 검토 및 불확실 상태 표시를 확인했다. 기존 전체 회귀를 포함해 Pytest **173 passed**, Ruff 및 Compose 설정 검증이 통과했다.
- `pip-audit` 두 lock 파일에서 취약점이 없었고, Phase 9-3 최종 이미지 Trivy 검사에서 High/Critical 0건이었다. Push CI 결과를 아래에서 확인 후 기록한다.
- 운영 DB migration, 실제 Playwright 브라우저 입력, 로그인 만료 및 unsaved editor 연속 작업은 이번 개발 머신에서 실행하지 않았다. 기존 Worker claim 안전장치가 단일 claim과 불확실 자동 재시도 차단을 담당한다.

실제 Playwright fixture 기반 입력 테스트는 기존 Publisher 테스트를 회귀 실행했으며, 이 단계에서 추가한 신규 테스트는 Mock API 및 SQLite fixture다. 전체 단계 타이밍 이력과 외부 편집기의 로그인 상태는 기존 publication logs 및 worker heartbeat로 표시하고 상세 원문 단계 추적을 추가하지 않았다.

## GitHub Actions

Commit `bc7401ecebb621fbd70e817803b66d6026bb1bc0`를 feature 브랜치에 push했다. Actions run [50729433801](https://github.com/bangcepslabs/BlogPilot/actions/runs/50729433801)이 Gitleaks, 두 pip-audit, Ruff, Linux worker entrypoint, Pytest, Compose, Docker build 및 Trivy 검사를 통과했다. Checkout/setup-python의 Node.js 20 deprecation 안내만 표시됐다. main 병합과 운영 배포는 하지 않았다.
