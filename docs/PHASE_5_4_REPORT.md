# BlogPilot Phase 5-4 report

Date: 2026-12-16 (KST)
Branch: `feature/phase-5-automation`
Base commit: `0ab5748f8bbbdf13c1b39fa65c4998ef8648999b`

## Delivered

- Added migration `0005_scheduled_operations` with durable collection configuration and run history, worker heartbeat, daily AI usage, and per-job/source request reservations.
- Added an authenticated operations page for enabling/disabling source collection, setting one to four KST run times (default 06:00 and 18:00), reviewing run history, and resolving an ambiguous worker status after the old worker has stopped.
- The operations page shows Codex worker availability and the day's reserved request count against the two-request limit.
- Collection schedule and AI-generation schedule are independent. Collection is disabled by default. AI scheduling remains locked off and its API rejects enable requests.
- Added APScheduler jobs with one instance per slot, coalescing, missed-run handling, idempotent slot keys, persisted failure categories, and scores for newly collected sources.
- Added request safety controls: a maximum of two reserved AI requests per KST date, one active request at a time, unique job/source reservations, budget committed before execution, timeout, authentication pause, and no automatic retry. An interrupted or uncertain request is recorded as failed without replay.
- Extended `/api/v1/system/status` additively with safe operation counts, schedule/worker status, and timestamps. Existing status fields remain present; secrets, prompts, raw worker output, and internal logs are excluded.
- Added a Linux worker wrapper and a systemd one-shot example. The worker accepts a health check or a single explicit job ID; it does not poll a queue. Codex credentials remain in the host account's persistent `CODEX_HOME`.
- Kept the existing FastAPI, Jinja2, SQLite, Compose, and CodexProvider architecture. No broker, API-key provider, or additional paid API path was added.

## Verification

- Pytest: **83 passed** in the isolated Python 3.12 container, with network disabled. The first attempt omitted the tracked `drafts/` test fixture and reported one fixture-not-found failure; after copying that fixture into the isolated container, the complete suite passed.
- Migration tests upgrade and downgrade a temporary SQLite database and verify old article/source/job data remains intact. The operations scheduling and request-safety tests use temporary databases and MockProvider; no real Codex request was made.
- Ruff passed for `app`, `tests`, and `migrations`, and separately for `scripts`. The isolated Docker copy marks all files executable, so local Ruff used `--ignore EXE002`; the actual Git index modes are 100644 and CI runs the repository's normal command without that exception. Python bytecode compilation, Linux worker `bash -n`, `docker compose config --quiet`, and final Docker image build passed.
- Trivy scanned the final Docker image archive with the pinned CI scanner and reported zero Alpine OS and Python package vulnerabilities at High or Critical severity (scanner exit code 0).
- Local Gitleaks invocation could not mount the Windows `G:` workspace into Docker Desktop. The pinned Gitleaks history scan and `pip-audit` both passed in GitHub Actions after push.
- Existing live service was only inspected read-only: `blogpilot_app` remained healthy at `127.0.0.1:8091`; SQLite `integrity_check` returned `ok`, with 91 source items, 1 article, 1 generation job, and migration `0004_legacy_posts`. The existing named volume and `.env` were not changed. Migration `0005` was **not** applied to the live DB.
- Real Ubuntu host access, CLI installation/login, worker connectivity, real browser rendering, scheduled feed execution, and service upgrade were not performed.

## Security and execution limits

- Actual AI inference requests: **0**. Worker scripts and mock tests only; no account usage was consumed.
- Automatic AI generation: disabled. Automatic Tistory publishing: not implemented. No Tistory post, PublicHub change, or Ubuntu deployment occurred.
- The live app remains bound to loopback. Existing Compose hardening and named volume configuration were not changed.
- `pip-audit`, Gitleaks history scan, and GitHub Actions completed successfully; details are in the Git and CI section below.
- OpenAI documents a non-interactive Codex CLI mode for scripts, and documents that CLI use is subject to plan limits which vary by plan. These general documents do not establish this account's eligibility for unattended scheduled content generation: [Codex non-interactive mode](https://learn.chatgpt.com/docs/non-interactive-mode), [Using Codex with a ChatGPT plan](https://help.openai.com/en/articles/11369540-using-codex-with-your-chatgpt-plan). AI scheduling therefore remains locked off.

## Git and CI

- Implementation commit `3604e104b38e167a6e589590ab2a117cb6ba30c9` was pushed to `feature/phase-5-automation`.
- GitHub Actions [CI run 49792775648](https://github.com/bangcepslabs/BlogPilot/actions/runs/49792775648) passed. The workflow reported successful Gitleaks history scan, pip-audit, Ruff, full Pytest, Linux worker script checks, Compose configuration, Docker build, and Trivy image scan. The final image scan found zero vulnerabilities; local Trivy also returned zero High/Critical findings.
- GitHub emitted a Node.js 20 deprecation annotation for the pinned checkout and setup-python actions. It did not fail the run.
- `main` was not merged and no force push was used. No related open PR existed at push time.

## Follow-up verification

1. During a separately requested local service upgrade, take and verify a SQLite backup, apply migration `0005`, and confirm existing counts and health/status API responses.
2. Sign in to `/operations` in a real browser and inspect schedule controls, run history, worker state, and Korean status labels.
3. On the intended Ubuntu host, verify the official Codex CLI installation and login as the dedicated account, then use `--check` only. Check account policy and usage directly before considering any future AI request.
4. Leave AI scheduling disabled unless account-specific support and usage eligibility are confirmed.
