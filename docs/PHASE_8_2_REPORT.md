# Phase 8-2 — Tistory direct editor Publisher

## Scope

Base: `feature/phase-8-tistory-publisher` at `5bba726`. Work branch: `feature/phase-8-2-tistory-playwright`.

This phase adds an opt-in, one-job host Playwright worker isolated from the Docker app and Codex worker. It only enters content into the official Tistory UI; it does not save, publish, or retry. No Tistory password or browser session is stored in source, SQLite, or the report. Profile files are kept in a local OS-specific directory and excluded from Git.

## Official policy review

The Tistory Open API notice states API-based writing and editing ended and directs account owners to the editor. The current Tistory and Daum operating policies were reviewed. They contain general limits for harmful or unauthorized use but do not explicitly confirm that Playwright automation of the official editor is permitted. This is not interpreted as either a prohibition or approval. The worker is constrained to attended one-post editor entry; it stops at login/additional verification/CAPTCHA and never presses a save or public publish control. Formal permission scope remains unconfirmed.

## Implementation

- Python Playwright `1.66.0` is an optional host-only dependency in `requirements-publisher.lock`; app Docker and Codex worker images do not install Chromium.
- A persistent Chromium profile is stored outside the checkout. Windows profile ACLs and Unix `0700` permissions are applied. The worker validates the selected blog's HTTPS `/manage/newpost` URL and title field before it claims a queued request, preventing a wrong URL from consuming a job.
- The administrator can enqueue one approved and explicitly fact-checked article. The worker uses a loopback-only, bearer-authenticated API to claim it once, then reads sanitized Markdown-rendered HTML and metadata.
- Rich HTML is pasted through Chromium's clipboard into the Tistory editor iframe, rather than entered as literal HTML text. Title and body retention and major markup are checked; supported category/tag fields are filled when visible. Unsupported controls are left for administrator completion.
- SQLite stores worker heartbeat and publication task events. `PUBLISHING` is a single global queue/concurrency guard. Errors after editing begins become `PUBLISH_UNCERTAIN`; there is no automatic replay. Public URL and confirmation time are stored only after the administrator confirms the actual public page.
- The admin page distinguishes worker status from post status and contains no automated public-publish action. Headless mode is optional and does not enable unattended post publication.

## Verification record

- Existing suite at the base: 108 tests. Phase 8-2 adds eight tests covering queue eligibility, one-shot claim/completion, uncertain-result blocking, worker-token auth, safe heartbeat/status, authentication challenge detection, blog-specific editor URL validation, and value-free editor diagnostics. Latest isolated run: **116 passed**. Ruff `0.17.7`, Python compilation, and `docker compose config --quiet` passed. `pip-audit` found no known vulnerabilities in either requirements file. Gitleaks scanned the 24-commit history and current non-ignored files with no leaks.
- Built a fresh final-check image from the pinned Python 3.12.16 Alpine base. The first cached image scan found a High SQLite OS-package CVE; a no-cache rebuild applied `sqlite-libs 3.54.1-r1`. Final Trivy image scan reported **0 High/Critical** findings. This image was not deployed or substituted for the running service.
- The Phase 8-1 running app/container and database volume were not rebuilt or migrated. Migration `0008_tistory_worker` has only been exercised against isolated test databases.
- Browser check on 2026-12-17: the generic `https://www.tistory.com/manage/newpost` returned HTTP 404. The selected blog URL `https://bangceps.tistory.com/manage/newpost/?type=post&returnURL=%2Fmanage%2Fposts%2F` returned HTTP 200 but redirected to `www.tistory.com/auth/login`. The user completed manual login in the isolated Chromium profile; I closed that browser context during inspection, which interrupted the session. In a later same-run attempt, the user logged in again but the worker still detected the login page and exited before claiming the job or entering content. The user reported the repeated session interruption. I stopped further browser handling. No title, body, category, or tag was entered. Real editor input, session reuse, category/tag compatibility, rich-format paste, and Ubuntu browser operation are **not verified**.
- One earlier isolated worker run used the invalid generic URL and recorded `PUBLISH_UNCERTAIN` in the disposable test database before URL preflight was added. No Tistory editor field was found and no content was entered. The live Phase 8-1 database was not involved.
- The interactive worker now checks for a queued job before opening Chromium, waits for manual authentication in the same run, and leaves the visible browser open for inspection on interactive errors until the operator explicitly closes it. These latest changes are covered by static and Mock checks only; they have not been exercised against the live editor.
- Actual publication, policy permission confirmation, Ubuntu worker service installation, profile backup/recovery, and headless session expiry remain unverified.

## Security and external effects

Publisher token requests are restricted to loopback. The worker does not use shell commands for authentication or browser automation, does not inspect private network endpoints, and does not bypass account checks. Unexpected exception text is not logged; safe error categories are recorded. No Tistory credentials are logged. No existing Ubuntu service, database, volume, PublicHub, Immich, or Tistory post was modified. Actual Codex inference requests: 0. Public Tistory posts: 0.

## Next checks

1. If browser testing resumes, keep login and editor input in the same visible `run-once` session so the browser is not closed between authentication and entry.
2. Use the test/approved BlogPilot draft to check title, rich body, category, and tags in the official editor without saving or publishing.
3. Record actual editor compatibility only after observing the visible result; do not treat Mock tests as service verification.
4. Keep public publication as a separate user action and record its URL/time only after direct confirmation.

## Git delivery

The follow-up source and report changes are committed and pushed to `feature/phase-8-2-tistory-playwright` at `152f941abefbfa15e6268adf442f9ca33db466c4`. GitHub Actions run [49954217547](https://github.com/bangcepslabs/BlogPilot/actions/runs/49954217547) passed. Draft PR [#2](https://github.com/bangcepslabs/BlogPilot/pull/2) targets `feature/phase-8-tistory-publisher`; it has not been merged. No deployment was made.

## Follow-up verification (2026-12-17)

- Base commit: `9a5cc4bfce8e31caea1812e1b54298c3787c085f`. The dedicated Windows profile resolves to `%LOCALAPPDATA%\BlogPilot\tistory-profile`; `launch_persistent_context` is used with that exact directory. No Playwright process was using the profile before launch.
- A new `editor_diagnostics` helper records only host/path, frame names, and visible control attributes; it excludes query strings and input values. The worker now reports the HTTP response separately from the resulting URL/login state and does not claim before the title field is visible.
- In a new isolated app container on `127.0.0.1:8092` with ephemeral SQLite, migration `0008_tistory_worker` is current and one approved, fact-checked FastAPI validation article is queued. The existing `127.0.0.1:8091` app remains healthy and untouched. The visible persistent browser returned HTTP 200 but landed at `www.tistory.com/auth/login`; it is being kept open while the user completes manual login. No task has been claimed and no article text has been entered yet.
- Follow-up checks: **116 passed**, Ruff and Python compilation passed, both dependency audits reported no known vulnerabilities, the final app image scan reported zero High/Critical vulnerabilities, and Gitleaks found no secrets in the 24-commit history or current files. Actual editor input, format retention, and profile restart persistence remain pending.
- Actual Codex inference requests: 0. Public Tistory posts: 0. Ubuntu, PublicHub, Immich, and the existing production database/service were not changed.
