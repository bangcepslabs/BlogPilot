# 독립 코드 감사 결함 수정 보고서

## 상태와 범위

- 대상 브랜치: `feature/unattended-operations`
- 감사 기준 커밋: `3814ab278125810c63209060b0c673d68a4a15cc`
- Work status: implementation pushed; final GitHub Actions run passed.
- 현재 정식 릴리스: v0.4.3
- 이 브랜치의 코드는 미릴리스 변경이다. 버전 번호와 태그를 v0.4.4로 올리지 않았다.
- 다른 worktree, 운영 NAS, PublicHub, Immich, 실제 Codex 호출 및 실제 Tistory 발행은 건드리지 않았다.

## 감사 항목별 수정

### 1. 자동 발행 설정 재검증 — 수정

`app/api/admin_routes.py`에서 큐 claim, 에디터 입력 직전, 최종 제출 직전에 승인 상태, 자동 검증 결과, 전역 중지, 관리자 발행 설정과 모드, 호스트 `AUTO_PUBLISH`, 일일 상한 및 중복 상태를 다시 검사한다. claim과 설정 변경은 SQLite 제어 행 갱신으로 직렬화한다. 최종 제출 의도를 저장한 뒤 설정이 바뀌어도 이미 전달됐을 수 있는 클릭을 취소했다고 가정하지 않는다. 그 이후 결과가 사라지면 불확실 상태로 남긴다.

회귀 테스트는 대기 중 설정 해제, 에디터 이후 설정 해제, 제출 의도 뒤 설정 변경 거부, 두 번째 동시 claim 차단을 확인한다.

### 2. Publisher 장애 복구 — 수정

`scripts/run_tistory_publisher.py`는 watch 작업의 예외를 프로세스 바깥으로 전달해 systemd `Restart=on-failure`가 동작하게 한다. 이 재시작은 작업 재시도가 아니다. 완료 API 오류나 프로세스 중단으로 남은 작업은 다시 제출하지 않는다. 작업 중에도 Publisher heartbeat를 갱신한다.

`app/services/recovery.py`는 Article, PublicationLog, 연관 ScheduledRun을 한 세션 트랜잭션에서 `PUBLISH_UNCERTAIN`으로 정리하고 완료 시각과 실패 사유를 기록한다. 최신 RUNNING heartbeat가 180초 이내면 살아 있는 worker의 작업을 회수하지 않는다. 반복 회수는 idempotent하도록 검사한다. 스케줄러 recovery interval도 연결했다.

회귀 테스트는 예외의 nonzero 종료 전파, heartbeat 만료 및 유효 heartbeat, 반복 recovery, Article/로그/예약 이력 일관성을 확인한다.

### 3. 자동 팩트체크 — 강화 및 명시적 한계

`app/services/research/auto_approval.py`는 최종 원고를 문장, 목록, 표 행, 코드 블록으로 나눠 구조화된 검증 claim에 대응시키고, 대응되지 않은 단위가 하나라도 있으면 자동 승인을 차단한다. `app/services/research/generation.py`의 출력 스키마와 prompt는 원고 문장 전체와 정확히 같은 `body_sentence`를 요구한다. 기존 claim JSON에 새 필드가 없어도 재검증은 오류 없이 진행하되 원고 전체 연결이 증명되지 않으면 REVIEW_PENDING에 남는다.

이 검사는 규칙과 식별자 및 원문 발췌 문자열을 이용하는 보수적 검사다. 번역의 의미적 함의나 원고의 모든 사실 주장을 완전하게 증명하지 못한다. 자동 검증은 관리자 원문 대조가 아니며 `fact_checked_at`을 설정하지 않는다. 추가 AI 호출은 하지 않는다. 빠진 근거, 인과·조건·부정 표현의 범위가 불명확한 글은 자동 승인할 수 없다.

회귀 테스트는 원고에서 제출된 claim을 일부러 누락하는 경우, 오래된 JSON 형식, 사실 claim과 인용의 차이, 다국어 claim 처리를 확인한다. 미지원 의미 판정은 fail-closed 검토 대기로 처리한다.

### 4. 상태 복구 일관성 — 수정

`app/services/recovery.py`의 publisher recovery에서 Article, 마지막 PUBLISHING PublicationLog 및 해당 article ID를 담은 publication ScheduledRun을 함께 수정한다. 모든 상태와 `finished_at`은 같은 DB commit으로 저장한다. 유효 heartbeat는 회수하지 않으며, 재실행해도 이미 불확실한 항목을 다시 완료하거나 발행하지 않는다.

### 5. 임시저장 후속 발행 — 수정

`app/models/article.py` 및 신규 `publisher_draft_identity_20261230` migration에 식별자 필드 `publisher_draft_id`를 추가했다. `scripts/tistory_playwright.py`는 HTTPS 허용 블로그의 글쓰기 URL에서 보이는 숫자 ID만 추출하고, 후속 작업은 그 ID가 포함된 URL을 연다. ID가 없는 `DRAFT_SAVED` 글은 새 초안을 만들지 않고 자동 대상에서 제외한다. 잘못된 host/ID는 거부한다. claim 및 completion이 Article 상태와 PublicationLog를 연결한다.

실제 Tistory가 저장 뒤 동일한 URL query ID를 노출하고 그 ID로 초안을 재개시키는지는 검증하지 않았다. 이 부분은 실제 계정과 UI에서 확인해야 한다.

### 6. 자동 배포/자동 발행 충돌 — 수정 및 격리 검증

`scripts/deploy_release.sh`는 배포 전 host `AUTO_PUBLISH`, 관리자 자동 발행 활성 상태와 모드를 저장하고, 자동화를 일시 중지한 뒤 작업 drain, backup/restore verification, 앱 교체, health 및 유료 API·credit·이미지 금지 조건을 검사한다. 안전 검사 통과 후 기존 설정을 복구한다. 실패 시 DB를 자동 덮어쓰지 않는다. schema revision이 달라졌으면 이전 DB를 되돌려 쓰지 않고 중지 상태를 유지한다.

`scripts/deploy_runtime_control.py`는 구버전 DB에 자동 발행 컬럼이 없는 경우 `false`/`MANUAL` 안전 기본값을 읽도록 했다. 자동 발행 모드가 설정된 신규 schema에서는 실제 DB 설정을 읽어 배포 전후 동일성 검사에 사용한다.

`scripts/verify_disposable_deployment.sh`는 WSL2 Ubuntu에서 disposable Docker app, SQLite volume, systemd oneshot/deployment units로 실행했다. `AUTO_PUBLISH=true`, 관리자 설정 활성, `AUTO_PRIVATE` 조건의 정상 배포를 확인했고 백업 실패, Docker build 실패, health-check 실패 각각에서 이전 이미지/코드, DB, 자동 발행 설정, worker/publisher active 상태가 유지 또는 복구됨을 확인했다. DB 복원은 별도 위치에서 checksum/integrity/count 검사를 했고 운영 DB를 덮어쓰지 않았다.

운영 NAS는 접속하지 않았다. worker/publisher systemd 서비스는 격리 검증 스크립트의 sleep service shim이며, 실제 NAS unit의 재부팅·권한·인증 복구까지 검증한 것은 아니다.

### 7. 버전 및 문서 — 정리

README, Roadmap, 인수인계, Ubuntu 운영 가이드 및 자동화 보고서에 최신 정식 버전 v0.4.3과 미릴리스 branch work를 구분했다. 신규 migration과 실제 Tistory/NAS 미검증 범위를 명시했다. 앱과 package 버전은 릴리스하지 않은 코드를 정식 릴리스처럼 표시하지 않도록 v0.4.3 그대로 둔다.

## Migration 및 호환성

- 새 revision: `publisher_draft_identity_20261230`
- parent: `auto_publish_ui_20261230`
- 기존 0013 시작 DB를 disposable SQLite에서 upgrade했고, head → 0013 downgrade → head 재적용을 확인했다.
- 신규 migration은 nullable 문자열 컬럼 하나만 추가한다. 기존 데이터 변환은 하지 않는다.
- 운영 DB에는 적용하지 않았다.
- Phase 11 worktree는 읽거나 수정하지 않았다.

## 검증 결과

- Pytest: **316 passed**, 0 skipped (Playwright Chromium이 포함된 테스트 컨테이너)
- Ruff 0.17.7: `app tests migrations scripts` 전체, Linux ext4 clone에서 EXE002 포함 통과
- shell 구문: 배포 스크립트 및 verifier `bash -n` 통과
- Alembic: 0013 → head, downgrade 0013, head 재업그레이드 성공
- Docker Compose: 예제 환경으로 config 검증 통과
- Docker image: 수정 소스 빌드 성공
- Gitleaks: 현재 checkout의 Git history 94 commits 검사, leak 없음
- Trivy 0.77.0: 최종 image archive 검사, HIGH/CRITICAL 0건
- pip-audit: GitHub Actions passed for both requirements.lock and requirements-publisher.lock.
- GitHub Actions: success; https://github.com/bangcepslabs/BlogPilot/actions/runs/52717820739 (Gitleaks, both pip-audit lockfiles, Ruff, Linux worker entrypoint, Pytest, Compose, Docker build, and Trivy).
- 실제 Tistory UI/인증 및 공개 발행: 미검증

## 제한과 남은 검증

- 자동 사실검사는 의미적 함의와 사실 주장 누락을 완전 증명하지 않는다. 불확실 시 관리자 검토로 남긴다.
- Tistory의 현재 DOM, draft ID 재개, 공개/비공개 최종 UI 흐름은 fixture 테스트만 통과했다.
- 실제 Kakao/Tistory 인증, CAPTCHA 상황, 게시 결과 URL 확인은 수행하지 않았다.
- 실제 NAS migration, service account ACL, Chromium profile, systemd 재부팅 복구는 확인하지 않았다.
- 실제 Codex 생성 호출과 실제 publication은 0회다.
- WSL2 격리 배포는 실제 Docker/systemd 배포 로직과 rollback을 시험했으나, 운영 NAS의 설정/서비스 계정과 동일한 환경이 아니다.
