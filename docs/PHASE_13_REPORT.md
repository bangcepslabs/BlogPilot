# Phase 13 — 자동화 통합 개선 보고서

## v0.4.0 릴리스 후보 갱신

- 앱/API/UI와 Python project version을 `0.4.0`으로 맞췄다. PR/CI 검증 전 상태이므로 릴리스 완료를 뜻하지 않는다.
- 기존 동작을 재사용한 실제 코드: 예약 소재 선택과 중복 방지, 승인 큐/Worker 연결, 지속 stop state, 운영 상태 표시 및 Publisher queue/global pause 설정.
- Mock으로 검증한 흐름: 예약 작업 → 생성 요청 → Mock Worker → 원고 저장 → 자동 검증 → 자동 승인 → 관리자 확인용 Publisher queue.
- 운영 미검증: 실제 Codex 실행, 무인 구독 사용 적합성, 실제 Tistory 입력/공개 발행, NAS 적용. 라이브 공개 발행은 비활성이다.
- 자동 승인 toggle의 DB 영속화는 아직 구현하지 않았다. `AUTO_APPROVAL_ENABLED` 환경변수 값만 UI에서 읽기 전용으로 표시하며, 기존 Phase 11의 미커밋 0014를 건드리지 않았다.

## v0.4.0 로컬 검증

- Python 3.12 Linux 컨테이너에서 전체 Pytest: **223 passed** (Playwright Chromium 포함).
- Ruff 전체 규칙 검사 통과 (Linux 복사본에서 Git 파일 모드에 맞춰 실행).
- `alembic heads`: `0013_operational_events (head)`. 신규 migration 없음.
- `pip-audit`: `requirements.lock`, `requirements-publisher.lock` 모두 취약점 없음.
- Gitleaks 현재 소스 검사: 발견 없음.
- `docker compose config --quiet` 통과 (`.env.example`을 임시 `.env`로 사용 후 제거).
- Docker 이미지 `blogpilot:phase13-v040-validation` 빌드 통과; Trivy HIGH/CRITICAL 발견 0건.
- 실제 Codex 호출, Tistory 입력/게시, NAS 반영은 수행하지 않았다. 이 브랜치는 PR/CI 전 릴리스 후보 상태다.

## 구현

- 기존 예약 소재 선택, 생성 요청 등록, 승인 큐 및 host `--watch` Worker를 재사용했다.
- 예약 작업은 적격 후보가 없을 때 `SKIPPED_NO_CANDIDATE`로 종료한다. 생성 요청, Worker claim 및 AI 호출이 발생하지 않는 테스트를 추가했다.
- 동일 소재의 이전 생성 요청은 terminal failure를 포함한 모든 상태에서 다시 등록하지 않도록 요청 API를 강화했다. isolated test에서 생성 요청 #4 (`FAILED_NO_RETRY`) 중복을 409로 차단했다.
- Worker queue status API가 저장된 queue state를 반환한다. watch Worker는 `LIMIT_REACHED`, `PAUSED`, `AUTH_REQUIRED`에서 새 작업을 가져오지 않는다.
- Worker가 Codex usage limit, 인증 실패, 네트워크/미분류 실패를 각각 영속 stop state로 보고한다. process restart heartbeat가 저장된 stop state를 `IDLE`로 초기화하지 않는다. 실패한 요청은 `FAILED_NO_RETRY`로 남는다.
- 운영 API와 대시보드에 실제 일정, Worker/queue, 자동 승인 env 값, Publisher queue, 전체 중지 및 공개 발행 상태를 표시한다. Publisher queue와 전체 중지는 `/operations` UI/API에서 저장한다.
- 수동 one-shot 안내를 실제 host `--watch` 동작과 승인/인증/한도 gate를 설명하는 문구로 바꿨다.
- 예약 슬롯→요청 등록→Mock Worker→원고 저장→자동 검증→자동 승인→attended Publisher queue를 격리 통합 테스트로 검증했다.

## 운영 기본값과 제한

- 예약 AI 생성, AI queue, 자동 승인, Publisher queue, 자동 공개 발행의 기본값은 비활성이다.
- 자동 승인은 현재 `AUTO_APPROVAL_ENABLED` 환경변수로만 설정한다. migration을 추가하지 않아 관리자 UI에서 이 값 자체를 영속 변경하지 않는다. 대시보드는 실제 환경변수 값을 읽기 전용으로 보여준다.
- 자동 승인 결과는 `fact_checked_at`을 설정하지 않는다. 원문 evidence에 포함된 명시적 주장만 검사하며, 주장 목록의 완전성을 증명하지 못한다. 자동 검증은 사람의 팩트체크가 아니다.
- Publisher queue는 attended editor input만 수행한다. 라이브 공개 발행은 계속 비활성이고 실제 발행 URL 기록 흐름을 변경하지 않았다.
- 기존 한도: KST 하루 예약 생성 1건, 전체 생성 2건, 동시 Codex 실행 1건. 사용 한도 도달, 인증 만료, 검증 실패 및 불확실 오류는 중지하고 자동 재시도하지 않는다.
- 실제 운영 생성 요청 #4 또는 운영 DB는 열람하지 않았다. request id 4 동작은 별도 SQLite fixture에서 검증했다.

## 검증

- 대상 테스트: 신규 자동화 통합 및 중복/stop state 회귀를 포함해 전체 pytest **223 passed**.
- Playwright 관리자 브라우저 회귀: 전체 pytest에 포함해 통과 (CI와 같이 Debian Linux에 Playwright dependencies와 Chromium 설치 후 실행).
- Ruff: 전체 파일/규칙 검사 통과. Windows bind mount mode 대신 Git index mode를 보존한 clean Linux checkout에서 실행했다.
- 실제 Codex 호출 0회, 실제 티스토리 입력/발행 0회, NAS 배포 0회.
- migration 생성 없음; 기존 0013 운영 DB schema와 호환 변경은 기존 컬럼/테이블만 사용한다.

## 미완료 및 후속 항목

- DB 영속 자동 승인 toggle 및 UI 편집: migration 필요. Phase 11의 미커밋 0014와 충돌하지 않도록 별도 조정 후 migration을 설계해야 한다.
- 자동화 기능의 실제 운영 가동, Codex 구독 무인 사용 적합성, 실제 티스토리 로그인 유지, 공개 발행 정책과 발행 결과 검증은 수행하지 않았다.
- 이 변경은 로컬 feature branch에만 있으며 push와 운영 배포는 하지 않았다.



## 추가 보안 및 이미지 검사

- requirements.lock, requirements-publisher.lock: pip-audit 취약점 0건.
- Gitleaks: 현재 worktree 소스 4.87 MB 검사에서 발견 0건, 실제 Git repository에서 67개 commit history 검사에서 발견 0건. worktree의 .git 포인터가 Windows 절대 경로라 직접 mount scan은 불가능해 실제 .git 디렉터리가 있는 BlogPilot repository를 history scan에 사용했다.
- Docker Compose: 예제 환경 설정 복사본을 임시로 사용해 config 검증 통과. 임시 .env는 제거했다.
- Docker image: blogpilot:phase13-validation 빌드 성공. Trivy image archive 검사에서 HIGH/CRITICAL 0건.
- Linux worker entrypoint Bash 문법 회귀 테스트 통과. Playwright 브라우저 검증은 로컬 Mock UI/관리 화면 tests로 한정했다.


## v0.4.1 patch — feed collection and candidate selection

### Changes

- Expanded approved official RSS/Atom catalog from 7 to 27 definitions. New sources: AWS News, Security, DevOps, Database, Architecture; Google Cloud and Google Cloud Security; Kubernetes and Kubernetes CVE; CNCF; Cloudflare; GitLab; Go; Grafana; Elastic; Microsoft Azure and DevBlogs; MongoDB; Databricks; GitHub Changelog.
- Source definitions retain exact HTTPS feed URLs and approved host allowlists. The collector validates redirect host, HTTP status, XML-like content type, payload size, XML root, article HTTPS URL/host and publication date. Items with invalid URLs or absent/unparseable publication dates are skipped rather than assigned collection time.
- Existing URL-based feed seeding is idempotent and leaves an existing source's enabled/category settings unchanged.
- The collector now chooses up to seven due sources with the oldest/null last_checked_at first. This prevents newly added sources from being permanently starved behind the original first seven. The existing five-minute cooldown remains.
- Candidate selection keeps the score threshold at 65, prefers eligible publication dates within 72 hours, then falls back to 168 hours only if the 72-hour pool is empty. It excludes all existing generation requests and scheduled claims, suspected duplicates and low scores. Publication age is carried to the generation prompt, which must not portray a source older than 72 hours as breaking or newly published.
- Search, age, existing-request, suspected-duplicate, score and final-eligible counts are stored in scheduled-run JSON. The admin operations page shows each feed's latest status, added/duplicate/invalid counts, time and URL, plus the detailed no-candidate reason.
- Version is 0.4.1. No migration or new dependency was added.

### Live isolated feed verification (2026-12-28)

All 27 catalog sources completed through the actual collector with 0 HTTP/parse failures. The temporary empty SQLite database received 416 items in the first complete rotation. The 20 added feeds contributed 324 items. Four feed entries were skipped for invalid/missing publication date or URL; 12 cross-feed overlaps were deduplicated. A later seven-source sample added 0 and counted 102 existing URLs as duplicates. This ran against a temporary container DB only; it did not touch NAS or application data.

The 27 successful feed names were: Microsoft Security, KISA 보호나라, GitHub Blog, Docker Blog, Ubuntu Blog, OpenAI News, Python Insider, AWS News Blog, AWS Security Blog, AWS DevOps Blog, AWS Database Blog, AWS Architecture Blog, Google Cloud Blog, Google Cloud Security, Kubernetes Blog, Kubernetes CVE Feed, CNCF Blog, Cloudflare Blog, GitLab Blog, Go Blog, Grafana Blog, Elastic Blog, Microsoft Azure Blog, Microsoft DevBlogs, MongoDB Blog, Databricks Blog, GitHub Changelog.

### Selection and safety result

On the isolated 416-item corpus, the live selector found no eligible candidate at score 65: searched 416; excluded outside 168 hours 346; suspected duplicates 2; below score 65 68; eligible 0. There were no prior requests in this empty DB. The result was SKIPPED_NO_CANDIDATE, and no generation request or AI provider was invoked. Fixture coverage verifies a source linked to generation request ID 4 is excluded, even when that request is failed/no-retry.

### Tests and limits

- Full Pytest: 228 passed, 3 skipped (browser tests require Playwright, absent from the Linux validation image).
- Ruff: passes with EXE002 ignored. Unfiltered Ruff reports repository-wide EXE002 because files mounted from the Windows checkout appear executable in this Linux Docker environment.
- The 72-hour preference, 168-hour fallback, duplicate request, no-date rejection, idempotent seeding, feed rotation, detailed diagnostics and operations UI have fixtures.
- Live feed validation reflects endpoint state on 2026-12-28 and may change. NAS scheduled operation, production DB seeding and AI generation remain unverified. No actual Codex request, Tistory input/publication, NAS deployment, or external service changes were performed.
