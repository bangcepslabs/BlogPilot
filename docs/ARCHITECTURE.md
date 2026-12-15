# Architecture

## Components

- Python 3.12, FastAPI, Jinja2, and locally bundled Bootstrap 5.3.9 CSS
- SQLite, SQLAlchemy 2, Alembic
- HTTPX reads a fixed allow-list of official RSS/Atom feeds and verifies a selected source page with timeout, redirect, content-type, size, and rate limits
- APScheduler remains declared but is not wired; source collection and generation jobs are manually triggered
- Pytest, Ruff, Docker Compose
- AI: DisabledAIProvider remains the application default; MockAIProvider is test-only; CodexProvider runs only from the explicit Windows host runner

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

No authentication exists. Docker binds to loopback; do not expose the service beyond localhost until authentication is implemented. The web process does not import or execute CodexProvider.

## Data

Alembic creates `topics`, `articles`, `article_sources`, `generation_jobs`, `validation_results`, `publication_logs`, `audit_logs`, `feed_sources`, and `source_items`. Articles store SEO description, category, tags, generation time, validation status, Markdown body, and citations. Generation jobs store prompt and verified-source snapshot. Every generated/manual-imported article stays `REVIEW_PENDING`; validation findings are recorded for operator review. No publisher writes records or contacts Tistory.

## Manual generation boundary

The Docker app verifies the official source URL and stores an `AWAITING_HOST_CLI` job. The operator sees a command on the local admin page and must run `python scripts/run_codex_job.py JOB_ID` from the project root. That host script first atomically claims the job, then calls the existing CodexProvider and sends the final text back to `127.0.0.1:8091`. A claimed job cannot be run again; failures become `FAILED_NO_RETRY`. The host credentials remain in the host Codex CLI environment and are never copied into Docker. No scheduler or web endpoint directly invokes AI.

Source-page excerpts and RSS fields are untrusted data. The prompt explicitly forbids following instructions embedded in source text. The article validator compares cited URLs, version/date/CVE tokens, and recommended body length against the saved official-source snapshot; this is a review aid, not factual certification.

## Docker isolation

Compose project `blogpilot`, service/container `app`/`blogpilot_app`, dedicated bridge `blogpilot_net`, named volume `blogpilot_data`. Host port `127.0.0.1:8091` forwards to container port 8000. Runtime limits: 1 CPU, 512 MiB, 100 PIDs, JSON logs capped at 10 MiB × 3. The root filesystem is read-only except the named database volume and a small `/tmp` tmpfs. The process uses UID 999, drops all capabilities, and enables `no-new-privileges`. It has no Docker socket, privileged mode, or host networking.

The final image uses the official Python 3.12.16 Alpine 3.25 image pinned by digest. pip and setuptools are used during the build, then removed from the runtime image. The Debian Trixie candidate and its unresolved Scout finding are documented in the Phase 1-10 report. The Ubuntu path `/opt/blogpilot` is documentation only; no server was inspected or deployed.

## SIWC research boundary (design only)

Official SIWC OSS guidance documents a dynamic OAuth registration and an optional ChatGPT-plan Responses API path for open-source / locally hosted apps. This is not implemented. The current provider remains disabled; no access token, refresh token, credential table, OAuth route, external HTTP request, or scheduler inference is present. Any future design must require a validated granted usage scope, preserve distinct per-host identifiers, keep refresh ownership single-host, and have no API-key/fallback route. See [SIWC auth design](SIWC_AUTH_DESIGN.md), [credential security](AI_CREDENTIAL_SECURITY.md), and [billing guard](AI_BILLING_GUARD.md). Unattended scheduled content generation has no confirmed eligibility and remains disabled.

## Codex CLI prototype boundary

`CodexProvider` runs the official `codex exec` command directly with `shell=False`, a fresh temporary Git repository, `--sandbox read-only`, `--ephemeral`, and a bounded timeout. It verifies `codex login status` reports ChatGPT auth, filters the child environment to remove API keys and custom API origins, and returns only the saved final response. Tests mock every subprocess call. The adapter is not used by the FastAPI app or scheduler. The current Docker app has neither the Codex binary nor a ChatGPT CLI session, and no credentials are copied into Docker. See [Phase 2 Codex report](PHASE_2_CODEX_REPORT.md).
