# Phase 9 자동화 기반 보고서

**기준 브랜치:** `feature/phase-8-2-tistory-playwright`
**기준 커밋:** `a234dfa`
**개발 기준일:** 2026-12-18

## 기존 기반과 이번 확장

기존 SQLite와 FastAPI/Jinja2 구조를 유지했다. Phase 9 요구 중 다음 기반은 기존 구현을 재사용한다.

- 관리자에서 KST 수집 시간을 설정하고, 수집 후 Python 추천 점수 계산 및 URL·제목 중복 제외를 실행한다. 수집 일정은 기본 비활성이다.
- Codex CLI는 공식 ChatGPT 로그인 경로를 쓰는 호스트 worker에 분리되어 있다. 하루 최대 2건, 동시 요청 1건, 개별 관리자 승인, timeout, 인증·한도 중지 및 실패 자동 재시도 금지를 적용한다.
- 생성 결과는 자동 검사 후 SQLite 검토 대기로 저장한다. 자동 형식 검사는 원문 대조 팩트체크를 대신하지 않으며 관리자 검토가 필요하다.
- 승인 및 관리자 원문 대조를 통과한 글만 Publisher 대기열에 넣는다. Publisher는 공식 에디터 입력 후 사용자가 확인하며 저장·공개 발행하지 않는다.
- 이번 변경에서 HomePilot 읽기 전용 상태 API에 Publisher heartbeat, 대기·불확실 작업 수, 확인된 게시 성공·실패 시각을 추가했다. 비밀값, 프롬프트, 경로, 내부 로그는 반환하지 않는다.
- 격리 DB 테스트에 `VACUUM INTO` 백업, integrity check, 파일 복원 및 게시글 재조회 검증을 추가한다.

## AI 사용과 게시 정책 경계

Codex CLI와 ChatGPT 사용량은 계정·요금제에 따라 포함 사용량과 크레딧 한도를 공유할 수 있으며, CLI 실행도 계정 사용량/과금 조건에 영향을 줄 수 있다. BlogPilot은 현재 계정의 잔여 사용량, 크레딧, 자동 충전 설정을 읽을 수 없다. OpenAI 공식 사용 안내는 Codex를 터미널 스크립트에서 사용하는 방식을 제공하지만, 이 프로젝트의 무인 게시글 생성을 해당 계정에서 사용할 수 있다는 사실을 확인해 주지는 않는다. 따라서 예약 AI 생성 설정은 계속 기본 비활성화·잠금 상태이며 자동 추가 결제나 API fallback은 없다.

Tistory 운영정책에는 공식 에디터의 브라우저 입력 자동화 허용 범위가 명시되어 있지 않다. Publisher는 관리자 승인 및 팩트체크 이후의 사람 감독형 에디터 입력에 한정한다. 자동 저장·공개 발행은 구현 또는 활성화하지 않았다. 정책 허용 여부를 확인하기 전에는 무인 발행을 완료로 취급하지 않는다.

참고: [OpenAI Codex 사용량 및 요금 안내](https://help.openai.com/en/articles/11369540-using-codex-with-your-chatgpt-plan), [OpenAI 비대화형 Codex 안내](https://developers.openai.com/codex/noninteractive/), [Tistory 운영정책](https://www.tistory.com/info/policy).

## 검증 범위 및 결과
로컬 검증(2026-12-18): Pytest 154 passed (Python 3.11 임시 가상환경), Ruff 통과, pip-audit에서 두 lock 파일 모두 알려진 취약점 0건, Docker Compose 설정 검사 통과, diff 공백 검사 통과. Python 3.12 Alpine 이미지의 Trivy 아카이브 검사는 High/Critical 0건이다. 커밋 `17b181d`의 GitHub Actions에서는 비밀 이력 검사, 의존성 감사, Ruff, Linux 스크립트 검사는 통과했으나 테스트 브라우저 2개가 runner의 비활성 user namespace로 실패했다. production Publisher는 Chromium sandbox를 유지하며, fixture HTML만 파싱하는 브라우저 회귀 테스트는 sandbox 비활성 실행으로 보완했다. 보완 커밋 CI는 아직 재실행 전이다. Gitleaks 이력 검사는 GitHub Actions에서 통과했다.


코드 테스트, Chromium 브라우저 폼 회귀, Ruff, pip-audit, Gitleaks, Trivy, Compose, CI 및 본격적인 NAS 검증 결과를 개발 완료 후 여기에 기록한다. 기준 핫픽스 `a234dfa`의 CI는 인증 상태 heartbeat가 반복된 횟수와 기존 테스트 기대가 달라 Pytest 138개 통과·1개 실패로 끝났다. 신규 테스트는 이 차이를 회귀 조건으로 고정한다.

NAS 재부팅 자동 시작, 실제 서비스 재시작, 운영 백업 복원, 계정별 Codex 허용 사용량, 실제 계정 사용량 감지, Tistory 정책상 Playwright 허용 범위, 실제 게시 저장 및 공개 발행은 이번 개발 환경에서 검증하지 않는다. 작업 중 실제 Codex 추론, Tistory 저장·게시, 운영 배포는 실행하지 않는다.
