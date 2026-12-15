# Roadmap

## Phase 0 — research and scope

Environment checks and official authentication/platform research were recorded without inference or publishing. The retained `AI_AUTH_RESEARCH.md` currently displays broken character encoding and needs editorial repair before it is used for a future authentication decision.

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

## Phase 2 — AI authentication review

Recheck official SIWC/Codex eligibility, policy, token handling, account limits, and cost before any implementation. Requires a separate implementation scope. No AI provider is enabled.

## Phase 3 — publishing workflow

Tistory Open API posting was discontinued per its official notice. Keep publishing manual unless a currently supported official alternative is verified. No login automation or scraping.

## Phase 4 — operations

Review backup, restore, patching, access control, and monitoring before separately authorized deployment. No production deployment occurred.
