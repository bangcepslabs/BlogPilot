# Phase 12 완전 자동화 운영 검토 결과

검증일: 2026-12-23 (KST)

기준: v0.2.0 / `main` `d15a28ee8c63a7d26fc9a78a0d89b3f4d30aaa86`
작업 브랜치: `feature/phase-12-autonomous-operations`

## 정책 검토

### OpenAI Codex와 ChatGPT Plus

[Codex 비대화형 실행 문서](https://learn.chatgpt.com/docs/non-interactive-mode)는 `codex exec`를 스크립트, CI, 예약 작업에서 사용하는 방법과 저장된 CLI 인증 재사용을 설명한다. 예약 실행이 기술적으로 가능하다는 근거다. [ChatGPT 플랜의 Codex 안내](https://help.openai.com/en/articles/11369540-using-codex-with-your-chatgpt-plan)는 ChatGPT 계정 로그인 및 플랜별 사용량 제한을 설명하지만 개인 Plus 계정의 장기간 무인 예약 사용을 보장하지 않는다. [Codex Access Token 문서](https://developers.openai.com/zh-Hans/docs/enterprise/access-tokens)는 현재 Business/Enterprise 워크스페이스 대상이다. 이를 개인 Plus 지원 근거로 확대 해석하지 않는다.

따라서 기존 CLI 인증 실행 경로와 안전장치는 유지하되 예약 AI 생성은 기본 비활성화한다. 계정별 한도와 사용 가능 상태는 앱에서 확인할 수 없으므로 인증·사용량 오류 시 중단하고, 자동 재시도·유료 API fallback·크레딧 구매를 금지한다. 사용자가 제공한 계정 상태(Plus, 추가 크레딧 0, 자동 충전 OFF)는 이번 로컬 작업에서 계정 화면으로 독립 검증하지 않았다.

### Tistory 자동 공개 발행

[Tistory 운영정책](https://www.tistory.com/info/policy) 및 [이용약관](https://www.tistory.com/info/contract/20190725)을 확인했다. 게시물 및 서비스 제한의 일반 조항은 있으나 Playwright 브라우저 자동화에 의한 공개 발행을 명시적으로 허용한다는 근거를 확인하지 못했다. 금지라고 단정할 근거도 확인하지 못했으므로 허용 여부는 불명확하다. 라이브 자동 공개 발행은 비활성화하고 CAPTCHA·추가 인증·플랫폼 제한을 우회하지 않는다.

## 구현 결과

- 앱, system API, 모니터링 API 및 백업 메타데이터의 버전 출처를 `app.version.APP_VERSION`으로 통일하고 `0.2.0`을 표시한다.
- 예약 자동 소재 선택에 추천 점수 기본 하한 65를 적용한다. 기존 72시간 범위 및 중복 제외를 유지한다.
- 관리자 화면과 읽기 전용 상태 API에 scheduler `RUNNING`/`STOPPED`, 수집 예약 상태, 생성 예약 상태를 추가한다. scheduler가 중지되었을 때 다음 실행 시각을 예약된 것처럼 표시하지 않는다.
- 관리자 화면에서 생성 큐 승인과 게시글 편집 승인/관리자 원문 대조를 구분한다.
- 격리 Mock 통합 테스트에서 소재 선택, 예약 생성 작업, Mock 콘텐츠 생성, 자동 검증 결과, 관리자 승인 경계, loopback simulated publication을 확인한다.
- DB 스키마와 Alembic migration은 변경하지 않았다.

## 기본 설정과 안전 경계

- 소재 조회 범위 72시간, 추천 점수 하한 65.
- 기존 AI 생성 전체 일일 상한 2건, 동시 실행 1건 가드를 유지한다.
- 예약 AI 생성은 기본 비활성화한다. 자동 형식 검증은 관리자 팩트체크를 대체하지 않는다.
- 자동 공개 발행은 비활성화한다. Mock의 `SIMULATED_PUBLIC_PUBLISHED`는 실제 `PUBLISHED`와 분리한다.
- 이미지 생성, 유료 API fallback, 자동 결제 및 자동 재시도는 사용하지 않는다.

## 검증 결과

- Python 3.12 Debian 격리 컨테이너 전체 Pytest: **199 passed**.
- Git 파일 모드를 보존한 Linux 아카이브 기준 전체 Ruff(EXE002 포함): **통과**.
- `requirements.lock`, `requirements-publisher.lock` pip-audit: **취약점 0건**.
- Docker Compose 설정 검사: **통과**(테스트 시 `.env.example` 사용). Docker 이미지 빌드: **통과**.
- Trivy 이미지 취약점 검사(HIGH/CRITICAL): **0건**.
- Gitleaks 현재 소스 디렉터리 검사: **누출 0건**. 전체 Git 이력 검사는 아직 수행하지 않았다.
- 신규 Mock 통합 테스트는 Mock feed, 추천 및 중복 배제, 예약 job, Mock provider, 자동 검증, 관리자 승인/원문 대조 경계, loopback simulated publication 저장을 격리 DB에서 검증한다.
- 실제 Chromium fixture 입력, 서버 재부팅 복구, 운영 DB migration, 공개 URL 실서비스 검증은 이번 실행에서 하지 않았다.
- GitHub Actions는 브랜치 push 전이므로 **미실행**이다. 원격 feature 브랜치 반영에는 별도 승인이 필요하다.
- 실제 Codex 요청 0회, 실제 Tistory 로그인/저장/공개 발행 0회, NAS 및 운영 DB 변경 0회.

## 운영 적용 경계와 미검증 항목

이 변경은 격리 worktree에서만 수행했다. NAS 운영 경로, 운영 DB, systemd 및 Tistory 계정은 변경하지 않았다. 브랜치 반영과 CI 통과 후 별도 운영 승인 절차가 필요하다. 운영 반영 시 기존 백업/롤백 절차를 우선 적용하고 추천 점수 및 scheduler 상태를 확인하되, 예약 AI 생성과 자동 공개 발행은 켜지 않는다.

실제 ChatGPT Plus의 무인 예약 사용 범위, 잔여 사용량·과금 한도 감지, Tistory 자동 공개 발행의 정책 허용, NAS scheduler/worker 재시작 복구와 실제 공개 URL은 검증하지 않았다. 완전 무인 생성 및 공개 발행을 v0.3.0의 운영 기능으로 활성화할 근거는 확보되지 않았다. 소스와 격리 검증은 v0.3.0 준비 후보이며, 이 제한을 릴리스 문서와 운영 설정에 유지해야 한다.
