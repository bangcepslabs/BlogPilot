# Roadmap

## Current released baseline and unreleased audit fixes

The current released baseline remains v0.4.3. The `feature/unattended-operations` branch contains unreleased changes addressing the independent audit findings; it is not a release candidate until its branch CI and real-platform checks are reviewed. The branch adds the `publisher_draft_identity_20261230` migration after `auto_publish_ui_20261230`. Tistory UI compatibility and real NAS operation remain unverified. See [INDEPENDENT_AUDIT_FIXES.md](INDEPENDENT_AUDIT_FIXES.md).

## v0.4.2 local validation patch candidate

- [x] Normalize English/Korean/ISO-style dates and keep Markdown link URL paths out of prose identifier checks while retaining link labels.
- [x] Separate source quote presence from conservative cross-language evidence checks; fail closed on unmatched identifiers, polarity, conditions, scope, or concepts.
- [x] Revalidate an unchanged generated manuscript from stored output/evidence without an AI call; changed manuscripts require review and do not reuse stale claim lists.
- [x] Add an authenticated, CSRF-protected admin revalidation action with idempotent validation and attended Publisher queue handling.
- [ ] Review local verification results before any push or release decision. No database migration was added.

## Phase 13 — autonomous operations integration (v0.4.1 patch candidate)

- [x] Reuse scheduled source selection and prevent repeat generation requests, including terminal failures.
- [x] Connect a scheduled request to the host Worker and Mock validation/automatic-approval/attended-Publisher pipeline.
- [x] Show actual scheduler, Worker, approval, Publisher queue, pause, and live-publication state in the admin UI.
- [x] Keep automatic approval environment-backed; defer persistent UI editing until migration work is coordinated with Phase 11's uncommitted revision.
- [ ] Verify unattended Codex operation and real Tistory publication policy/behavior in an approved operational exercise.

This branch is a release candidate only. Mock integration coverage is not an operational validation.

## Phase 12 — autonomous operations review (2026-12-23)

- [x] Align app, API, and backup metadata version at 0.2.0.
- [x] Set the scheduled source selector's default recommendation floor to 65 while retaining 72-hour and duplicate checks.
- [x] Expose scheduler process and collection/generation schedule state; suppress next-run claims when the scheduler is stopped.
- [x] Add isolated Mock pipeline coverage without treating automated validation as administrator fact-check.
- [ ] Keep unattended AI generation disabled until account-specific support and usage conditions are independently confirmed.
- [ ] Keep live Tistory auto-publication disabled while policy permission remains unclear.

See [Phase 12 report](PHASE_12_REPORT.md) for evidence and limits.

## Phase 10 운영 준비

- [x] named-volume SQLite 백업의 mount 강제, 민감정보 제외, 완료 마커 및 same-DB 이벤트 기록 요건 보완
- [x] Publisher 브라우저 실행 경로를 root 관리 read-only 위치로 준비하고 전용 AppArmor 갱신 절차 문서화
- [x] NAS 백업·격리 복원·timer·sandbox 설치 명령 정리
- [ ] NAS에서 서비스 계정 ACL, timer, 첫 백업 및 복원 실제 검증
- [ ] Chromium AppArmor 프로파일 갱신 및 Renderer sandbox 실제 검증
- [ ] 전체 서버 재부팅 복구, 실제 공개 발행, HomePilot 연동

## Phase 0 — research and scope

Environment checks and official authentication/platform research were recorded without inference or publishing. The old `AI_AUTH_RESEARCH.md` had irreversible literal question-mark replacement; it was backed up outside Git and reconstructed from verified official sources on 2026-12-15. See [Phase 2-1 report](PHASE_2_1_REPORT.md).

## Phase 1 — foundation and local verification

- [x] FastAPI status dashboard and liveness/readiness/status routes
- [x] SQLite models and Alembic initial migration
- [x] Disabled and test-only mock provider abstractions
- [x] Isolated Compose project, container, bridge network, named volume, and loopback port
- [x] Python 3.12.16 Alpine image built and pinned by digest
- [x] Health, API, UI, persistence, Ruff, 21-test, pip-audit, Scout, and Trivy checks recorded in [Phase 1-10 report](PHASE_1_10_REPORT.md)
- [x] Final Docker Scout and Trivy results: zero findings; Python lock audit: no known vulnerabilities
- [ ] Confirm PublicHub state in a Docker context that contains its resources; none were visible in the local context used here
- [ ] Add authentication and draft review/edit workflow before any remote exposure

## Phase 2 — Codex CLI draft prototype

- [x] Preserve Phase 2-1 SIWC research and OAuth design for reference; SIWC implementation is on hold
- [x] Verify the installed Codex CLI, ChatGPT login status, `codex exec`, and isolated Alpine CLI compatibility without making a model request
- [x] Add a mocked, one-shot `CodexProvider` subprocess adapter with ChatGPT-auth enforcement, isolated temporary Git workspace, read-only sandbox, timeout, and no retries
- [x] Keep the adapter outside Docker routes and APScheduler; a host-side script claims one job and calls the provider only when the operator explicitly runs it
- [x] Resolve the runtime boundary without mounting Docker socket or copying credentials: the Docker app prepares a prompt, the Windows host CLI performs an explicit manual handoff, and the result returns to the loopback app
- [x] Perform one user-requested FastAPI draft trial after the user confirmed included usage, zero purchased credits, and reload off; no further Phase 3 inference was made

No unattended generation or publishing is supported. Read [Phase 2 report](PHASE_2_CODEX_REPORT.md) and [generation report](PHASE_2_CODEX_GENERATION_REPORT.md).

## Phase 3 — source collection and reviewed drafts

- [x] Verify seven official RSS feeds with live HTTP requests; skip no feed by assumption
- [x] Store source title, URL, publisher date, collection time, summary, category, and source name with URL de-duplication and cooldown
- [x] Verify official source pages before prompt construction and treat their text as untrusted data
- [x] Create Markdown draft metadata and validation state, save to SQLite, and keep drafts in human review
- [x] Add a local dashboard for source list/detail, manual source entry, explicit generation-job preparation, and article preview
- [x] Keep app-side AI, scheduler, image generation, auto-publishing, and Tistory publishing disabled; host Codex runner is manual and one-shot per job
- [ ] Add authentication before any non-loopback exposure

This phase does not post to Tistory. No Tistory login automation or scraping is used. See [Phase 3 report](PHASE_3_REPORT.md).

## Phase 4 — operations

- [x] Add single-admin password-hash authentication, signed expiring sessions, login throttling, and CSRF protection while keeping health routes safe
- [x] Manage drafts through search/filter, Markdown and SEO edits, source changes, approval/rejection, soft deletion and restore, and revision history
- [x] Keep editorial approval separate from Tistory publication state; editing approved content returns it to review
- [x] Export safe HTML and Markdown and copy HTML and metadata without a CDN dependency
- [x] Reuse the Phase 2 CodexProvider through an authenticated, one-job host worker claim/result API with duplicate and concurrency guards
- [ ] Configure a local administrator password and secrets in the ignored `.env` before local use
- [ ] Review CI results after the Phase 4 branch is pushed
- [ ] Review backup, restore, patching, access control, and monitoring before separately authorized deployment

Actual Codex generation remains opt-in and was not executed in this phase. No production deployment, Tistory login, or publishing occurred.

## Phase 5 — local content workflow

- [x] Add AI-free source recommendations, recency/relevance/trust/diversity scoring, filters, and duplicate warnings; import legacy-post titles/URLs for overlap checks
- [x] Improve article editing with safe Markdown preview, HTML/plain clipboard copy for rich editors, separate metadata copy actions, responsive panes, and Korean status labels
- [x] Refine the manual generation prompt for evidence-led structure, careful use of numbers/tables, and explicit limits on automated fact-checking
- [ ] Verify rich formatting by pasting in Tistory Basic mode without publishing
- [ ] Keep real Codex requests opt-in and automatic generation, external AI fallback, Tistory publishing, and production deployment disabled

Phase 5-3 keeps the existing FastAPI/Jinja2 and SQLite runtime and does not make a real AI request. See [Phase 5-3 report](PHASE_5_3_REPORT.md) for implementation and verification details.

## Phase 5-3 completion

Rich Tistory copy, editor usability updates, and content prompt quality criteria are implemented. Local and CI checks passed. Browser clipboard behavior and paste formatting in Tistory Basic mode remain user verification items. See [the Phase 5-3 report](PHASE_5_3_REPORT.md).

## Phase 5-4 operations preparation

- [x] Persist collection schedule configuration and run history in SQLite; use Asia/Seoul and default 06:00/18:00 slots, with collection disabled by default
- [x] Separate collection scheduling from AI scheduling; keep scheduled AI generation locked off
- [x] Add daily request budget reservation, one-at-a-time execution, duplicate prevention, timeout/authentication pause, and no automatic retry for uncertain requests
- [x] Add authenticated admin operations controls and a safe additive system-status summary for a future HomePilot reader
- [x] Add Linux one-shot worker wrapper and systemd service example; preserve official CLI auth outside Docker
- [x] Add Ubuntu preparation guide without accessing or deploying to a server
- [ ] Apply migration `0005_scheduled_operations` to the local service after a separately requested upgrade and verify persisted rows
- [ ] Verify the operations page in a real browser and check worker connectivity on its intended host
- [ ] Verify account-specific policy and usage before considering unattended AI generation; keep that feature disabled

Implementation and isolated verification are recorded in [the Phase 5-4 report](PHASE_5_4_REPORT.md). This phase makes no AI inference request, Tistory post, PublicHub change, or Ubuntu deployment.

## Phase 6 — Ubuntu operator report

- [x] Record the operator-reported Ubuntu host, Codex CLI authentication, one successful draft run, restart persistence, and online SQLite backup integrity check
- [ ] Independently verify the host, restore a SQLite backup, reboot the whole server, and execute a real scheduled source collection

The report is based on operator-provided results; this development session did not access or modify the host. See [Phase 6 report](PHASE_6_REPORT.md).

## Phase 7-1 — approved host worker queue

- [x] Add migration `0006_approved_worker_queue`; default queue processing and per-request approval both remain off
- [x] Add admin pause/resume, explicit one-request approval/revocation, history, worker heartbeat, limits, and queue/generation counters
- [x] Add a Python 3.12 venv-based Linux queue watcher and one-shot systemd examples with `Restart=no`
- [x] Add a MockProvider queue-to-validation-to-SQLite test and atomic single-claim concurrency guard
- [x] Correct `last_success_at` to include a successful generated draft and expose separate generation timestamps
- [x] Change the admin secret helper's minimum to 8 characters and document the stronger password recommendation and loopback boundary
- [x] Document an online SQLite backup using `VACUUM INTO` in the persistent volume and direct extraction to persistent host storage
- [x] Pass GitHub Actions checks for pytest (95), Ruff, pip-audit, Gitleaks, Compose, image build, and Trivy
- [ ] Apply migration `0006` or deploy files to the Ubuntu host; not performed
- [ ] Verify systemd start/stop, worker browser screen, backup restoration, full reboot, scheduled collection, and account-specific unattended-use eligibility

No real Codex request was made during Phase 7-1. See [Phase 7-1 report](PHASE_7_1_REPORT.md) and [Ubuntu operations guide](UBUNTU_OPERATIONS.md).

## Phase 8-1 — Tistory manual publisher

- [x] Add a Publisher abstraction, deterministic MockPublisher, and manual HTML preparation without a remote Tistory request
- [x] Require editorial approval and a separate administrator fact-check attestation before preparing a post
- [x] Add rich clipboard transfer and separate title/category/tag copy actions with sanitized Markdown HTML
- [x] Persist separate publication outcomes, verified public URL, and timestamped history; block duplicates and uncertain retries
- [x] Investigate official Tistory API/policy material; defer Playwright because explicit permission for browser automation was not found
- [x] Pass GitHub Actions Gitleaks, pip-audit, Ruff, Pytest, Compose, Docker build, and Trivy checks
- [ ] Verify formatted paste in a real Tistory editor and test user-managed login/session behavior
- [ ] Independently verify backup/restore before applying migration `0007` to any operating database

No Tistory login, real post, Codex request, or Ubuntu deployment was performed. See [Phase 8-1 report](PHASE_8_1_REPORT.md) and [Tistory publishing guide](TISTORY_PUBLISHING.md).

## Phase 8-2 — attended Tistory editor worker

- [x] Add optional host-only Playwright/Chromium dependency without changing the Docker app or Codex worker image
- [x] Add isolated persistent profile setup, manual Kakao login, explicit visible/headless modes, loopback worker API, heartbeat, and one-job claim
- [x] Require article approval and explicit fact-check before queueing; paste sanitized HTML into the visible editor; never submit save/publication
- [x] Record editor readiness, worker status, failure/uncertainty, and administrator-confirmed public URL/time separately
- [x] Add tests for approval, one-claim behavior, uncertainty blocking, worker authentication, safe status exposure, and `0008_tistory_worker` migration
- [x] Verify actual title, body, formatting, category, and tag input in the visible official editor; watch context remains alive after one job
- [x] Pass feature push/PR GitHub Actions for tests, Ruff, pip-audit, Gitleaks, Compose, image build, and Trivy
- [ ] Verify Tistory login survives a worker/browser restart; the 2026-12-18 isolated test redirected to login and required manual reauthentication
- [ ] Confirm formal Playwright permission scope with Tistory support; official policy currently does not explicitly answer this
- [ ] Verify Ubuntu browser dependencies, headless profile operation, expiry recovery, and service unit before deployment

The host worker is attended and one-shot; automatic public publication remains disabled. No real post, Ubuntu deployment, or Codex inference is performed by this phase. See [Phase 8-2 report](PHASE_8_2_REPORT.md) and [Publisher worker guide](TISTORY_PUBLISHER_WORKER.md).

### Phase 8-2 persistent worker follow-up

- [x] Retain the run-once command and add an opt-in persistent `--watch` mode with 10-second polling and one browser context
- [x] Persist administrator pause/resume and publisher heartbeat; prevent claims while paused or login is required
- [x] Keep automatic publication disabled and refuse to claim another item while the current editor contains unsaved content
- [x] Add a separate Ubuntu Xvfb/systemd unit for `blogpilot-publisher`; `Restart=no`, localhost-only VNC guidance, separate profile and venv
- [x] Verify a fresh test article end-to-end in the actual editor with title, body, formatting, category, and tags
- [ ] Validate Xvfb, VNC reauthentication, and the service unit on Ubuntu before any deployment

Mock watch tests and isolated database/API tests cover state transitions, queue pausing, and polling. The Ubuntu unit is a source example only and was not deployed. See [Phase 8-2 report](PHASE_8_2_REPORT.md) and [Publisher worker guide](TISTORY_PUBLISHER_WORKER.md).

## Phase 8-3 — stability hardening

- [x] Add Chromium DOM regression coverage for article edit form ownership and publication controls
- [x] Keep browser events running during watch waits and refresh `AUTH_REQUIRED` heartbeat every poll
- [x] Enable Chromium sandbox; add private Xauthority, Xvfb readiness checks, clean process teardown, and bounded systemd crash restart
- [x] De-duplicate official citations and map Linux, Ubuntu, DevOps, Docker, and container categories to existing Tistory labels
- [x] Add article preview edit/publication controls, Korean error/status labels, and safe Publisher fields to system status
- [x] Document ACL, `PYTHONPATH`, Xvfb/Xauthority, VNC loopback, and SSH tunnel setup
- [ ] Verify the service unit and Chromium sandbox on the Ubuntu NAS; deployment remains separate and not performed

See [Phase 8-3 report](PHASE_8_3_REPORT.md). The actual Tistory save and public publication path remains manual and unverified.

## Phase 9 — controlled automation foundation

- [x] Reuse existing KST collection scheduling, rule-based recommendation, and duplicate exclusion
- [x] Reuse the official Codex CLI worker with daily limit 2, concurrency 1, request-level approval, timeout, auth/limit stops, and no retries
- [x] Keep source-grounded automated checks separate from administrator fact-check and editorial approval
- [x] Reuse the attended Publisher queue; expand safe HomePilot status with Publisher heartbeat, counts, and result times
- [x] Add isolated SQLite backup integrity/restore regression coverage
- [ ] Enable unattended AI schedule only after supported account scope and account-level usage/billing controls are verified; it remains locked off
- [ ] Enable unattended Tistory saving/publication only after policy permission and supported workflow are confirmed; current automation stops before save/publish
- [ ] Verify NAS reboot recovery, systemd service behavior, and restore of the NAS backup before any operation deployment

See [Phase 9 report](PHASE_9_REPORT.md). No AI inference, Tistory publication, NAS deployment, PublicHub change, or Immich change was performed in the development checkout.

## Phase 9-1 — scheduled source-to-queue automation

- [x] Add a separate KST AI-generation schedule with up to four configurable times; keep it disabled by default and require explicit account-support confirmation
- [x] Select one highest-scored source from the last 72 hours and exclude exact/normalized/similar duplicates, existing articles, generation jobs, and previously attempted schedule sources
- [x] Persist idempotent run results, selected source IDs, and terminal failure reasons; do not retry a failed slot or source
- [x] Connect the selection to the existing approved Codex queue; retain daily limit 2, single-job concurrency, stale/auth heartbeat stops, and queue master switch
- [x] Add admin controls and safe operations state for generation times, next run, state, and run history
- [x] Add MockProvider selection-to-queue-to-review tests; real Codex inference remains 0
- [x] Pass Trivy High/Critical 0 on the Phase 9-1 app image
- [x] Scan 43 Git commits with Gitleaks; no leaks found
- [x] Pass GitHub Actions push CI `50708052653`: 162 tests, Ruff, pip-audit, Gitleaks, Compose, image build, and Trivy
- [ ] Confirm account-specific unattended Codex scope and usage/billing controls before any schedule activation

Full local results are recorded in [Phase 9 report](PHASE_9_REPORT.md). No account setting, real AI request, PublicHub/Immich, Tistory publication, or Ubuntu server was changed.

## Phase 9-2 (2026-12-21)

공식 원문 발췌 기반 식별자 대조, 별도 콘텐츠 품질 검사, 근거/미확인 항목 저장 및 관리자 표시를 개발 환경에서 구현했다. 자동 식별자 일치는 의미론적 팩트체크가 아니며 원문 실패·불확실 상태는 자동 통과하지 않는다. 명시적 검증 실패는 발행 대기열에서 차단한다. 운영 적용, 실제 사이트별 원문 추출 품질, 실제 Tistory 입력은 후속 검증으로 남긴다. [검증 보고서](PHASE_9_2_REPORT.md)를 참조한다.

## Phase 9-3

기존 상태 모델을 활용한 관리자 파이프라인 상태 API, 기본 비활성 Publisher 자동 연결 설정, 전체 자동화 일시 중지 설정을 추가했다. 자동 Publisher 연결은 승인과 관리자 원문 대조가 모두 기록되고 검증 실패가 없을 때만 시도한다. [Phase 9-3 보고서](PHASE_9_3_REPORT.md)를 참조한다.

## Phase 9-4

공개 URL을 제한적으로 조회하고 제목 일치를 확인한 경우에만 게시 완료로 기록한다. 대상은 HTTPS `*.tistory.com`이며 리다이렉트마다 도메인을 재검사한다. 미확인·로그인 페이지·제목 불일치는 성공으로 기록하지 않는다. [Phase 9-4 보고서](PHASE_9_4_REPORT.md)를 참조한다.

## Phase 9-5

운영 장애 이벤트를 SQLite에 저장하고 중복 이벤트를 제한한다. 읽기 전용 `/api/v1/monitoring/status`로 안전한 서비스 운영 요약과 미해결 이벤트를 제공한다. 외부 알림은 발송하지 않는다. [Phase 9-5 보고서](PHASE_9_5_REPORT.md)를 참조한다.

## Phase 9-6

SQLite 온라인 백업/복구 검증, SHA-256 완료 마커, 선택적 GPG 운영 설정 아카이브와 기본 삭제 없는 systemd 예약 예제를 추가했다. timer는 예시이며 운영 서버에는 적용하지 않았다. [백업 복구 안내](BACKUP_RECOVERY.md)와 [Phase 9-6 보고서](PHASE_9_6_REPORT.md)를 참조한다.

## Phase 9-7

재시작 시 애매한 실행 작업을 재시도 없이 종료/uncertain 처리하고, 반복 오류 시 기본 자동화 일시 중지를 추가했다. 피드부터 백업 복원까지 격리 통합 테스트를 추가했다. 운영 배포는 하지 않았으며 업그레이드 체크리스트와 미검증 항목은 [Phase 9-7 보고서](PHASE_9_7_REPORT.md)에 기록한다.

## Phase 10 최종 운영 준비

운영자 제공 결과로 NAS migration, online backup 및 격리 restore, backup timer, root 관리 Chromium sandbox 검증이 완료됐다. 소스 systemd backup 작업 디렉터리와 Publisher browser path를 배포 환경에 맞췄으며 wrapper 정상 SIGTERM 회귀 테스트를 추가했다. NAS에는 이번 checkout에서 접근하지 않았다. 첫 예약 backup, NAS 재부팅, GPG backup, Tistory 로그인 지속/실제 발행, 예약 AI 및 HomePilot은 미검증이며 예약 AI와 자동 공개 발행은 비활성화 상태를 유지한다. 최종 범위는 [Phase 10 report](PHASE_10_REPORT.md)에 있다.


## v0.4.1 feed-selection patch status

- Expanded the catalog from 7 to 27 officially hosted RSS/Atom feeds and verified all catalog endpoints with the collector.
- Rotated collection in batches of seven, preserving the existing URL-based idempotent seed behavior.
- Preferred sources up to 72 hours old and allowed a dated fallback up to 168 hours; the prompt carries source age and must state older publication dates accurately.
- Persisted selector counts and no-candidate reasons in existing scheduled-run JSON. No migration was added.
- Isolated live collection: 27/27 sources reached, 416 first-pass items in an empty DB including 324 from added feeds, no fetch failures; a subsequent sample had zero new items.
- The live isolated selector found zero eligible items at the 65-point threshold. No AI request was made.
- Real NAS collection and scheduled generation remain unverified.



## v0.4.1 score and rotation follow-up

The first 416-item isolated corpus produced 0 candidates at 65 because feed-pool size erased every diversity point. Diversity now measures recent non-deleted articles by category, technical terms cover the newly observed English/Korean IT vocabulary, and low relevance/explicit feed ad markers are gated. The score threshold stays 65: the same live corpus yielded 7 eligible candidates at 65, 11 at 60 and 16 at 55 after quality gating. Four KST collection slots were tested to cover all 27 feeds; production scheduling was not changed. See docs/PHASE_13_1_REPORT.md for the baseline top 20 and full results.


- Final follow-up suite: 238 passed, including Playwright browser tests; no migration and no NAS deployment.
