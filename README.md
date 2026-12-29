# BlogPilot

## v0.4.2 patch candidate — local validation improvements

This local v0.4.2 patch candidate normalizes date identifiers across English and Korean formats, excludes Markdown link destinations from prose-claim checks, and adds conservative bilingual source-evidence checks. Saved-evidence revalidation is available from generated article editing without an AI call; changed manuscripts do not reuse old claim lists. Unmapped or uncertain claims remain pending. Automated validation is not semantic entailment or administrator fact-checking, and live Tistory publication remains disabled. See [v0.4.2 report](docs/PHASE_0_4_2_REPORT.md).

## Phase 12: autonomous operations review (2026-12-28)

Scheduled AI generation, automated approval, and live Tistory publication remain disabled by default. Server-side safeguards cap scheduled generation at one per KST day, all Codex claims at two per KST day and one concurrent request, and fixture-only simulated public results at one per KST day. Recognized usage-limit errors persist `LIMIT_REACHED`; network or unknown provider errors persist `PAUSED` until an administrator acknowledges the stop. Opt-in automatic approval requires official-source evidence, exact source quotes for submitted factual claims, title/body match, duplicate checks, and clean validation; it records a machine decision separately from administrator fact-checking. It does not enable live publication. Mock publication is always distinct from a real published post. See the [Phase 12 report](docs/PHASE_12_REPORT.md) for limits, policy findings, checks, and unverified items.

## Local development

- Python 3.12.16
- FastAPI, Jinja2, local Bootstrap 5.3.9 CSS, SQLAlchemy, Alembic, SQLite
- Docker Compose project `blogpilot`
- Container `blogpilot_app`, network `blogpilot_net`, volume `blogpilot_data`
- Admin UI: `http://127.0.0.1:8091`
- An Ubuntu host is reported by the operator; it was not accessed or changed during this development session. See [Phase 6 report](docs/PHASE_6_REPORT.md).

## Start on a new Windows PC

Install Git and Docker Desktop first, then open PowerShell in the parent directory where you want the checkout:

```powershell
git clone --branch main https://github.com/bangcepslabs/BlogPilot.git BlogPilot
Set-Location BlogPilot
Copy-Item .env.example .env
docker compose config --quiet
docker compose up --build -d
docker compose ps
Invoke-WebRequest http://127.0.0.1:8091/health
```

The Compose file uses paths relative to the repository, so the checkout can live on any drive. A new PC starts with a new, empty `blogpilot_data` volume. The app runs `alembic upgrade head` on startup; collect fresh official feeds from the dashboard to prepare local development data. SQLite data is intentionally excluded from Git and is not transferred by clone.

To stop the app while preserving its database volume, run `docker compose down`. Start it again with `docker compose up -d`. Do not use `docker compose down -v` or Docker prune commands. Logs are available with `docker compose logs --tail 100 app`.

For host-side tests and lint, install Python 3.12, create a virtual environment, and activate it in PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.lock
python -m pytest -q
ruff check app tests migrations
```

Alternatively, once `blogpilot-app` is built, run the tests in a disposable, network-disabled Python 3.12 container. The source is mounted read-only and no database volume is attached:

```powershell
docker run --rm --network none --cpus=1 --memory=512m --read-only `
  --tmpfs /tmp:size=128m,mode=1777 `
  --mount "type=bind,source=${PWD},target=/src,readonly" -w /src `
  blogpilot-app python -m pytest -q -p no:cacheprovider
```

Ruff is also available in the local Python 3.12 virtual environment installed from `requirements.lock`.

```powershell
Copy-Item .env.example .env
docker compose up --build -d
docker compose ps
Invoke-WebRequest http://127.0.0.1:8091/health
docker compose logs --tail 100 app
```

The app binds to loopback and runs non-root with a read-only root filesystem, resource/PID limits, dropped capabilities, and rotating JSON logs. Bootstrap CSS is bundled locally, so the dashboard does not need a CDN request. The named database volume survives container recreation. `docker compose down` preserves the volume; never use system-wide prune commands.

## Test and lint

The Python 3.12 container is the test environment. Tests run with network access disabled:

```powershell
docker run --rm --network none --read-only --tmpfs /tmp:size=128m,mode=1777 `
  --mount "type=bind,source=${PWD},target=/src,readonly" -w /src `
  blogpilot:phase3-local-check python -m pytest -p no:cacheprovider -q
```

Run `ruff check app tests migrations` from the Python 3.12 development environment. Pinned runtime dependencies are in `requirements.lock`; CI installs the pinned Ruff version separately.

## Routes and safeguards

- `/`: local system dashboard, including live database readiness
- `/health`: process health
- `/ready`: database readiness
- `/api/v1/system/status`: safe operational flags only
- `/api/v1/sources`: collected official source items
- `/api/v1/articles`: drafts awaiting administrator review

Use **공식 피드 수집** to request each of the seven configured feeds once. URL uniqueness and a five-minute per-feed cooldown prevent repeat collection. Open a source item and choose **생성 요청 준비**; BlogPilot fetches the official source page, creates a prompt, and stores an `AWAITING_HOST_CLI` job. This step does not call AI. On the job page, the operator may manually run `python scripts/run_codex_job.py JOB_ID` from the project root. That claims the job once and calls the existing `CodexProvider` through the Windows host Codex CLI. The response is stored as a review-pending Markdown draft. A failed job is not retried; a new request requires a separate manual action.

The host runner uses the official CLI's existing ChatGPT login and makes no API-key or paid API fallback. Review the account's included usage, credits, and reload controls before manually running a job. The app does not know or enforce account-level billing settings. External AI in the Docker app, API fallback, automatic credit purchase, image generation, scheduled generation, and automatic public publication remain disabled. Automated source checks can flag mismatched citations, dates, CVEs, versions, or length, but they cannot certify factual correctness; every draft remains `REVIEW_PENDING`.

To prepare a Windows host for an explicitly approved manual job, install Node.js/npm, install the official [Codex CLI](https://learn.chatgpt.com/docs/codex/cli) with `npm install -g @openai/codex`, then run `codex --version`, `codex login` and choose **Sign in with ChatGPT**, and `codex login status`. Do not use API-key login. Check ChatGPT usage, purchased credits, and automatic reload before each real generation; a CLI login alone does not confirm billing conditions. Codex is intended as a coding agent. BlogPilot's prior one-off drafting trial does not establish general support for unattended or scheduled content generation.

Docker binds to `127.0.0.1`; do not expose it outside localhost. The `scripts/run_codex_job.py` host-to-container bridge is a manual, one-time job handoff and does not mount the Docker socket or copy Codex credentials into the container.

Tistory's Open API posting was discontinued. The optional [Phase 8-2 host worker](docs/TISTORY_PUBLISHER_WORKER.md) uses a dedicated Chromium profile and the official editor UI for attended entry only; save and public publication remain manual. Official policy does not expressly establish Playwright permission, so use remains limited and supervised. See [Tistory publishing guide](docs/TISTORY_PUBLISHING.md), [Phase 8-2 report](docs/PHASE_8_2_REPORT.md), [Phase 2 Codex report](docs/PHASE_2_CODEX_REPORT.md), [Phase 2 generation report](docs/PHASE_2_CODEX_GENERATION_REPORT.md), and [Phase 3 report](docs/PHASE_3_REPORT.md).

For the implementation status and Phase 4 verification results, see the [Development handoff](docs/DEVELOPMENT_HANDOFF.md) and [Phase 4 report](docs/PHASE_4_REPORT.md).

## Administrator setup and Phase 4 review

The admin UI and management APIs require a single local administrator session. There is no built-in password or session key. On a new checkout, install the locked Python dependencies, run `python scripts/create_admin_secrets.py`, and place its three output lines in the ignored `.env` file. The helper accepts at least 8 characters at the operator's request; use a unique password of 14 or more characters and store only the scrypt hash. Never commit or share `.env` values. Recreate the app with `docker compose up --build -d` after changing them. Keep the Compose port bound to `127.0.0.1:8091`.

Sessions are signed, HTTP-only, SameSite=Strict, and expire after 30 minutes by default. Login failures are limited to five attempts per client address per 15 minutes. Admin state-changing form and JSON requests require a CSRF token. `/health`, `/ready`, and the non-sensitive system status remain available without a login. If administrator credentials are not configured, the login page stays disabled.

Open `http://127.0.0.1:8091` and sign in. The article manager supports search, status filters, Markdown editing and preview, SEO metadata, category, 5–10 tags, source citations, approval, rejection, soft deletion and restore, revision history, HTML/Markdown downloads, and copy actions. Approval means editorial approval only. `publication_status` remains `NOT_PUBLISHED` until a future separately authorized publishing feature exists. Editing an approved article returns it to `REVIEW_PENDING`.

To prepare a generation request, select a collected source and submit its request. The app verifies the official source and queues one request without invoking AI. The Windows host worker uses the existing `CodexProvider`, official CLI ChatGPT login, `shell=False`, a read-only sandbox, and a timeout. After an administrator has personally checked included usage, purchased credits, and automatic reload and explicitly chosen to run one job, set `BLOGPILOT_WORKER_TOKEN` in the host PowerShell session and run `python scripts/run_codex_job.py --next`. This is a one-job invocation with no retry. It will not poll indefinitely. Never put the token or CLI login data into the repository or Docker container. API-key and paid API fallback, scheduling, image generation, and Tistory publishing are disabled.

Markdown preview and exports use a small built-in renderer. Text is HTML-escaped, only safe HTTP(S) links are rendered, and generated content remains untrusted until a person reviews it. Automated numeric and source checks do not count as fact-checking.

## Phase 5-2 recommendations and duplicate checks

The dashboard ranks source items with local Python rules (recency 40, technical relevance 30, configured-source trust 20, and category diversity 10). Recommendations can be filtered to 24 hours, 72 hours, or all dates and sorted by recommendation, date, source, or category. Exact and normalized URL/title matches against existing sources, generation jobs, BlogPilot articles, and imported legacy posts are excluded from recommendation and generation requests. Similar titles remain visible as a review warning; the app never removes content automatically.

Register pre-existing Tistory posts at `/legacy-posts`, one at a time or as UTF-8 CSV with `title,url` or `제목,URL` headers. The migration adds only the `legacy_posts` table. Dashboard and article history timestamps display in Korea Standard Time (KST). Recommendation scoring and duplicate checks do not invoke an AI provider and do not perform factual verification. See [Phase 5-2 report](docs/PHASE_5_2_REPORT.md) for test, migration, security scan, and deployment verification results.

## Phase 5-3 editor usability and draft quality

The article editor can copy the latest unsaved Markdown preview as both `text/html` and `text/plain` for Tistory's Basic editor. HTML source, title, tags, and SEO description have separate copy actions; HTML and Markdown file downloads remain available. The preview uses the existing escaped Markdown renderer, including safe links, tables, and code blocks. The editor shows unsaved changes, keeps editing and preview panes independently scrollable, and supports a full-screen preview. Admin workflow and validation states are shown in Korean; storage and API status values are unchanged.

Draft prompts now request source-grounded checks against supplied official material, readable structure, concise paragraphs, developer guidance, cautious use of evidence-backed tables and numbers, clear estimate/measurement distinctions, a conclusion, and official links. Prompt rules do not certify factual accuracy. No React app, CDN, AI request, or Tistory publishing was added. See [Phase 5-3 report](docs/PHASE_5_3_REPORT.md) for checks and manual browser steps. Actual paste rendering in Tistory Basic mode remains a user verification item.

## Phase 5-3 CI status

Implementation commit `91e1e20ad22a2e18d3026a652cf06b60d70614ff` was pushed to `feature/phase-5-automation`. GitHub Actions [CI run 49748300958](https://github.com/bangcepslabs/BlogPilot/actions/runs/49748300958) passed. Local pytest (61), Ruff, pip-audit, Gitleaks, and Trivy checks passed. Browser clipboard behavior and paste formatting in Tistory Basic mode remain unverified; see [the Phase 5-3 report](docs/PHASE_5_3_REPORT.md).

## Phase 5-4 scheduling and operations

An admin-only `/operations` page configures scheduled official-feed collection at KST times (default 06:00 and 18:00), displays run history and worker state, and lets an administrator mark an ambiguous worker run failed after confirming the process stopped. Collection starts disabled. AI generation scheduling is independently visible and remains locked off. A durable SQLite reservation enforces at most two AI requests per KST day, one active request, and one request per job/source; ambiguous requests are never retried. The public system-status response adds safe operational counts and timestamps while preserving the existing fields.

Migration `0005_scheduled_operations` is ready and tested against an isolated SQLite database. It has not been applied to the existing local service. No Ubuntu host was accessed. See [the Phase 5-4 report](docs/PHASE_5_4_REPORT.md) and [Ubuntu operations preparation guide](docs/UBUNTU_OPERATIONS.md) before any separately authorized deployment. The guide is preparation only; AI scheduling stays disabled pending account-level terms and usage verification.

Phase 5-4 commit `3604e104b38e167a6e589590ab2a117cb6ba30c9` passed GitHub Actions [CI run 49792775648](https://github.com/bangcepslabs/BlogPilot/actions/runs/49792775648), including Pytest, Ruff, pip-audit, Gitleaks history scan, and Trivy image scan. CI displayed the GitHub Node.js 20 deprecation annotation for its pinned checkout/setup-python actions; the run passed.

## Phase 6 and Phase 7-1 — Ubuntu worker

The operator reported Ubuntu 26.04.1 LTS operations, one successful Codex draft, container restart persistence, and an SQLite online backup with an integrity check. Those results are recorded as operator-provided evidence, not as independently reproduced results. Backup restore, full server reboot, and an actual scheduled collection remain unverified.

The new `0006_approved_worker_queue` migration adds a default-off queue switch, request-level approval, and worker queue state. `/operations` separates manual one-shot work from approved queue processing and shows queue history, worker heartbeat, and usage limits. The host watcher uses the Python 3.12 venv and systemd examples set `Restart=no`. Do not apply this migration to the running host until its backup and restore plan is separately verified. Phase 7-1 local tests and security/CI outcomes are in [the Phase 7-1 report](docs/PHASE_7_1_REPORT.md); the backup and systemd procedure is in [the Ubuntu operations guide](docs/UBUNTU_OPERATIONS.md).

Phase 7-1 commit `6af959e8f6593a4ef05a94ea249de5764f088052` passed [GitHub Actions run 49817249466](https://github.com/bangcepslabs/BlogPilot/actions/runs/49817249466), including pytest (95), Ruff, pip-audit, Gitleaks history scan, Docker Compose, build, and Trivy. The pinned actions emitted a Node.js 20 deprecation annotation. No AI inference, Ubuntu deployment, or migration against an operating database was performed.

## Phase 8-1 — Tistory manual publisher

Approved articles can be prepared for Tistory after an administrator records a source fact-check. The tool renders safe Markdown HTML, copies rich HTML/plain text plus metadata, and keeps publication status separate from editorial approval. Phase 8-1 manual behavior remains available. See [Tistory publishing guide](docs/TISTORY_PUBLISHING.md) and [Phase 8-1 report](docs/PHASE_8_1_REPORT.md).

## Phase 8-2 — attended Tistory editor worker

An optional Python Playwright host worker enters one approved, fact-checked article into the official Tistory editor using an isolated persistent Chromium profile. Windows is the attended setup path; Ubuntu Xvfb operation is documented as preparation only. The worker uses a loopback authenticated API, never stores a Kakao password, and stops claiming work during authentication challenges. It does not save a draft or publish. Per-blog category mappings must match an existing Tistory category; tags are committed with the editor's comma action and verified from visible tag chips. Publication settings remain manual. A single SQLite worker state prevents concurrent or duplicate claims, and uncertain attempts are not replayed. The Tistory and Daum policies checked here do not explicitly establish whether Playwright is permitted, so policy permission and actual account/editor compatibility remain to be verified. See [Publisher worker guide](docs/TISTORY_PUBLISHER_WORKER.md) and [Phase 8-2 report](docs/PHASE_8_2_REPORT.md).

The follow-up keeps `run-once` and adds an opt-in `--watch` mode (`BLOGPILOT_TISTORY_WATCH_ENABLED=1`) that reuses one persistent browser context and polls every 10 seconds. Admin pause/resume and heartbeat state are persisted; expired login stops claims as `AUTH_REQUIRED`. A non-empty unsaved editor blocks the next claim. Ubuntu setup uses a separate `blogpilot-publisher` account, Python environment, fixed Xvfb display, and systemd service with `Restart=no`; VNC access is limited to localhost over an SSH tunnel. Neither automatic publication nor Ubuntu deployment is enabled by this source change.

## Phase 9-2 — 공식 원문 식별자 대조와 품질 검사

생성 요청은 허용된 공식 HTTPS 원문을 제한된 크기·리다이렉트·시간 안에서 가져와 근거 스냅샷을 저장한다. 생성 완료 후 RSS 요약 대신 공식 원문 발췌에 제품 버전, 날짜, CVE, 수치가 있는지 대조하고, 서식·길이·SEO·키워드·중복·카테고리·태그 규칙을 검사한다. 결과와 미확인 항목은 게시글 편집 화면에서 확인할 수 있다. 자동 식별자 일치는 전체 문장 팩트체크가 아니며 관리자 원문 대조 및 승인은 계속 필수다. 명시적 검증 실패 글은 Publisher 대기열에 넣지 않는다. 운영 DB 변경이나 실제 AI/Tistory 호출 없이 fixture로 검증했다. 자세한 결과는 [Phase 9-2 보고서](docs/PHASE_9_2_REPORT.md)를 참조한다.

## Phase 9-3 — 파이프라인 및 Publisher 연계

검토·승인, 관리자 원문 대조, 자동 검증 상태와 Publisher 대기 흐름을 연결한다. 자동 Publisher 대기열 스위치는 기본 비활성화이며 전역 자동화 일시 중지와 게시글 단계 조회 API를 추가한다. 실행/검증 결과는 [Phase 9-3 보고서](docs/PHASE_9_3_REPORT.md)에 기록한다.

## Phase 9-4 — 공개 발행 결과 확인

발행 완료 기록은 이제 HTTPS 티스토리 공개 URL을 조회하고 리다이렉트 대상, 응답 형식, 로그인/접근 제한, 삭제·비공개 표시 및 공개 페이지 제목을 확인한 뒤 저장한다. HTTP(S) 임의 도메인과 내부 주소는 허용하지 않으며, 제목이 다르거나 근거가 없으면 성공 처리하지 않는다. 게시 제목과 관리자 확인 시각은 별도 필드로 저장한다. 실제 게시 확인은 [Phase 9-4 보고서](docs/PHASE_9_4_REPORT.md)에 기록한다.

## Phase 9-5 — 장애 이벤트와 관제

이벤트 중복 제한을 갖춘 운영 이벤트 저장소 및 INFO/WARNING/ERROR/CRITICAL 심각도를 정의했다. HomePilot 연동용 읽기 전용 `/api/v1/monitoring/status`는 서비스·DB·uptime·기존 operations 요약과 미해결 장애 이벤트만 반환한다. 관리자 이벤트 목록과 해결 확인 API, 외부 발송을 하지 않는 AlertSink 경계를 제공한다. 명세는 [Phase 9-5 보고서](docs/PHASE_9_5_REPORT.md)에 적는다.

## Phase 9-6 — SQLite 백업 및 복원 검증

`SQLite Backup API` 기반 일관 백업, integrity/count/revision/SHA-256 검증, 마지막 완료 마커 및 격리 복원 검증 도구를 추가했다. 운영 설정은 GPG 수신자가 설정된 경우에만 암호화 아카이브로 보관하며 OAuth 및 Chromium 프로필은 제외한다. systemd 04:30 KST timer 예제와 절차는 [백업·복구 안내](docs/BACKUP_RECOVERY.md), 테스트 결과는 [Phase 9-6 보고서](docs/PHASE_9_6_REPORT.md)에 기록한다.

## Phase 9-7 — 통합 복구 안정화

실행 중 단절된 AI 작업은 `FAILED_NO_RETRY`, Publisher 작업은 `PUBLISH_UNCERTAIN`으로 시작 시 정리한다. 30분 안 같은 종류의 ERROR/CRITICAL 이벤트 5건이면 자동화를 멈춘다. 피드 Mock부터 생성·검증·승인·Publisher 입력·Mock 공개 확인·백업/복원까지 격리 통합 테스트를 추가했다. 운영 업그레이드 절차는 [Ubuntu 운영 안내](docs/UBUNTU_OPERATIONS.md), 범위와 미검증 항목은 [Phase 9-7 보고서](docs/PHASE_9_7_REPORT.md)를 참조한다.


## Phase 13 자동화 운영 상태

Phase 13 브랜치에서는 기존 APScheduler, Codex 호스트 Worker, 자동 콘텐츠 검증과 Publisher 큐를 이어 쓴다. 설정값과 실행 상태는 대시보드와 `/api/v1/system/status`, `/api/v1/admin/pipeline`에서 확인한다.

- 예약 생성은 Asia/Seoul 슬롯마다 최근 72시간의 중복 없는 적격 소재를 찾는다. 적격 소재가 없으면 `SKIPPED_NO_CANDIDATE`로 끝나며 생성 요청과 Codex 호출은 만들지 않는다.
- 예약 생성 기본은 꺼져 있다. 활성화하려면 관리자 화면에서 생성 일정을 켜고 계정 사용 범위 확인을 기록하고, 승인된 생성 큐와 호스트 `blogpilot-worker.service`를 활성 상태로 둔다.
- 자동 승인은 `scheduler_config`에 저장되는 관리자 설정이며 기본값은 꺼짐이다. 구형 DB의 `AUTO_APPROVAL_ENABLED`는 최초 설정 초기화 때만 호환 입력으로 사용한다. 자동 검증은 관리자 원문 대조를 대신하지 않는다.
- Publisher 자동 큐와 전체 자동화 중지는 `/operations`에서 저장할 수 있다. Publisher 큐는 관리자 확인이 필요한 에디터 입력 작업만 연결하며 공개 발행하지 않는다.
- ChatGPT 인증 오류, 사용 한도, 불명확한 Worker 오류 및 콘텐츠 검증 실패는 중단한다. 작업 요청과 소재 재사용은 중복 차단되며 실패 요청은 자동 재시도하지 않는다.
- 하루 예약 생성 1건, 전체 Codex 생성 2건, 동시 실행 1건 한도를 유지한다. 공개 발행 자동화는 비활성화 상태다.

Mock 격리 통합 테스트는 예약 슬롯에서 요청 등록, Mock Worker 처리, 자동 검증, 자동 승인, attended Publisher 큐 등록까지 확인한다. 이 테스트는 실제 Codex 호출, 계정의 무인 사용 허용 여부, 티스토리 로그인 세션 또는 실제 공개 발행을 검증하지 않는다. [Phase 13 보고서](docs/PHASE_13_REPORT.md)와 [Ubuntu 운영 매뉴얼](docs/UBUNTU_OPERATIONS.md)을 참조한다.


## v0.4.1 feed-selection patch

The feed catalog now contains 27 official RSS/Atom sources. Collection rotates through enabled sources in batches of seven instead of repeatedly stopping at the first seven. Entries without a valid HTTPS article URL or publication date are skipped. Candidate selection prefers eligible items published in the last 72 hours, then uses items up to 168 hours old when the preferred window has no eligible item. Previously requested sources, including failed no-retry requests, remain excluded. Scheduled history and the operations page show per-feed new/duplicate/invalid counts and candidate exclusion reasons. No database migration is included.

The isolated live collection performed on 2026-12-28 reached all 27 catalog sources successfully, added 416 items to an empty verification database (324 from the 20 added feeds), and reported no source failures. Its next sampled pass added zero and found duplicates. Candidate selection found no eligible item, so it did not register a generation request or call AI. This is an isolated verification result, not an NAS result.



v0.4.1 follow-up analysis is documented in docs/PHASE_13_1_REPORT.md. The 65-point threshold remains; the corrected diversity signal is based on recent authored articles, and low-relevance or explicitly promotional feed items are excluded. Four daily collection slots (06:00, 12:00, 18:00, 23:00 KST) cover the 27-source catalog in an isolated rotation test; this is a recommendation only, not an operating schedule change.


Latest follow-up verification: 238 Pytest passed with Playwright 1.66.0 Chromium installed; the previously skipped browser cases passed. A live isolated selector chose the CNCF signing-algorithm item at 74/100 and verified its official page, then a Mock request reached an approved queue and Worker claim with zero provider calls. No production schedule or database was changed.

Security checks for this follow-up passed: Linux-native Ruff including EXE002, both lockfile audits, Gitleaks over current files and 71 commits, Compose config, Docker build, and Trivy with 0 HIGH/CRITICAL findings.

## 최종 통합 및 공개 발행 경계

현재 단계별 실제 구현/Mock/부분 검증/외부 제약 분류와 격리 Compose 실행 절차는 [최종 통합 점검 보고서](docs/FINAL_INTEGRATION_REPORT.md)를 확인한다. Publisher는 공식 편집기에 입력만 하며 저장·공개 발행을 수행하지 않는다. NAS 운영 배포는 `scripts/deploy_release.sh`로 사전검사, 백업 복원검증, 단일 앱 교체와 안전 rollback을 준비했지만 실제 NAS에서는 검증하지 않았다.

## Current full-automation controls

The final-integration branch adds persistent administrator controls for conservative automatic approval, attended Publisher queueing, global pause, source score/age, KST daily caps, and opt-in Discord event alerts. Run the new Alembic head before using this code; the migration is additive and has isolated SQLite coverage, but this branch has not been applied to NAS. Automatic approval and alerts default off. Public Tistory publication remains disabled and no code path reports a simulated result as a live publication.

The operations page can check the latest GitHub stable release, resolve its immutable tag SHA, and show whether all GitHub checks completed successfully. An administrator can record approval for that exact tag/SHA; the host deployment script requires the matching approval and CI status before it proceeds. The application does not deploy itself, receive Docker access, or get sudo privileges. Optional scheduled auto-update is not implemented. The read-only HomePilot endpoint is `GET /api/v1/monitoring/homepilot` and requires a separately configured `HOMEPILOT_STATUS_TOKEN` (at least 32 random characters); it omits event details, article text, prompts, credentials, and profile paths.

The release check, approval, HomePilot endpoint, and admin pages were exercised in an isolated Docker app with Playwright. The 0013-to-new-migration upgrade, SQLite online backup/restore verification, health check, and failure health state were also exercised with disposable volumes. The host deployment script and systemd failure recovery were not run end-to-end on this PC. See the final integration report before attempting a deployment.

`DISCORD_WEBHOOK_URL` is optional and must be held in the protected local/host environment file. Do not put webhook URLs in Git. Discord delivery is best-effort and only starts after an operational event transaction commits.


## Optional unattended release deployment

A root-managed systemd release watcher is provided under `deploy/systemd/` and remains disabled by default. It accepts only a newer stable GitHub release in a root-owned version range, a tag that resolves to the reported full commit SHA, and complete successful check-runs. A failed or interrupted deployment stops future automatic attempts for attended recovery. The app process never receives Docker or host-service access. See [Ubuntu operations](docs/UBUNTU_OPERATIONS.md) for installation, policy activation, and recovery. Installation and all production behavior remain unverified on this Windows development PC.
