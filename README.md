# BlogPilot

## Phase 11: automated publication safety boundary

Phase 11 is being developed on `feature/phase-11-auto-publication` from the current `main`. Tistory's published terms and operating policy do not clearly authorize Playwright-driven final publication. The live publisher therefore remains attended and does not save or publish. A test-only Playwright fixture exercises private/public branches on loopback and records `SIMULATED_*` states that cannot be confused with a live post. See [Phase 11 report](docs/PHASE_11_REPORT.md) and [publication operations](docs/PHASE_11_OPERATIONS.md).

The recommended schedule remains an administrator choice: RSS collection at 06:00 and 18:00 KST; draft generation at 09:00 KST; at most one generated and one published article per day; score at least 70; source window 72 hours; administrator approval on; AI images off. Scheduled AI remains disabled until the administrator confirms ChatGPT account usage limits. Codex limits are account/plan dependent; check the official usage screen before a run. This project does not purchase credits, switch to paid APIs, or enable automatic payment.

## Phase 10 운영 검증 및 릴리스 준비

운영자가 보고한 NAS 배포에서 migration `0013_operational_events`, SQLite 온라인 백업 및 격리 복원, 04:30 KST timer, root 관리 Chromium과 sandbox 실행이 확인됐다. 운영 backup unit은 `/var/lib/blogpilot-backup/work`에서 실행하여 보호된 repo `.env`를 읽지 않으며, Publisher는 `/opt/blogpilot-browser`를 read-only로 사용하고 기존 로그인 프로필을 보존한다. 이 결과는 운영자 제공 정보이며 이번 개발 checkout은 NAS에 접속하지 않았다. 자동 공개 발행과 예약 AI는 비활성화 상태다. 상세 범위와 남은 검증은 [Phase 10 report](docs/PHASE_10_REPORT.md), [Ubuntu operations](docs/UBUNTU_OPERATIONS.md), [backup and recovery](docs/BACKUP_RECOVERY.md)에 기록한다.

The v0.1.0 release notes are in [docs/RELEASE_NOTES_v0.1.0.md](docs/RELEASE_NOTES_v0.1.0.md). The 2026-12-22 13:11 KST NAS health and queue state in the Phase 10 report are operator-reported. Publisher is `AUTH_REQUIRED`; generation queue is paused; automatic AI generation and public publication remain disabled.

## Phase 9-1 development status (2026-12-21)

Development is underway on `feature/phase-9-autonomous-pipeline` from `e8cfbb2`. Phase 9-1 adds a KST generation schedule, one-source recommendation/duplicate filtering, durable slot history, and safe connection to the existing approved Codex queue. Scheduled AI remains disabled by default and requires a separate account-support confirmation, the schedule switch, and the existing queue-worker switch. The selector excludes previously attempted sources after a terminal failure, and daily (2) and concurrency (1) guards remain in force. Mock integration tests do not call Codex. Python 3.12 CI passed 162 tests in [run 50708052653](https://github.com/bangcepslabs/BlogPilot/actions/runs/50708052653), including Gitleaks, both pip-audit checks, Ruff, Docker build, Compose, and Trivy High/Critical 0. Full validation results and boundaries are in [Phase 9 report](docs/PHASE_9_REPORT.md).

## Phase 8-3 / Phase 9 baseline status (2026-12-21)

Phase 8-3 stabilization is complete on `feature/phase-8-2-tistory-playwright` at `c3e21b2`. It hardens the attended Tistory Publisher and Phase 9 automation boundaries without changing the Ubuntu NAS. The Publisher keeps Chromium sandboxing, private Xauthority on Xvfb, bounded systemd failure restarts, category/tag readback, and a safe status summary. Article HTML exports de-duplicate official source links and article previews link to edit and publication management. Push CI [50700576348](https://github.com/bangcepslabs/BlogPilot/actions/runs/50700576348) and PR CI [50700582457](https://github.com/bangcepslabs/BlogPilot/actions/runs/50700582457) passed, including 154 tests, Gitleaks, pip-audit, Ruff, Compose, image build, and Trivy High/Critical 0. See [Phase 8-3 report](docs/PHASE_8_3_REPORT.md), [Phase 9 report](docs/PHASE_9_REPORT.md), [Publisher worker guide](docs/TISTORY_PUBLISHER_WORKER.md), and [Ubuntu operations guide](docs/UBUNTU_OPERATIONS.md).

Collection schedules and recommendations, the daily-two approved Codex queue, single-job limits, manual fact-checking, and Publisher editor-entry queue reuse existing SQLite services. Scheduled AI generation stays locked off because the app cannot inspect account usage or billing controls. Tistory saving/publication remains a manual action pending explicit policy support. No AI inference, Tistory save/publication, or NAS deployment is part of this development.

BlogPilot is a local-first workflow for collecting official technology sources and preparing administrator-reviewed blog drafts. It uses FastAPI, Jinja2, SQLite, and a loopback-only admin interface. A dedicated Linux host worker can watch the Codex queue, but processing is off by default, requires both global enablement and per-request admin approval, and never retries an uncertain request. Scheduled AI generation and automatic Tistory publication remain disabled. An optional human-supervised Playwright worker can enter an approved and fact-checked draft into Tistory's official editor without saving or publishing it.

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
git clone --branch feature/phase-3-content-generation https://github.com/bangcepslabs/BlogPilot.git BlogPilot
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
