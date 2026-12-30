# Current handoff - Phase 12 autonomous operations review

## Phase 13 / v0.4.1 patch candidate

- Worktree: `G:\Bang\BlogPilot-phase12`; branch `feature/phase-13-autonomous-operations`.
- Phase 13 implementation commit: `cb5de839996ff4b409f8533e5628456e8e11a4f3`; base main: `fa14e91662c1ca36055f3bbef9f9506d5158349d` (v0.3.0).
- Version files and API/UI version tests are updated to `0.4.1` for the feed-selection patch; no migration is created.
- Mock pipeline and automated checks do not prove live Codex, unattended billing eligibility, Tistory publication, or NAS operation. Public publication remains disabled. Persistent automatic-approval editing remains deferred.
- Phase 11 worktree at `G:\Bang\BlogPilot-phase11` and its uncommitted `0014_phase11_publication_settings` remain untouched.

Verified: 2026-12-28 KST

- Worktree: `G:\Bang\BlogPilot-phase12`
- Branch: `feature/phase-12-autonomous-operations`, based on v0.2.0 main `d15a28ee8c63a7d26fc9a78a0d89b3f4d30aaa86`.
- Changes: shared application version 0.2.0, scheduled source recommendation floor 65, scheduler/schedule state in admin UI and read-only API, and isolated Mock pipeline coverage.
- Scheduled AI generation and live Tistory auto-publication remain disabled. Automatic checks do not replace administrator fact-checking.
- Push of approved SHA `512ea47fe463babac8e16cf08085acad0615cba8` completed. GitHub Actions run `52203509369` passed whole-history Gitleaks, both lockfile audits, Ruff, and worker-entrypoint checks, but failed pytest because a new fixture used a fixed date outside the 72-hour window on 2026-12-28.
- The fixture now derives its timestamp from test time. A clean Linux archive in a fresh container passed Ruff, both lockfile audits, and 199 tests. This follow-up is local only and has not been pushed.
- Trivy HIGH/CRITICAL findings were 0 for the approved SHA image. No real AI request, Tistory save/publication, NAS deployment, or operating DB change was performed.
- Report: [PHASE_12_REPORT.md](PHASE_12_REPORT.md)

---

# 현재 인수인계 — Phase 9-1 예약 자동 대기열

## 2026-12-21 현재 개발 상태

- 작업 경로: `G:\Bang\BlogPilot`
- 현재 브랜치: `feature/phase-9-autonomous-pipeline`
- 시작 기준: Phase 8-3 문서 커밋 `e8cfbb2`
- Phase 9-1은 기존 추천 점수/중복 검사를 활용해 KST 예약 시각에 최근 72시간 소재 하나를 선택하고, 기존 Codex 승인 큐에 등록한다. 관리 화면에 예약 시각/다음 시각/실행 이력을 제공한다.
- 기본 예약 생성과 계정 지원 확인은 모두 꺼져 있다. 켜려면 계정의 무인 사용 범위/과금 조건 확인, 별도 예약 설정, 기존 queue-worker 활성화를 모두 요구한다. 계정 잔여량을 앱에서 감지하지 않는다.
- SQLite migration은 `0010_scheduled_generation`이다. 슬롯 idempotency, 선택 소재 이력, terminal 실패 사유를 보존하며 실패 소재는 다음 일정에서도 다시 선택하지 않는다.
- 자동 큐는 기존 하루 2건 제한, 동시 실행 1건, auth/stale heartbeat 차단, no-retry 규칙을 재사용한다. 예약 경로는 Codex provider를 직접 호출하지 않는다.
- Python 3.12 Docker의 전체 Pytest는 162 passed다. Ruff 전체 검사를 통과했다. Docker 테스트 context의 Windows 파일 모드 오탐은 Linux 검사 전 실행 비트를 정규화해 해소했다. 두 lock 파일 pip-audit는 모두 취약점 0건이고 배포 이미지 Trivy High/Critical도 0건이다. Gitleaks는 44개 커밋 이력에서 누출 0건이다. push CI [50708052653](https://github.com/bangcepslabs/BlogPilot/actions/runs/50708052653)은 162 tests, Ruff, 양쪽 pip-audit, Gitleaks, Compose, Docker build 및 Trivy를 통과했다.
- 실제 Codex 요청은 0회이며, 테스트 Mock만 호출한다. Ubuntu/NAS 배포, Tistory 저장/공개 발행, PublicHub, Immich는 변경하지 않았다.

Phase 9-1 보고서: [PHASE_9_REPORT.md](PHASE_9_REPORT.md). GitHub push는 새 브랜치의 현재 커밋이 준비된 뒤 별도 승인을 받아야 한다.

---

## 최종 검증 (2026-12-21)

최종 브랜치 head는 `c3e21b2`다. push CI [50700576348](https://github.com/bangcepslabs/BlogPilot/actions/runs/50700576348)와 PR CI [50700582457](https://github.com/bangcepslabs/BlogPilot/actions/runs/50700582457)가 모두 통과했다. Python 3.12 CI Pytest 154개, Ruff, 두 lock 파일 pip-audit, Gitleaks 이력 검사, Linux worker 스크립트 검사, Compose, 이미지 빌드 및 Trivy High/Critical 0건을 확인했다. 72시간 소재 테스트는 현재 UTC 기준 상대 시각을 사용한다. 테스트 브라우저의 sandbox 비활성화는 fixture HTML 회귀 테스트에만 적용하며 운영 Publisher sandbox는 활성 상태다. main 병합과 Ubuntu 운영 배포는 하지 않았다.

**기준일:** 2026-12-18

**작업 경로:** `G:\Bang\BlogPilot`

**브랜치:** `feature/phase-8-2-tistory-playwright`

**원격 기준 커밋:** `a234dfa`

현재 원격 핫픽스 기준 작업 트리는 깨끗했고 브랜치와 origin이 일치했다. `a234dfa` push/PR CI는 인증 필요 상태의 heartbeat를 두 polling 주기 동안 보내는 코드와 한 번만 기대하는 테스트가 달라 138 passed / 1 failed였다. 테스트 기대를 수정하고 동일 동작을 회귀 검증한다.

Phase 8-3 변경은 브라우저 폼 파싱 회귀, watch 이벤트 처리·heartbeat, Chromium sandbox, Xvfb Xauthority 및 systemd bounded restart, 중복 출처 제거, Linux/Ubuntu/Docker 카테고리 별칭, 미리보기 관리 버튼, 한국어 오류/상태, Publisher 상태 API와 운영 가이드다. Phase 9는 기존 수집·추천·중복 방지·Codex 승인 큐·Publisher queue를 재사용하고 안전 상태 정보를 확장한다. AI 예약 생성과 자동 공개 발행은 기본 비활성 상태로 유지한다.

Ubuntu NAS는 Phase 8-3에서 접속하거나 수정하지 않는다. 백업 복원 검증은 별도 임시 SQLite 테스트 DB에 한정한다. 실제 AI 요청, Tistory 저장·공개 발행은 실행하지 않는다. 상세 결과는 [Phase 8-3 보고서](PHASE_8_3_REPORT.md), [Phase 9 보고서](PHASE_9_REPORT.md), [Publisher 운영 가이드](TISTORY_PUBLISHER_WORKER.md)를 본다.

# BlogPilot 개발 환경 인수인계

**기준일:** 2026-12-16

**저장소:** `https://github.com/bangcepslabs/BlogPilot.git`

**현재 작업 브랜치:** `feature/phase-7-autonomous-worker`

**Phase 7-1 기준 커밋:** `929163754f3cd893c300fa3608b0d0f46f47d246`

## 프로젝트 목적

BlogPilot은 공식 기술 RSS/Atom 소재를 수집해 SQLite에 저장하고, 관리자가 출처를 검토해 Markdown 초안을 준비하는 로컬 우선 프로젝트다. 공식 Codex CLI는 전용 host worker에서 실행한다. 수동 one-shot은 유지하며, 승인된 작업 대기열 처리는 전체 스위치와 요청별 관리자 승인이 모두 필요하고 기본 비활성화한다. 예약 AI 생성과 Tistory 게시 기능은 계속 비활성화한다.

실제 AI 실행 이력: Phase 2 사용자 승인 수동 테스트 1회, Phase 6 Ubuntu 검증 1회(운영자 보고), Phase 7-1 개발 0회다. 추가 결제와 API key fallback은 사용하지 않는다. Codex 구독 사용량·구매 크레딧·자동 충전 설정은 실제 실행 전 계정 소유자가 확인해야 한다.

## 현재 개발 상태

현재 작업 단계는 **Phase 7-1 — Ubuntu worker 및 승인형 queue 기반**이다. 기준은 `feature/phase-5-automation`의 `929163754f3cd893c300fa3608b0d0f46f47d246`이며 새 작업 브랜치는 `feature/phase-7-autonomous-worker`다. 이번 작업에서는 운영 Ubuntu 서버와 SQLite 볼륨을 수정하지 않는다. 구현·검증 결과는 [Phase 7-1 report](PHASE_7_1_REPORT.md), 운영자 제공 환경 결과는 [Phase 6 report](PHASE_6_REPORT.md)에 기록한다.

구현 완료:

- 7개 공식 RSS/Atom 피드 수집, URL 중복 방지, 5분별 피드 수집 제한, 72시간 내 소재 우선 정렬
- HTTPS 허용 출처, timeout/응답 크기/redirect 제한, 출처 원문을 비신뢰 데이터로 취급
- 공식 원문 재확인 및 생성 프롬프트/작업 내역 저장
- Mock 기반 검증, 구조화 응답 검사, 인용/날짜/버전/CVE 비교, `NEEDS_REVIEW` 표시
- SQLite 게시글·소재·생성 작업 관리, 관리자 목록·상세·미리보기, 기존 FastAPI 초안 저장
- 단일 관리자용 scrypt 비밀번호 해시, HMAC 서명 세션, 로그인 제한 및 CSRF 검증. 초기 해시/세션/worker 비밀값은 사용자가 `.env`에 설정해야 하며 기본 비밀번호는 없다.
- 게시글 검색·필터, Markdown 편집/미리보기, SEO·카테고리·태그·출처 편집, 승인·반려·복구 가능한 삭제, 수정·검토 이력, HTML/Markdown 내보내기
- 승인 상태와 `publication_status=NOT_PUBLISHED`를 분리. 승인된 글을 편집하면 `REVIEW_PENDING`으로 전환한다.
- 수동으로 실행하는 Windows host Codex CLI 인계 스크립트. 웹 앱은 CLI를 실행하지 않고 인증정보도 컨테이너에 복사하지 않는다.
- 게시글은 모두 `REVIEW_PENDING`; 스케줄러, 외부 AI, 자동 게시, 이미지 생성은 비활성

Phase 3 실측 결과:

- 공식 피드 소재 91건 저장: Microsoft Security 9, KISA 10, GitHub Blog 10, Docker Blog 10, Ubuntu Blog 12, OpenAI News 20, Python Insider 20
- Phase 2의 FastAPI Health Check 초안을 SQLite에 저장하고 목록·상세·브라우저 미리보기로 재조회
- Python 3.12.16 컨테이너에서 40개 테스트 통과, Ruff 통과
- `pip-audit` 알려진 취약점 없음, Gitleaks 비밀정보 탐지 없음
- Trivy의 `blogpilot:phase3-local-check` 검사는 0건. 현재 `blogpilot-app` 이미지 재검사는 이미지가 scanner 컨테이너에서 보이지 않아 미검증
- 상세 결과는 [Phase 3 report](PHASE_3_REPORT.md)에 있다.

## 개발 환경 기준

현재 집 PC에서 확인한 버전은 Git 2.52.0.windows.1, Docker Engine 29.7.2, Docker Compose v5.4.0, Python 컨테이너 3.12.16, Node.js v25.2.1, npm 11.6.2, Codex CLI 0.178.0-alpha.5다. 회사 PC에서의 버전은 별도로 확인한다.

Compose 격리 이름:

| 항목 | 이름/값 |
|---|---|
| Compose project | `blogpilot` |
| 서비스/컨테이너 | `app` / `blogpilot_app` |
| 네트워크 | `blogpilot_net` |
| 볼륨 | `blogpilot_data` |
| 관리자 URL | `http://127.0.0.1:8091` |

compose 설정은 저장소 상대 경로를 사용하므로 작업 폴더를 특정 드라이브에 두지 않아도 된다. Docker는 1 CPU, 512 MiB 메모리, PID 100, 10 MiB × 3 로그 제한, non-root, read-only root FS, capability drop 및 loopback 바인딩을 적용한다. Docker socket, privileged, host network는 사용하지 않는다. 포트 공개 범위를 변경하지 않는다. `.env`의 관리자 비밀번호 해시와 세션 비밀키 설정이 없으면 로그인할 수 없다.

## 구조

```text
app/api/                 FastAPI 시스템 및 콘텐츠 API
app/models/              SQLAlchemy 모델
app/services/ai/         Disabled/Mock/CodexProvider 경계
app/services/research/   공식 피드 수집 및 초안 검증 파이프라인
app/templates/           대시보드, 소재 상세, 게시글 목록/미리보기
app/static/vendor/       로컬 Bootstrap CSS 및 라이선스
migrations/              Alembic 환경과 스키마 변경
scripts/run_codex_job.py Windows host에서 수동 Codex 작업 1회 실행
tests/                   API, migration, feed, pipeline 및 Codex mock 테스트
drafts/                  기존 FastAPI 초안(비밀정보 없음)
docs/                    설계, 보안, 단계 보고서 및 인수인계
```

## 새 Windows PC에서 clone 및 실행

원하는 상위 폴더에서 PowerShell을 열고 실행한다. `BlogPilot` 폴더는 현재 위치 아래에 만들어진다.

```powershell
git clone --branch feature/phase-3-content-generation https://github.com/bangcepslabs/BlogPilot.git BlogPilot
Set-Location BlogPilot
Copy-Item .env.example .env
docker compose config --quiet
docker compose up --build -d
docker compose ps
Invoke-WebRequest http://127.0.0.1:8091/health
```

Docker Compose가 시작할 때 컨테이너 명령에서 `alembic upgrade head`를 실행한다. 준비 상태는 `Invoke-WebRequest http://127.0.0.1:8091/ready`로 확인한다. 대시보드의 공식 피드 수집을 눌러 새 PC의 개발용 소재를 준비한다. 실제 SQLite DB와 볼륨은 저장소에 없으므로 clone으로 다른 PC에 복사되지 않는다. 새 환경은 새 `blogpilot_data` 볼륨과 빈 데이터베이스로 시작한다.

중지/재시작:

```powershell
docker compose down       # 컨테이너와 네트워크 종료, 데이터 볼륨 유지
docker compose up -d      # 기존 볼륨으로 다시 시작
docker compose logs --tail 100 app
```

`docker compose down -v`, `docker volume rm`, 전체 prune 명령은 개발 데이터 손실 위험이 있으므로 사용하지 않는다.

## DB 마이그레이션

앱 시작 시 자동 적용되는 현재 스키마 상태:

```powershell
docker compose exec app alembic current
docker compose exec app alembic upgrade head
```

새 PC의 DB는 최초 시작 시 마이그레이션으로 만들어진다. 실제 데이터를 다른 PC로 옮기지 않는다. 마이그레이션 downgrade는 운영/기존 볼륨이 아닌 테스트의 임시 DB에서만 수행한다.

## 테스트 및 정적 검사

Python 3.12 가상환경을 만들어 개발 의존성을 설치한다. `.venv`는 Git ignore 대상이다.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.lock
python -m pytest -q
ruff check app tests migrations
git diff --check
```

Docker 전용 테스트 대안은 현재 `blogpilot-app` 이미지를 사용하고 프로젝트를 읽기 전용으로 마운트한다. 네트워크 및 앱 데이터 볼륨을 연결하지 않는다.

```powershell
docker run --rm --network none --cpus=1 --memory=512m --read-only `
  --tmpfs /tmp:size=128m,mode=1777 `
  --mount "type=bind,source=${PWD},target=/src,readonly" -w /src `
  blogpilot-app python -m pytest -q -p no:cacheprovider
```

이 환경에서 Phase 3 전체 테스트 40개가 통과했다. Ruff는 host Python 3.12 가상환경에서 실행하는 것을 권장한다. Windows Docker bind mount 파일 모드로 인해 Linux Ruff가 소스 파일을 executable로 오인할 수 있어 기존 검증에서는 임시 컨테이너 사본의 모드를 정규화해 Ruff를 실행했다.

## Codex CLI 설치 및 공식 로그인

Codex CLI는 BlogPilot 앱 컨테이너에 설치하지 않는다. AI 작업이 명시적으로 필요한 경우 Windows host에 Node.js/npm을 준비한 후 OpenAI의 [Codex CLI 설치 및 시작 안내](https://learn.chatgpt.com/docs/codex/cli)를 참고한다.

```powershell
npm install -g @openai/codex
codex --version
codex login
```

대화형 로그인에서 **Sign in with ChatGPT**를 선택하고, 브라우저에서 계정 소유자가 직접 로그인을 완료한다. 상태 확인은 다음과 같다.

```powershell
codex login status
```

API key 방식은 사용하지 않는다. 로그인 상태가 유료 API 사용 방지를 보장하지는 않으므로, 실제 생성 직전에 ChatGPT Codex 사용량, 구매 크레딧, 자동 재충전 상태를 사용자가 직접 확인한다. 사용량이 부족하거나 확인되지 않으면 중단하고 자동 재시도하지 않는다. CLI 로그인 자체는 생성 요청이 아니지만, `codex exec` 또는 BlogPilot host runner 실행은 AI 추론 요청이다. Phase 3에서는 추가 요청을 하지 않았다.

## 보안 및 Git 제외 데이터

Git에는 `.env.example`만 포함하고 실제 `.env`, Codex 로그인 캐시, API key/OAuth token, 계정 정보, Docker 자격증명, 운영 서버 접속정보, SQLite DB/WAL/SHM, 로그, 가상환경, cache, backup, evidence/screenshot을 넣지 않는다. Gitleaks는 현재 작업 트리에서 누출을 찾지 못했다. 기존 FastAPI 초안 `drafts/fastapi-health-check-api-2026-12-15.md`는 검토 결과 비밀정보가 없고 초안 저장/미리보기 회귀 자료라 포함한다.

## Phase 4 설정 및 제한

처음 실행하기 전에 README의 관리자 초기 설정을 완료한다. `python scripts/create_admin_secrets.py`는 비밀번호를 scrypt 해시로 변환하고 별도의 세션/worker 비밀값을 출력한다. 세 값은 `.env`에만 보관한다. 자동 설정이나 기본 암호는 없다.

실제 Codex 추론은 이 작업에서 실행하지 않았다. 필요하면 계정의 포함 사용량, 구매 크레딧, 자동 재충전을 확인하고 사용자가 직접 승인한 경우에만 Windows host에서 `BLOGPILOT_WORKER_TOKEN`을 설정한 뒤 `python scripts/run_codex_job.py --next`를 실행한다. 한 번에 한 작업만 claim하며 실패 자동 재시도는 하지 않는다. Tistory 로그인/게시, 무인 예약, 유료 API fallback, Docker socket 연결은 구현하지 않았다.

초기 Phase 4 커밋과 후속 검증 커밋 `78db54f`의 GitHub Actions CI가 모두 통과했다. 후속 실행은 [run 49731078347](https://github.com/bangcepslabs/BlogPilot/actions/runs/49731078347)에서 확인할 수 있다. main 병합이나 운영 배포는 수행하지 않는다.

## Phase 4 최종 검증

2026-12-16에 기존 `127.0.0.1:8091` 서비스를 Phase 4 이미지로 업그레이드했다. 기존 `blogpilot_data` 볼륨을 유지했고 실제 DB는 `0003_admin_review`까지 마이그레이션됐다. SQLite `integrity_check`는 `ok`였으며 게시글/소재 건수는 마이그레이션 전후 모두 `0/0`이었다. `.env`와 SQLite 온라인 백업은 저장소 밖에 보관했다. 복구 절차는 실행하지 않았다.

관리자 로그인을 사용자가 직접 확인했다. 브라우저 자동 조작은 하지 않았다. 그 외 화면별 게시글 편집, 승인/반려, 삭제/복구, HTML 복사와 다운로드는 브라우저에서 확인하지 않았으며 자동화 테스트 결과로 확인했다.

최종 전체 테스트는 50개 통과했고 Ruff, pip-audit, Gitleaks, Trivy 검사를 통과했다. Gitleaks 검사에서 실제 `.env`는 제외했다. 최종 이미지에서 High/Critical Trivy 취약점은 0건이었다.

호스트 Codex CLI 0.147.0의 로그인 상태를 확인했고, worker `--next`는 빈 대기열로 정상 종료했다. Codex 추론 호출은 0회다. MockProvider 전체 생성 흐름은 자동화 테스트로 확인했다. Tistory 게시, 무인 예약, PublicHub 변경, 운영 배포는 하지 않았다.

## Phase 5-2 인계 (2026-12-16)

- 작업 브랜치: `feature/phase-5-automation`, 시작 커밋 `75ce7b07a109e9ebd198e128d9326651157cf451`.
- 소재 추천은 AI 호출 없이 최신성 40, 기술 관련성 30, 공식 피드 출처 신뢰도 20, 주제 다양성 10점 규칙으로 계산한다. 24/72시간 기간, 추천/최신/출처/카테고리 정렬과 각 필터를 관리자 화면 및 API에 추가했다.
- 생성 작업·기존 게시글·출처·수동 등록한 구 티스토리 게시글을 원본 URL, 정규화 URL, 정규화 제목으로 확인한다. 비슷한 제목은 자동 삭제하지 않고 관리자 경고로 표시한다. UTF-8 CSV(`title,url` 또는 `제목,URL`)와 수동 등록을 제공한다.
- 새 마이그레이션은 `legacy_posts` 테이블만 추가한다. 실제 `blogpilot_data` 볼륨을 그대로 사용했고 Phase 5-1 SQLite 백업은 `local-artifacts/phase52-before.sqlite3`에 보관했다(저장소 무시 대상). 적용 후 무결성 `ok`, 소재 91건·게시글 1건·생성 작업 1건, migration `0004_legacy_posts`를 확인했다. 기존 Copilot Fusion 초안은 `REVIEW_PENDING` 및 `NOT_PUBLISHED` 상태로 보존했다.
- Phase 5-2 코드 검증: Pytest 58 passed, Ruff 통과, pip-audit 취약점 0건, Gitleaks 13커밋 및 작업 파일 검사 누출 0건, 최종 이미지 아카이브 Trivy High/Critical 0건. Docker 관리자 포트는 계속 loopback `127.0.0.1:8091`에 바인딩한다.
- 실제 관리자 브라우저 화면은 CUA browser access host unavailable로 확인하지 못했다. 대시보드 및 소재 API/템플릿은 TestClient로 확인했다. 실제 Codex 추론 요청은 0회다. Tistory 발행, PublicHub 변경, Ubuntu 배포는 하지 않았다.
- 구현 커밋 `e8267e35f66da47c976c9e83ad6084ec0e39e560`을 feature 브랜치에 push했다. GitHub Actions [run 49744559895](https://github.com/bangcepslabs/BlogPilot/actions/runs/49744559895)는 전체 성공했다. Node.js 20 지원 종료 annotation이 있었으며 main 병합은 하지 않았다. 세부 내역은 [Phase 5-2 보고서](PHASE_5_2_REPORT.md)를 참고한다.

## Phase 5-3 인계 (2026-12-16)

- 작업 브랜치 `feature/phase-5-automation`, 기준 커밋 `297fb2f50bcadebfb8970a763ee81fbff32fabe1`.
- 관리자 게시글 편집기는 최신 미저장 내용을 서버의 안전한 Markdown 렌더러로 미리 보고 복사한다. Tistory 본문은 ClipboardItem `text/html` + `text/plain`, HTML 소스/제목/태그/SEO 설명은 별도 복사 동작을 쓴다. 기존 파일 내보내기를 유지했다.
- 저장되지 않은 변경 상태, 고정 편집 도구 모음, 독립 스크롤 편집/미리보기, 전체 화면 미리보기, 한국어 상태 레이블을 추가했다. REST 응답 상태와 DB 상태값은 바꾸지 않았다.
- 콘텐츠 프롬프트에 최신 제공 공식 자료 근거, 도입부/요약/소제목/개발자 관점/주의/결론/출처, 간결한 문단, 근거 있는 표와 수치만 허용, 추정치·측정값 분리, 굵은 글씨와 이미지 최소화 기준을 추가했다.
- Phase 5-3 전후 DB는 `blogpilot_data` named volume을 그대로 사용한다. 사전 SQLite 백업은 `local-artifacts/phase53-before.sqlite3`(Git 무시 대상)이며, 적용 전후 DB migration `0004_legacy_posts`, integrity `ok`, 소재 91건·게시글 1건·작업 1건, Copilot Fusion `REVIEW_PENDING`/`NOT_PUBLISHED`를 확인했다. 이번 단계는 DB 스키마 변경이 없다.
- Pytest 61 passed, Ruff/pip-audit/Gitleaks/Trivy 검증 결과와 GitHub Actions는 [Phase 5-3 보고서](PHASE_5_3_REPORT.md)에 기록한다.
- CUA browser access host가 unavailable을 반환해 실제 편집기 브라우저 및 티스토리 기본모드 붙여넣기는 **미검증**이다. 보고서의 사용자 직접 점검 절차를 따른다. 실제 AI 추론은 0회다.

## Phase 5-3 final CI status

Commit `91e1e20ad22a2e18d3026a652cf06b60d70614ff` was pushed to the feature branch, and [GitHub Actions run 49748300958](https://github.com/bangcepslabs/BlogPilot/actions/runs/49748300958) passed. Pytest (61), Ruff, pip-audit, Gitleaks, and Trivy passed. The CUA browser host was unavailable, so the actual editor, Clipboard API, and Tistory Basic mode paste remain unverified. Manual steps are in [the Phase 5-3 report](PHASE_5_3_REPORT.md). Actual AI requests: 0.

## Phase 5-4 handoff (2026-12-16)

- Branch: `feature/phase-5-automation`; starting commit `0ab5748f8bbbdf13c1b39fa65c4998ef8648999b`.
- Added migration `0005_scheduled_operations` for persistent collection schedule settings/history, worker heartbeat, daily AI usage, and request reservations. This migration was tested on isolated SQLite data; it has **not** been applied to the local service DB.
- The local Phase 5-3 service remains running and healthy. Its DB integrity was read-only checked as `ok`; counts remain 91 sources, 1 article, and 1 generation job; current migration is `0004_legacy_posts`. The Compose app, volume, `.env`, and PublicHub were not changed.
- Admin `/operations` configures collection times and displays run history and worker state. Feed collection is disabled by default. AI scheduled generation is independently locked off. The daily-two and single-concurrency safeguards reserve usage before a request; uncertain requests are not automatically retried.
- The Linux worker wrapper accepts `--check` or one explicit job ID, rejects non-loopback service URLs, and has a systemd one-shot example. CLI installation, authentication, and actual worker connectivity were not checked on Ubuntu. No Codex inference request was sent.
- Commit `3604e104b38e167a6e589590ab2a117cb6ba30c9` was pushed to the feature branch. GitHub Actions [run 49792775648](https://github.com/bangcepslabs/BlogPilot/actions/runs/49792775648) passed Pytest, Ruff, pip-audit, Gitleaks, Compose configuration, Docker build, and Trivy. The run showed the GitHub Node.js 20 deprecation annotation for pinned checkout/setup-python actions.
- Final local verification and CI results are recorded in [the Phase 5-4 report](PHASE_5_4_REPORT.md). Ubuntu setup is documented as preparation only in [the Ubuntu operations guide](UBUNTU_OPERATIONS.md).
- Remaining verification: run migration and health/API checks on the service only as part of a later authorized upgrade; test the visual operations page in a real browser; inspect CLI authentication and worker connection on the target host; perform Ubuntu installation/deployment; confirm account-specific policy and usage eligibility before considering scheduled AI generation.

## Phase 7-1 handoff (2026-12-16)

- Branch `feature/phase-7-autonomous-worker` starts from Phase 5-4 handoff commit `929163754f3cd893c300fa3608b0d0f46f47d246`.
- New migration `0006_approved_worker_queue` adds default-off queue control and explicit per-request approval. It has only been tested on isolated SQLite databases; do not apply it to the Ubuntu host until backup and restore are validated.
- Admin `/operations` can pause/resume queue claiming and approve/revoke an individual waiting request. A job requires both the global queue switch and individual approval. Scheduled AI generation remains independently locked off.
- `scripts/run_codex_job.py --watch` polls authenticated loopback endpoints. The systemd queue unit and one-shot unit use `/opt/blogpilot-runtime/venv/bin/python` and `Restart=no`. A failed or ambiguous job is never automatically replayed. Systemd start/stop and worker connectivity on Ubuntu were not tested here.
- `/api/v1/system/status` remains read-only and now includes worker last-seen time, queue switch, generation state counts, and generation success/failure times. No prompt, token, or internal log content is exposed.
- Admin secret generation accepts 8 characters at minimum per request; recommend a unique password of at least 14 characters. Loopback binding and login throttling remain required.
- SQLite backup guidance uses `VACUUM INTO` inside the persistent data volume and copies directly to a persistent host directory. It avoids container `/tmp`, which is a tmpfs. Restore remains untested.
- Local full test result: 95 passed. MockProvider queue flow, atomic SQLite claims, pause/resume, duplicate/no-retry, stale heartbeat, successful-generation status, and the new migration are covered. Actual Codex requests during Phase 7-1: 0.
- Phase 6 Ubuntu results in [PHASE_6_REPORT.md](PHASE_6_REPORT.md) are operator-provided and were not independently reproduced. This phase did not touch Ubuntu, the existing DB/volume, PublicHub, or Immich.
- CI for implementation commit `6af959e8f6593a4ef05a94ea249de5764f088052` passed in [run 49817249466](https://github.com/bangcepslabs/BlogPilot/actions/runs/49817249466): pytest (95), Ruff, pip-audit, Gitleaks history scan, Compose, image build, and Trivy. A Node.js 20 deprecation annotation was informational. Local Gitleaks could not mount the `G:` checkout in Docker Desktop; CI performed the pinned history scan.
- Remaining checks: visual browser inspection; worker systemd checks on the target host; backup restore; full server reboot; scheduled source collection; account-specific confirmation of unattended-use eligibility. No Ubuntu host or database was changed, and Phase 7-1 made zero actual Codex requests.

## Phase 8-2 handoff (2026-12-17)

- Base `feature/phase-8-tistory-publisher` at `5bba726`; implementation branch `feature/phase-8-2-tistory-playwright`.
- Adds host-only `playwright==1.66.0` and `scripts/run_tistory_publisher.py`. App container, Codex worker, and Ubuntu service remain untouched. The browser profile is isolated outside the checkout and profile paths are ignored by Git; Linux directory mode is `0700`, and Windows ACLs are reset to current user, LocalSystem, and local Administrators.
- Admin queues one approved and explicitly fact-checked article. A bearer-authenticated loopback API atomically claims the single global Tistory entry slot. Worker heartbeat state is separate from Codex worker heartbeat. The status endpoint exposes only worker state, timestamp, headless mode, and auto-publication `false`.
- Worker pastes the sanitized renderer HTML into the visible official-editor iframe using Chromium clipboard support, checks title/body retention and included heading/table/code/bold/link formatting, fills category/tag fields only when recognized, and leaves the browser open. It does not save or publish. Authentication/CAPTCHA/challenges stop for direct operator handling; uncertain outcomes are never requeued automatically.
- Migration `0008_tistory_worker` adds only publisher heartbeat state. It has not been applied to the local Phase 8-1 service or any Ubuntu database; test runs use isolated SQLite databases. The currently running Phase 8-1 container/volume were not modified.
- The Tistory Open API end notice directs users to the editor. Current Tistory and Daum policies do not explicitly confirm or reject this exact visible-UI Playwright workflow; formal permission remains unconfirmed. See [Publisher worker guide](TISTORY_PUBLISHER_WORKER.md).
- The generic editor URL returned HTTP 404; the supplied blog-specific URL returned 200 but redirected to `/auth/login`. The user completed manual login, but my browser context closure interrupted the session. In a later same-run attempt, login was completed again but the worker still saw the login page and exited before claim or content entry. I stopped further browser handling after the user reported the repeated session interruption. No title/body/category/tag entry occurred, so real editor compatibility and formatting remain unverified. The worker now checks the queue and editor before claim, waits for manual authentication in one `run-once` window, and leaves the visible browser open on interactive errors until the operator explicitly closes it.
- Isolated regression run: 115 passed. Ruff, pip-audit, Gitleaks, Trivy, Compose and image build passed. GitHub Actions and final Git delivery remain pending; actual public post, Codex request, and Ubuntu access/deployment: none. Do not merge main or deploy Ubuntu.

### Phase 8-2 persistent watch follow-up

- Retained `run-once`; added opt-in `--watch` requiring `BLOGPILOT_TISTORY_WATCH_ENABLED=1`. One persistent Playwright context polls the queue every 10 seconds. Existing atomic claim still permits one task at a time; uncertain attempts are not retried.
- Added persistent admin pause/resume, `AUTH_REQUIRED` claim suppression, safe state/heartbeat and confirmed publication timestamps. Watch refuses to claim a new item while the current editor has unsaved content.
- Added `blogpilot-publisher` Xvfb wrapper and separate systemd unit with `Restart=no`; SSH tunnel / localhost-only VNC reauthentication steps are in [the Publisher guide](TISTORY_PUBLISHER_WORKER.md). No Ubuntu host or production database was touched.
- The integrated fresh-article editor verification and Ubuntu systemd/Xvfb execution are pending. Real public publication and AI inference remain disabled. See [Phase 8-2 report](PHASE_8_2_REPORT.md) for verification once completed.
- Follow-up on 2026-12-18: watch mode, admin controls, migration `0009_tistory_publisher_watch`, Xvfb/systemd example and blank-editor guard are implemented. The real isolated id 2 article passed title/body/format/category/tag verification; the browser stayed open and no second claim was made because the editor was unsaved. id 1 remains `PUBLISH_UNCERTAIN` and was not retried. On restart, the profile required manual Tistory login. Local suite 139 passed, Ruff and both pip-audit locks passed, Trivy archive scan showed 0 High/Critical. Commit `ff1525e` is on the feature branch; push and PR CI runs `50191828654` and `50191837174` passed, including Gitleaks. Ubuntu deployment/runtime validation remains pending. No article was saved or published.

\r\n

## Phase 9-2 인수인계 (2026-12-21)

`app/services/research/generation.py`는 생성 요청 시 `verify_source()`가 수집한 공식 원문 발췌를 `GenerationJob.evidence_snapshot`에 보존한다. 생성 완료는 `app/services/research/content_checks.py`의 규칙 검사를 호출하며 RSS 제목·요약은 식별자 대조 근거에 넣지 않는다. 결과는 새 마이그레이션 없이 기존 `ValidationResult.details`에 JSON으로 저장하며 관리자 편집 화면에 출력한다. 기존 텍스트 검증 기록도 화면에서 읽을 수 있다. `Article.fact_checked_at`은 관리자가 직접 원문을 대조했다는 별도 기록이다. `NEEDS_REVIEW` 등의 명시적 실패 상태는 Publisher 준비/대기열 연결에서 차단한다. 편집한 글은 `MANUAL_REVIEW_REQUIRED`로 전환된다.

운영 DB와 컨테이너는 변경하지 않았다. fixture 기반 자동 검사는 전체 문장 팩트체크가 아니므로 운영 적용 전 실제 공식 페이지 추출 품질과 관리자 확인 흐름을 검증해야 한다. 실행·보안 검사 및 미검증 항목은 [Phase 9-2 보고서](PHASE_9_2_REPORT.md)에 기록했다.

## Phase 9-3 인수인계

`SchedulerConfig`에 `publisher_auto_queue_enabled` 및 `automation_paused`가 추가되고 migration `0011_publisher_pipeline`으로 반영한다. 기본값은 모두 false다. `PUT /api/v1/admin/pipeline/control`은 이 두 관리자 설정을 변경하며 `GET /api/v1/admin/pipeline`은 최근 게시글 단계와 자동 연결 상태를 읽기 전용으로 반환한다. 승인/관리자 원문 대조 시 자동 연결은 스위치가 켜져 있을 때만 수행한다. 자동 검증 실패 상태, 미승인, 삭제, 기존 publication 상태는 연결하지 않는다.

이번 단계에서 실제 AI, Tistory 발행 및 운영 배포는 수행하지 않는다. 테스트와 CI 결과는 [Phase 9-3 보고서](PHASE_9_3_REPORT.md)에 적는다.

## Phase 9-4 인수인계

마이그레이션 `0012_publication_confirmation`은 articles에 `published_title`과 `publication_confirmed_at`을 추가한다. 관리자 결과 폼의 `PUBLISHED` 입력은 `app/services/publishing/verification.py`로 URL을 제한하고 페이지를 조회한다. 3xx는 최대 4회, 매 단계 `*.tistory.com` HTTPS 범위를 확인하며, 로그인/404/비공개·삭제 표시, 비 HTML/큰 응답, 제목 불일치는 거부한다. 증거가 확인된 이후 기존 `record_publication_result()`가 URL 중복 검사와 완료 기록을 수행한다. 자동 발행은 추가하지 않았다.

Mock HTTP fixture와 기존 Publisher 회귀 결과를 [Phase 9-4 보고서](PHASE_9_4_REPORT.md)에 적는다. 운영 DB에 migration을 적용하거나 실제 티스토리 공개 글을 확인하지 않는다.

## Phase 9-5 인수인계

Migration `0013_operational_events`가 중복 방지 키, 유형, 심각도, 관련 작업 ID, 해결 상태 및 발생/해결 시각을 저장한다. `record_event()`는 같은 `event_key`를 단일 row로 제한한다. AlertSink는 향후 알림 연동 경계이며 현재 외부 요청을 보내지 않는다. 관리자 API는 `/api/v1/admin/operational-events` 및 `POST /api/v1/admin/operational-events/{id}/resolve`다.

HomePilot 상태 API `GET /api/v1/monitoring/status`는 기존 `/api/v1/system/status`와 별도로 제공한다. 응답에는 서비스/DB 상태, 버전, 프로세스 uptime 초, operations heartbeat/예약/작업 수, 그리고 최대 50개 미해결 이벤트의 유형·심각도·관련 작업 ID·발생 시각·설명이 포함된다. 본문, 토큰, 암호, 쿠키, 프로필 경로는 포함하지 않는다. 실제 HomePilot 소비는 수행하지 않았다.

이번 단계의 Mock/SQLite 테스트 및 남은 감지 범위는 [Phase 9-5 보고서](PHASE_9_5_REPORT.md)에 기록한다. 영구 장애 자동 중지 정책 및 운영 DB 배포는 실제 운영 적용 전 별도 확인이 필요하다.

## Phase 9-6 인수인계

`scripts/backup_sqlite.py`는 SQLite Backup API, integrity_check, 테이블별 count, Alembic revision, SHA-256 후 완료 마커를 작성한다. 선택적 운영 설정 tar.gz는 GPG recipient가 있을 때만 암호화하여 저장한다. Codex OAuth와 Chromium profile은 제외한다. 실패 이벤트가 운영 DB에 기록되며 성공/실패 요약은 HomePilot 상태 API의 `backup` 객체로 집계한다. 성공 이벤트의 크기와 시각은 제공하되 경로/체크섬은 노출하지 않는다. 예약 timer 예시는 `deploy/systemd/blogpilot-backup.timer`이며 daily 04:30 Asia/Seoul, 자동 파일 삭제 없음이다.

`scripts/verify_restore.py`는 marker, hash, restored integrity, table counts, migration revision을 검증한다. 검증은 격리 복원이다. 운영 DB restore, systemd 설치 및 복호화 키 생성/보관은 수행하지 않는다. 자세한 절차는 [BACKUP_RECOVERY.md](BACKUP_RECOVERY.md).

## Phase 9-7 인수인계

`app/services/recovery.py`의 `mark_interrupted_work()`는 앱 lifespan에서 기존 DB schema가 감지된 경우 실행한다. HOST_CLI_RUNNING은 FAILED_NO_RETRY, PUBLISHING은 PUBLISH_UNCERTAIN 및 PublicationLog 기록으로 정리한다. 자동 재시도하지 않는다. 운영 이벤트 ERROR/CRITICAL이 동일 유형으로 30분 내 5개 누적되면 `SchedulerConfig.automation_paused`를 켠다. 관리자 파이프라인 control로 재개한다.

격리 E2E는 feed Mock, recommendation duplicate gate, official page Mock, `complete_generation_job`, 관리자 승인/원문 확인, ManualPublisher payload, 큐 상태, 공개 페이지 Mock, 발행 로그와 별도 SQLite 백업/restore primitive까지 한 테스트 안에서 확인한다. 실제 AI와 인터넷 발행은 없다.

기존 heartbeat TTL은 Worker 300초, Publisher 180초다. Backup API timer 상태는 systemd를 직접 조회하지 않는다. 운영자가 timer 검증 후 `BLOGPILOT_BACKUP_TIMER_ENABLED=1`을 구성해야 계산된 다음 슬롯을 반환한다. 구체적인 미완료 감지/운영 검증은 Phase 9-7 보고서를 읽는다.

## Phase 10 운영 인수인계

운영자가 보고한 배포는 app `0.1.0`, migration `0013_operational_events`, 포트 `127.0.0.1:8091`이다. DB는 named volume `blogpilot_data`의 `/var/lib/docker/volumes/blogpilot_data/_data/blogpilot.db`다. 이 내용은 운영자 제공 정보이며 이번 checkout에서 NAS를 독립 확인하지 않았다.

운영자는 SQLite online backup, SHA-256 및 완료 marker, 격리 디렉터리 복원, 04:30 KST timer 활성화를 보고했다. Backup unit은 `blogpilot-backup` 계정과 `WorkingDirectory=/var/lib/blogpilot-backup/work`를 사용하고 `PYTHONPATH=/opt/blogpilot`, `PYTHONDONTWRITEBYTECODE=1`, `ProtectSystem=strict`, `ProtectHome=true`를 유지한다. Pydantic이 보호된 repo `.env`를 자동 읽지 않게 분리한 작업 경로다. 계정에 `.env`, Docker group/socket 접근을 주지 않으며 named volume 전체 `chmod`/`chown`도 하지 않는다. DB 백업은 평문이고 SHA-256은 암호화가 아니다. `verify_restore.py`에는 backup 파일과 완료 marker를 각각 전달한다.

운영 Publisher는 Playwright `1.66.0`, Chromium `160.0.8195.19`, root 관리 브라우저 `/opt/blogpilot-browser`, 기존 profile `/var/lib/blogpilot-publisher/chromium`을 사용한다고 보고됐다. 브라우저 경로는 service에서 read-only다. `kernel.apparmor_restrict_unprivileged_userns=1`, Chromium sandbox, `NoNewPrivileges=true`, renderer `NoNewPrivs=1`, `Seccomp=2`를 유지한다. AppArmor `flags=(unconfined)` 항목은 enforcing profile이 아닌 user namespace 예외다. Chromium과 Headless Shell의 root 관리 경로만 대상으로 하며 전역 완화, `--no-sandbox`, GPU 권한 확대는 금지한다.

이번 수정은 backup/Publisher systemd template과 문서 정합성, wrapper의 정상 SIGTERM 종료 및 worker 실패 코드 보존, 해당 회귀 테스트다. 운영자가 보고한 NAS 결과와 로컬 검증은 [Phase 10 report](PHASE_10_REPORT.md)에 기록한다. 첫 예약 백업 실행, 전체 NAS 재부팅 복구, GPG 백업, Tistory 로그인 유지/공개 발행, 무인 AI와 HomePilot은 미검증이다.

### v0.1.0 릴리스 기준 운영자 검증

운영자가 2026-12-22 13:11 KST 기준 NAS HEAD `db31061`, clean working tree 및 원격 feature 일치를 보고했다. Publisher 정상 stop은 `inactive/success/0`, 재시작 후 active; Codex Worker active; Worker/Publisher/Backup Timer enabled다. Health는 `{"status":"ok"}`이고 RSS 콘텐츠 130건, AI 생성 성공 2건/실패 0건, AI 대기·실행 0건, Publisher 대기·uncertain 0건이다. 다음 백업은 2026-12-23 04:30 KST로 예약됐다. PublicHub/Immich 정상도 운영자 제공 결과다.

Publisher `AUTH_REQUIRED`, AI 큐 `paused`, 외부 AI API·예약 AI·자동 공개 발행은 비활성화 상태다. 이 운영 결과는 NAS에서 독립 조회하지 않았다. 첫 예약 backup 실행, 재부팅 복구, GPG backup, 티스토리 로그인 유지/공개 발행, HomePilot 및 인증 monitoring API는 미검증으로 남긴다. 사용자 운영 시 로그인 필요 상태가 해소될 때까지 Publisher 입력 작업을 등록하지 말고, AI 큐는 승인·계정 정책 확인 전 재개하지 않는다. 초기 릴리스에는 자동 공개 발행과 무인 생성이 포함되지 않는다.

## Phase 12 안전장치 후속 구현 (2026-12-28)

`stop_on_rate_limit`은 Worker 실패 흐름에 연결했다. `CodexProvider`는 알려진 rate-limit/429 문자열, 인증 오류, 일반 네트워크 오류를 분리하고 CLI stderr/stdout 원문은 예외 메시지에 넣지 않는다. 공식 CLI 문서는 안정된 한도 종료 코드 목록을 제공하지 않으므로 식별할 수 없는 오류는 `PAUSED`로 저장한다. `LIMIT_REACHED`와 `PAUSED`는 heartbeat 또는 프로세스 재시작으로 해제되지 않는다. 관리자는 `POST /api/v1/admin/worker-control/acknowledge-stop`로 상태를 확인한 뒤 중지를 해제할 수 있다.

KST 날짜 기준 예약 생성 1건은 `ScheduledRun`의 소재 claim으로 제한한다. 전체 Codex claim 2건과 동시 claim 1건은 `DailyAIUsage`/SQLite 잠금에서 적용한다. 끊긴 실행을 `FAILED_NO_RETRY`로 복구할 때 provider가 이미 요청을 받았을 수 있으므로 Worker 큐도 `PAUSED`로 유지한다.

`AUTO_APPROVAL_ENABLED=false`가 기본값이다. v0.4.2에서는 날짜 표현을 ISO 날짜로 정규화하고 Markdown 링크 대상 URL을 본문 사실 주장 검사에서 분리한다. 다국어 사실 근거는 주장 번역, 원문 문장, 그 문장 안에 실제 포함된 인용문을 각각 검사한다. 식별자, 주체, 부정·조건·범위 표지 및 제한된 영문 개념 대응도 확인하며, 대응이 불명확하면 `NEEDS_REVIEW`로 남긴다. 이는 의미적 함의 증명이나 관리자 팩트체크가 아니며, 제출되지 않은 주장 누락도 보장하지 않는다. 자동 결정은 별도 검증 JSON과 revision으로 기록하고 `fact_checked_at`은 설정하지 않는다. 저장 원고가 생성 결과와 달라지면 기존 주장 목록을 재사용하지 않는다. 저장 근거 재검증은 추가 AI 호출 없이 실행한다. Publisher queue flag가 켜져도 기존 attended editor 입력 대기열 정책만 적용하며 공개 버튼은 누르지 않는다.

격리 모의 공개 결과에 KST 하루 1건 한도와 중복 URL 차단을 적용했다. `SIMULATED_PUBLIC_PUBLISHED`는 실제 `PUBLISHED`와 별개다. 실제 Codex/Tistory/NAS 호출은 없었다. Windows 전체 pytest에서는 POSIX 권한 검사 2건과 shell wrapper 1건이 OS 차이로 실패했으므로 전체 회귀 결과는 Linux 환경에서 별도 확인한다.

## Phase 13 자동화 통합 메모

작업 브랜치 `feature/phase-13-autonomous-operations`는 main v0.3.0 기준이다. Phase 11 worktree 및 미커밋 `0014_phase11_publication_settings`는 읽기만 했고 수정·병합·커밋하지 않았다. 이번 브랜치는 migration을 추가하지 않았다.

## v0.4.2 검증 수정 handoff

작업 브랜치 `feature/v0.4.2-validation-fix`는 v0.4.1 main `d4e053ce0aeea573a9d4a64488b3cd3c79c86ca0` 기준이다. 날짜 식별자 정규화, 다국어 저장 근거 재검증, 관리자 재검증 경로 및 회귀 테스트가 추가됐다. 자동 승인 기본값과 실제 공개 발행 비활성 상태는 유지한다. 저장된 근거만 평가하며 AI를 호출하지 않는다. 상세한 제한과 검증 내역은 [v0.4.2 보고서](PHASE_0_4_2_REPORT.md)를 참조한다. 이 worktree는 Phase 11 및 이전 worktree와 별도다.

호스트 Worker watch 시작 heartbeat가 기존 `LIMIT_REACHED` 또는 `PAUSED`를 덮지 않도록 queue state를 생략해 보고한다. worker queue status API는 현재 queue state를 반환하고, watch는 stop state에서 claim 없이 종료한다. Codex usage limit은 영속 `LIMIT_REACHED`, 인증은 `AUTH_REQUIRED`, 네트워크/미확정 오류는 `PAUSED`로 남기며 실패 작업은 재시도하지 않는다.

예약 생성 대상 없음과 이전 생성 요청이 존재하는 source의 재등록 차단, Mock 예약→생성→검증→자동 승인→attended Publisher queue 통합을 테스트한다. 자동 승인 토글은 migration 충돌을 피하기 위해 기존 환경변수로 유지한다. 이를 DB 설정 및 관리자 UI toggle로 영속화하려면 Phase 11 0014 변경과 조정한 새 Alembic revision이 필요하다. 이 기능은 후속으로 남긴다.

실제 운영 DB, Codex CLI, 티스토리, NAS, PublicHub, Immich는 사용하지 않았다. 자동 공개 발행은 계속 비활성이다. 상세 결과는 [PHASE_13_REPORT.md](PHASE_13_REPORT.md)에 기록한다.


## v0.4.1 feed-selection handoff

Current branch: feature/v0.4.1-feed-selection, based on origin/main v0.4.0. App and package versions are 0.4.1. No migrations were added and no operational database or server was touched.

The official feed catalog has 27 definitions. New feeds are AWS News, Security, DevOps, Database, Architecture; Google Cloud and Google Cloud Security; Kubernetes and its official CVE feed; CNCF; Cloudflare; GitLab; Go; Grafana; Elastic; Microsoft Azure and DevBlogs; MongoDB; Databricks; and GitHub Changelog. Collection processes up to seven due feeds per run, ordered by oldest last_checked_at, then ID. The five-minute cooldown still applies. Invalid article URLs or missing/unparseable publication dates are recorded as invalid entries and not stored.

Selection uses publication date only, prefers candidates aged 0–72 hours, and falls back to 72–168 hours only when the preferred pool is empty. The 65 recommendation threshold and duplicate/request exclusion remain. Generation prompts include publication age and prohibit describing sources older than 72 hours as breaking or newly published. Exclusion counts and reason are stored in ScheduledRun.result_summary; the operations page lists each feed's most recent result and the no-candidate reason.

Live, isolated collector verification on 2026-12-28: 27/27 sources completed without fetch failures; 416 items were inserted into an empty temporary SQLite DB, of which 324 came from the 20 added feeds. Four entries lacked a valid date or URL and were skipped; 12 overlaps were counted as duplicates during the first pass. A subsequent seven-feed sample inserted 0 and counted 102 duplicates. Selection over the isolated corpus returned no candidate: searched 416, outside 168 hours 346, suspected duplicates 2, below score 65 was 68, eligible 0. No generation request or AI call occurred. Existing request #4 exclusion is covered by a fixture test.

Validation: full suite 228 passed, 3 skipped because Playwright is not installed in the validation image; Ruff passes when excluding EXE002. Plain Ruff reports repository-wide EXE002 because the Windows bind mount exposes source files as executable; this is an environment/file-mode issue, not a new Python lint finding. Live RSS checks are time-sensitive and should be rerun before NAS adoption. No push, deployment, AI generation, or Tistory publication was performed.



## v0.4.1 score calibration follow-up

Baseline analysis: 68 items after age/duplicate checks, score min/max/mean/median 21/59/36.29/34, and 0/0/4 items at 65/60/55. Trust was 20/20 for all 68; diversity was 0/10 for all due to counting all SourceItem records as competing categories. The new diversity calculation uses non-deleted Articles from the last 30 days. Technical vocabulary and explicit promotional-marker checks were expanded; technical relevance under 10/30 is excluded. After the change, 46 items passed the quality gate; score min/max/mean/median 41/74/52.02/48, and 7/11/16 passed thresholds 65/60/55. The selected CNCF signing-algorithm article scored 74, was within 72 hours and its official page title/URL were verified. Mock request registration and Worker claim succeeded with zero provider calls. See docs/PHASE_13_1_REPORT.md for the full baseline top-20 table.

The 27-feed cycle was exercised at four slots equivalent to 06:00, 12:00, 18:00 and 23:00 Asia/Seoul; all feeds were selected at least once in one day. Recommended collection times are those four KST slots. The operating schedule and NAS database were not changed.


Final v0.4.1 follow-up verification: 238 Pytest passed in the official Playwright Python 1.66.0 Chromium image, including all 3 browser checks. The new 4-slot daily rotation test covered all 27 sources. Actual isolated selection chose CNCF's signing-algorithm item (74/100; 68 hours old); its official page was fetched and title checked. Mock request registration, approval, and Worker claim succeeded with zero provider calls. No migrations, NAS data/config changes, external publication, or push.

Security/package final checks: Linux archive Ruff including EXE002 passed; both lockfiles have no pip-audit findings; Gitleaks reported no leaks in the current files or 71 history commits; Compose config and Docker image build passed; Trivy reported 0 HIGH/CRITICAL vulnerabilities. Alembic remains at 0013_operational_events.

## 2026-12-29 final-integration work

Current branch: `feature/final-integration`, starting at `0809e974d777337985b5b47feb1938515f675145`. The worktree adds a distinct Alembic revision, persistent operations controls, server-enforced settings/quotas, committed operational-event hooks, and optional Discord notifications. Automatic approval and Discord stay off by default; no automatic public Tistory publisher was enabled.

The Phase 11 worktree and its dirty files/untracked `0014_phase11_publication_settings` migration were left untouched. This branch’s additive migration is isolated-tested from `0013_operational_events`. Combining the worktrees/branches later requires an Alembic merge revision; do not cherry-pick both `0014`-series revisions and assume the graph is linear.

Focused regression tests passed (5, then 3) after updating old head expectations and correcting SQLite claim ordering. Full Linux Playwright-container pytest finally passed 266 tests. Ruff passed with EXE002 excluded because the Windows bind mount presents tracked Python files as executable; import ordering was fixed. The initial full run exposed three regressions that were then fixed; final full suite and security/build checks have now passed; see `docs/FINAL_INTEGRATION_REPORT.md`. Live Codex/Tistory, Discord delivery, NAS deployment, deploy failure injection, reboots, and public publication remain unverified.

Final full verification (2026-12-29): Linux Playwright container Pytest 266 passed; full Ruff passed after normalizing file modes in a disposable Linux copy; both pip-audit lockfiles reported no known vulnerabilities; current-source Gitleaks no leaks; Compose configs passed; app image build and Trivy HIGH/CRITICAL 0 passed. Isolated Compose performed real official-feed collection (92 added, 0 failures), migration upgrade, app health, settings persistence through container restart, then the container was stopped without removing its data volume. Three deployment failure simulations (backup, build, health) failed closed; database restore/overwrite was not attempted. See the status/limitations table in the final integration report.

Delivery verification: implementation commit `55164fe133a562b3832d9c02c25572df95fe6c6b` is on `origin/feature/final-integration`; push CI run [52464272265](https://github.com/bangcepslabs/BlogPilot/actions/runs/52464272265) passed every configured job. This work has not been merged or deployed.

## Final operations completion follow-up

Adds an admin-only GitHub stable-release check and exact tag/SHA deployment approval record. It resolves the release tag commit and requires every check-run to be completed successfully before it can be approved. The host release script now checks for that exact approval before pausing work or making a backup. It still requires an operator to run it. The app has no Docker socket and no sudo capability; scheduled automatic updating is intentionally not implemented.

Adds `GET /api/v1/monitoring/homepilot` with separate `X-HomePilot-Token` authentication via protected `HOMEPILOT_STATUS_TOKEN`. It returns redacted service, database, scheduler, Worker, Publisher, counts, event summaries, backup times, and last update-check information only. Configure a random token with 32+ characters; never reuse the Codex/Publisher token. No HomePilot client was connected in this work.

Current new migration is `final_auto_settings_20261229` (28 characters, within Alembic's version column limit) -> `0013_operational_events`. Phase 11's uncommitted migration remains in its own worktree. Combining both later requires an explicit Alembic merge revision with both heads as parents; this checkout did not touch that worktree.

Final follow-up verification added the administrator GitHub release check and exact tag/SHA approval, plus the authenticated read-only HomePilot status endpoint. Actual Playwright passed on a fresh isolated Docker app. Linux Pytest passed 274 tests, Ruff passed with EXE002 enabled, both lockfile audits were clean, Compose configs passed, the app image built, and Trivy found zero HIGH/CRITICAL issues. A real isolated migration and SQLite backup/restore check passed. The previous v0.4.2 image failed safely on the newer schema and did not change the revision. The deployment approval helper also rejects reuse after a failed deployment until a new administrator approval is recorded.

The release update is operator-driven. Scheduled self-update, a live HomePilot client, and end-to-end host/systemd deployment rollback remain unverified. Docker Desktop did not automatically restart a killed test container in this environment. Review `docs/FINAL_INTEGRATION_REPORT.md` before any NAS deployment. The Phase 11 worktree and its untracked `0014_phase11_publication_settings` migration remain untouched. This branch's migration is `final_auto_settings_20261229` -> `0013_operational_events`; integrating both requires a reviewed two-parent Alembic merge revision and a disposable upgrade test.

Commit `e80305828090290452d7969aef7509d0d05fd129` and GitHub Actions run [52477832364](https://github.com/bangcepslabs/BlogPilot/actions/runs/52477832364) passed. The full CI workflow succeeded, including whole-history Gitleaks and Trivy. Do not infer that this validates host/systemd deployment. That remains for a separate isolated Linux host or the home-PC acceptance environment.

The report-only follow-up `6a051b43988b51ec0c00832440751ad0c12c4c51` also passed full CI in [run 52478218887](https://github.com/bangcepslabs/BlogPilot/actions/runs/52478218887).


## Final unattended operations development branch

The latest main baseline inspected for this work was v0.4.3 at `323fd356293148d47412435c33a920c86f3dd8a7`. Work is isolated on `feature/unattended-operations`; other linked worktrees, including the dirty Phase 11 worktree, were left untouched. This branch adds a closed-by-default root-managed GitHub release watcher and systemd installation templates. No app migration, runtime dependency, live Codex request, Tistory entry/publication, NAS action, or PublicHub/Immich change was performed. See `FINAL_AUTOMATION_REPORT.md` for actual verification and home/NAS acceptance blockers.

## 2026-12-30 independent audit remediation

The unreleased `feature/unattended-operations` branch now includes the seven audited defect fixes listed in [INDEPENDENT_AUDIT_FIXES.md](INDEPENDENT_AUDIT_FIXES.md). The current release remains v0.4.3; no version bump, tag, main merge, or NAS deployment was performed. A new additive Alembic revision, `publisher_draft_identity_20261230`, follows `auto_publish_ui_20261230`. The isolated Ubuntu deployment exercise preserved `AUTO_PUBLISH=true` and `AUTO_PRIVATE` and tested rollback after backup, image-build, and health-check failures. Live Tistory UI and the NAS remain outside verification.
