# Phase 9-7 최종 소스 안정화 및 운영 배포 준비

기준 커밋은 `9067e55`, 작업 브랜치는 `feature/phase-9-autonomous-pipeline`이다.

## Phase 9-1~9-6 검토와 반영

| 항목 | 결과 | 남은 검증 |
|---|---|---|
| Worker와 Publisher heartbeat 및 인증·사용량 상태 | 기존 freshness, AUTH_REQUIRED, LIMIT_REACHED 동작을 확인했다. | 실제 NAS에서 Worker 강제 종료와 인증 만료를 재현하지 않았다. |
| 반복 장애 자동 중지 | 같은 종류의 열린 ERROR/CRITICAL 이벤트가 30분 안에 5회 쌓이면 자동화를 일시 중지한다. | 장애 종류별 실제 운영 이벤트가 모두 기록되는지 NAS에서 확인하지 않았다. |
| 예약 실행 누락 감지 | 미구현이다. | scheduler 실행 예정 시각과 실제 실행 이력을 대조하는 감지기를 추가해야 한다. |
| 재시작 후 진행 중 작업 | 앱 시작 시 `HOST_CLI_RUNNING`을 `FAILED_NO_RETRY`, `PUBLISHING`을 `PUBLISH_UNCERTAIN`으로 전환한다. 예약된 AI 요청은 실패 처리해 재호출을 막는다. | 실제 서비스 재시작 및 운영 DB 상황은 확인하지 않았다. |
| 백업 상태 및 timer | 마지막 성공·실패 이벤트를 상태 API에 제공하며 timer 설정 시 다음 04:30 KST 시각을 계산한다. | systemd timer 자체의 설치·활성·다음 실행 시각을 조회하지 않는다. API 값은 환경 설정 기반이며 실제 timer 상태 증거가 아니다. |

별도 `PHASE_9_1_REPORT.md`는 저장소에서 찾지 못했다. 9-1부터 9-6 문서에 기록된 사항과 현재 코드의 상태를 대조했으며, 위 표에 미구현과 미검증을 구분했다.

## 통합 검증

격리 SQLite와 Mock feed, Mock 원문, Mock 생성 결과, fixture 에디터 HTML, Mock 공개 URL로 다음 흐름을 한 테스트에서 확인한다.

피드 수집 → 추천과 중복 검사 → Mock 생성 → DB 저장과 자동 검증 → 관리자 승인 및 원문 대조 상태 → Publisher 준비 및 큐 등록 → fixture 입력 → 공개 제목 검증 → 발행 이력 기록 → SQLite 백업과 복원 확인.

AI 모델, 실제 티스토리, 운영 DB 및 외부 공개 발행은 호출하지 않는다. 복구 테스트는 실행 중 AI와 Publisher 작업을 재시도하지 않는 상태로 정리하며, 백업 손상은 기존 Phase 9-6 복원 검증에서 다룬다.

## 운영 준비 및 제한

Ubuntu 업그레이드 체크리스트는 `UBUNTU_OPERATIONS.md`, 백업 및 복원 절차는 `BACKUP_RECOVERY.md`에 기록했다. 배포 전 백업, 기존 이미지·환경·인증 프로필 보존, 복제 DB 마이그레이션 검증, BlogPilot 전용 서비스 재시작, 앱 이전 및 롤백, timer 확인 순서를 포함한다. 이번 작업에서 실제 배포·복원·재부팅·timer 등록은 하지 않았다.

관리자 UI는 기존 Chromium 회귀 테스트를 포함해 자동 테스트했다. 이 단계의 실제 사용 브라우저 화면 검수와 NAS 운영 서비스 검수는 수행하지 않았다.

## 검증 결과

- Pytest: 184 passed.
- Ruff: 통과.
- `requirements.lock`, `requirements-publisher.lock` pip-audit: 알려진 취약점 없음.
- Gitleaks: 이력 55개 커밋, 누출 없음.
- Docker Compose 구성: 통과.
- Trivy 최종 이미지 아카이브: High/Critical 취약점 0건.
- GitHub Actions run `50755257454`: 전체 CI 통과(1분 53초).
- Actions가 Node.js 20 사용 중단 경고를 표시했으나 작업은 모두 통과했다.

실제 Codex 요청, 유료 API, 티스토리 발행 및 Ubuntu 배포는 0회다. PublicHub, Immich, HomePilot 및 운영 백업 자료는 변경하지 않았다.
