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
2026-12-21 최종 검증: 로컬 Pytest 154 passed (Python 3.11 임시 가상환경), Ruff 통과, 두 lock 파일 pip-audit 0 vulnerabilities, Compose 설정 통과, Trivy High/Critical 0건이다. 최종 `c3e21b2`의 push CI [50700576348](https://github.com/bangcepslabs/BlogPilot/actions/runs/50700576348) 및 PR CI [50700582457](https://github.com/bangcepslabs/BlogPilot/actions/runs/50700582457)가 Python 3.12에서 모두 통과했다. 두 run에서 Pytest 154개, Gitleaks 이력 검사, 두 pip-audit, Ruff, Linux 스크립트, Compose, Docker build, Trivy 검사를 통과했다. 72시간 테스트는 현재 UTC에서 1시간 전 시각을 사용해 날짜 경계에 영향을 받지 않는다. fixture HTML 회귀 테스트만 sandbox 없이 실행하며 production Publisher는 sandbox를 유지한다.


코드 테스트와 Chromium 브라우저 폼 회귀, Ruff, pip-audit, Gitleaks, Trivy, Compose 및 GitHub Actions push/PR 결과는 위에 기록했다. Ubuntu NAS에서의 systemd/Xvfb 실기동, 재부팅 및 백업 복원은 이 작업에서 검증하지 않았다. 기존 핫픽스의 heartbeat 기대 불일치는 반복 heartbeat 회귀 테스트로 보완했다.

NAS 재부팅 자동 시작, 실제 서비스 재시작, 운영 백업 복원, 계정별 Codex 허용 사용량, 실제 계정 사용량 감지, Tistory 정책상 Playwright 허용 범위, 실제 게시 저장 및 공개 발행은 이번 개발 환경에서 검증하지 않는다. 작업 중 실제 Codex 추론, Tistory 저장·게시, 운영 배포는 실행하지 않는다.

## Phase 9-1 — 일정 기반 자동 대기열 (2026-12-21)

작업 브랜치는 `feature/phase-9-autonomous-pipeline`이며 기준은 Phase 8-3 문서 커밋 `e8cfbb2`다. 이번 구현은 기존 추천·중복 검사, `GenerationJob`, SQLite 예약 이력 및 Codex worker 안전 장치를 재사용한다.

- SQLite migration `0010_scheduled_generation`은 생성 시각, 별도 계정 지원 확인, 명시적 지원 확인 상태와 예약 실행 소재 ID를 추가한다. 기존 예약/게시 데이터를 보존한다.
- 관리자는 KST 기준 생성 시간을 최대 4개까지 설정할 수 있다. 예약 AI 생성과 계정 지원 확인 기본값은 모두 꺼져 있다. 실제 계정 사용량/요금제 확인 여부를 앱이 감지하지 못하므로 확인 전에는 스케줄을 켜지 않는다.
- 예약 슬롯마다 최근 72시간 소재의 기존 추천 점수를 계산하고, URL/제목 중복, 유사 제목, 기존 게시글·생성 작업 및 이전 예약 시도 소재를 제외한 뒤 점수가 가장 높은 하나를 선택한다.
- 선정한 소재 ID를 SQLite에 먼저 기록한다. 공식 출처 확인이나 큐 등록 중 실패·중단되어도 이후 슬롯에서 같은 소재를 다시 시도하지 않는다. 예약 실패 이유와 슬롯 결과는 `scheduled_runs`에 저장한다.
- 큐 등록은 기존 승인 대기열만 사용한다. 자동 예약은 계정 지원 확인, 예약 설정 및 승인 큐 활성화가 모두 필요하다. worker heartbeat/auth 상태가 오래됐거나 인증이 만료되면 등록을 건너뛰고, 일일 요청 한도 2건 또는 이미 대기/실행 중인 승인 작업이 있으면 중단한다. 실제 Codex 호출은 이 경로에서 직접 수행하지 않는다.
- Jinja 관리자 화면과 운영 상태 API는 생성 일정, 다음 실행, 예약 생성 활성화 및 작업 이력/실패 분류를 제공한다. 예약 AI 생성은 현재 개발 DB에서도 활성화하지 않았다.
- 격리 테스트의 MockProvider는 queue 연결부터 검토 대기 저장을 확인하기 위한 모의 실행만 한다. 이 검증 중 실제 Codex 호출은 0회다.

Phase 9-1 개발 검증: Python 3.12 Docker 기반 전체 Pytest **162 passed**, 브라우저 편집 화면 회귀 포함. Ruff 전체 검사 통과. Windows에서 만든 Docker 테스트 컨텍스트가 Linux 검사 시 파일 모드를 실행 가능으로 복사해 `EXE002` 오탐을 냈으므로 테스트 컨테이너 안에서 Python 소스의 실행 비트를 정상화한 뒤 전체 Ruff 검사를 실행했다. 두 lock 파일 pip-audit는 모두 취약점 0건, 배포 Docker 이미지의 Trivy High/Critical 취약점은 **0건**, Gitleaks는 44개 커밋 이력에서 누출 0건이다. GitHub Actions는 새 브랜치 push 승인 후 확인한다.

최초 Phase 9-1 push 커밋 `7f16d347e4d34101eec2aeb106d4d2505ae882ab`의 GitHub Actions [run 50708052653](https://github.com/bangcepslabs/BlogPilot/actions/runs/50708052653)이 성공했다. CI에서 Pytest 162개, Ruff, 양쪽 pip-audit, Gitleaks history scan, Linux worker syntax, Compose 설정, Docker build, Trivy High/Critical 0건을 확인했다. GitHub pinned checkout/setup-python actions가 Node.js 20 deprecation 안내를 남겼지만 run은 성공했다.

운영 NAS/DB 배포, 실제 Codex 추론, 사용량·과금 설정 조회, Tistory 입력/저장/공개 게시, PublicHub 및 Immich 변경은 수행하지 않았다. 계정 지원 범위가 확인될 때까지 예약 AI 스케줄은 비활성으로 유지한다.

\r\n
