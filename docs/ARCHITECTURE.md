# Architecture

## Components

- Python 3.12, FastAPI, Jinja2, and locally bundled Bootstrap 5.3.9 CSS
- SQLite, SQLAlchemy 2, Alembic
- HTTPX reads a fixed allow-list of official RSS/Atom feeds and verifies a selected source page with timeout, redirect, content-type, size, and rate limits
- APScheduler runs configured RSS collection and scheduled generation-slot jobs; both are disabled until persisted administrator settings enable them. Scheduled generation registers only one bounded, idempotent host-worker job.
- Pytest, Ruff, Docker Compose
- AI: the Docker app never runs Codex. The isolated host Worker uses the official Codex CLI and existing ChatGPT login; a durable reservation, daily cap, single active job, authentication check, and fail-closed no-retry handling guard each request.

## Routes

- `GET /`: local status page; executes `SELECT 1` and shows service/database status and disabled features
- `GET /health`: process liveness
- `GET /ready`: executes `SELECT 1` against the configured database
- `GET /api/v1/system/status`: version and safe feature flags only
- `GET /api/v1/sources` and `/api/v1/sources/{id}`: source list/detail
- `POST /api/v1/sources/collect` and `/api/v1/sources/manual`: explicit collection/manual source entry
- `POST /api/v1/generation-jobs`: verifies an official source and saves a prompt job without calling AI
- `POST /api/v1/generation-jobs/{id}/claim`: one-time transition used by the manually run host script
- `POST /api/v1/generation-jobs/{id}/complete`: validates metadata/citations and stores a review-pending article
- `GET /api/v1/articles` and `/api/v1/articles/{id}`: article list/detail

Admin routes use the local administrator session and CSRF protections. Docker binds to loopback. The web process does not import or execute CodexProvider.

## Data

Articles store SEO description, category, tags, generation time, validation status, Markdown body, and citations. Generation jobs store prompt and verified-source snapshot. Without opt-in automated approval, generated articles stay `REVIEW_PENDING`. With opt-in enabled, a clean structured evidence result can move an article to `APPROVED` and record `AUTO_APPROVED_AUTOMATED`; this never writes `fact_checked_at`. Other results stay in review. Publisher writes only local queue/history state and uses the official editor UI for attended entry; it does not save or publish to Tistory.

## Host generation boundary

Manual jobs can be claimed with `python scripts/run_codex_job.py JOB_ID`. When the persisted scheduler and worker-queue settings are enabled, the scheduler selects an eligible source and the host `--watch` Worker polls and claims its approved job without a per-job dashboard action. Both use the same single-claim and request-reservation path. The host credentials remain in the host Codex CLI environment and are never copied into Docker.

Source-page excerpts and RSS fields are untrusted data. The prompt explicitly forbids following instructions embedded in source text. The article validator compares cited URLs, version/date/CVE tokens, and recommended body length against the saved official-source snapshot; this is a review aid, not factual certification.

## Docker isolation

Compose project `blogpilot`, service/container `app`/`blogpilot_app`, dedicated bridge `blogpilot_net`, named volume `blogpilot_data`. Host port `127.0.0.1:8091` forwards to container port 8000. Runtime limits: 1 CPU, 512 MiB, 100 PIDs, JSON logs capped at 10 MiB × 3. The root filesystem is read-only except the named database volume and a small `/tmp` tmpfs. The process uses UID 999, drops all capabilities, and enables `no-new-privileges`. It has no Docker socket, privileged mode, or host networking.

The final image uses the official Python 3.12.16 Alpine 3.25 image pinned by digest. pip and setuptools are used during the build, then removed from the runtime image. The Debian Trixie candidate and its unresolved Scout finding are documented in the Phase 1-10 report. The Ubuntu path `/opt/blogpilot` is documentation only; no server was inspected or deployed.

## SIWC research boundary (design only)

Official SIWC OSS guidance documents a dynamic OAuth registration and an optional ChatGPT-plan Responses API path for open-source / locally hosted apps. This is not implemented. The current provider remains disabled; no access token, refresh token, credential table, OAuth route, external HTTP request, or scheduler inference is present. Any future design must require a validated granted usage scope, preserve distinct per-host identifiers, keep refresh ownership single-host, and have no API-key/fallback route. See [SIWC auth design](SIWC_AUTH_DESIGN.md), [credential security](AI_CREDENTIAL_SECURITY.md), and [billing guard](AI_BILLING_GUARD.md). Unattended scheduled content generation has no confirmed eligibility and remains disabled.

## Codex CLI prototype boundary

`CodexProvider` runs the official `codex exec` command directly with `shell=False`, a fresh temporary Git repository, `--sandbox read-only`, `--ephemeral`, and a bounded timeout. It verifies `codex login status` reports ChatGPT auth, filters the child environment to remove API keys and custom API origins, and returns only the saved final response. Tests mock every subprocess call. The adapter is not used by the FastAPI app or scheduler. The current Docker app has neither the Codex binary nor a ChatGPT CLI session, and no credentials are copied into Docker. See [Phase 2 Codex report](PHASE_2_CODEX_REPORT.md).
