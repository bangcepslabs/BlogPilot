# Roadmap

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
- [ ] Keep the adapter disconnected from web routes and APScheduler until content-use scope and account credit conditions are confirmed
- [ ] Resolve a safe runtime boundary: the Windows CLI login is not available inside the existing BlogPilot container; no token cache is mounted or copied
- [ ] After manual usage review, allow at most one user-requested draft trial; stop at limits and do not buy credits or use API-key fallback

The existing Docker app remains AI-disabled. The Codex CLI adapter can run only in the same OS environment as the CLI and its ChatGPT login. No unattended generation or publishing is supported.

## Phase 3 — publishing workflow

Tistory Open API posting was discontinued per its official notice. Keep publishing manual unless a currently supported official alternative is verified. No login automation or scraping.

## Phase 4 — operations

Review backup, restore, patching, access control, and monitoring before separately authorized deployment. No production deployment occurred.
