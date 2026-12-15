# Phase 1-9 ? execution verification report

Date: 2026-12-15 (Asia/Seoul)
Workspace: `F:\BlogPilot`
Branch: `feature/phase-1-foundation` (no commit/push/merge)
Remote `main` and local HEAD at start: `c94a2b288ffd7fffae2e943816c5e95df4897106`.

## Docker before/after and PublicHub boundary

- Docker daemon responded. Engine 29.7.2 (Linux/amd64, Docker Desktop 4.88.1); Compose 5.4.0.
- Before: no containers; only built-in `bridge`, `host`, `none` networks; no volumes. No PublicHub container/resource was visible in this selected Docker context. BlogPilot names were unused.
- Port 8091 had no listening socket before startup.
- After: only added BlogPilot `blogpilot_app`, dedicated `blogpilot_net`, and named volume `blogpilot_data`; no PublicHub resource existed to compare. This local inventory cannot establish PublicHub's state in another Docker context or on Ubuntu.
- Container ID after final recreate: see live `docker inspect`; status healthy, restart count 0.

## Build and running container

- Dockerfile base: `python:3.12.16-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016`.
- Image build succeeded; Python reports `3.12.16`, UID/GID `999(app)`, `pip check`: no broken requirements.
- CPU limit 1.0; memory 536,870,912 bytes; PID limit 100; logs `json-file`, max-size 10m, max-file 3.
- Host port binding `127.0.0.1:8091` ? container 8000; `blogpilot_net`; `blogpilot_data` mounted at `/srv/blogpilot/data`.
- Privileged false, cap drop ALL, read-only root, no Docker socket, no host network. Healthcheck `healthy`.
- `docker compose config --quiet` passed. The Dockerfile applies Debian package updates during build.

## HTTP/API and UI

| GET | HTTP | Observed core result |
|---|---:|---|
| `/` | 200 | BlogPilot admin status HTML |
| `/health` | 200 | `{"status":"ok"}` |
| `/ready` | 200 | `{"status":"ready","database":"ok"}` |
| `/api/v1/system/status` | 200 | service/database ok; AI disabled; scheduler, auto-publish, external AI false |

Status JSON did not contain token, secret, internal data path, or full environment values. An earlier UI render exposed question-mark replacement in a separator; it was changed to ASCII. The final browser-control attempt was stopped by the user pressing Escape, so the final page refresh/visual render is **not verified**. HTTP root response is verified.

## Python 3.12 tests and requirements mapping

Tests were run inside Python 3.12.16 containers with `--network none`, read-only root and temporary `/tmp`. Result: **18 passed, 0 failed**. Ruff check and format check passed with project `pyproject.toml` loaded. The suite emits no Starlette/httpx deprecation warning after adding `httpx2==2.18.1` to the lock. Root cause was Starlette 1.10's `TestClient` fallback to plain `httpx`; its documented preferred client is `httpx2`. This dependency change was tested in the full suite.

| Requirement | Test(s) |
|---|---|
| Application starts | `test_application_starts` |
| Health | `test_health` |
| Readiness and DB failure | `test_ready`, `test_readiness_fails_when_database_fails` |
| System status and secret non-disclosure | `test_system_status_is_safe` |
| Admin HTML | `test_admin_dashboard_renders` |
| Data save/read | `test_article_data_can_be_saved_and_read` |
| Alembic migration | `test_alembic_upgrade_downgrade_upgrade` using isolated `tmp_path` DB |
| Mock and disabled provider | `test_mock_provider_works_without_network`, `test_disabled_provider_blocks_generation` |
| Outbound network blocked | `test_application_and_providers_do_not_open_external_connections`; suite container has `--network none` |
| Paid API, fallback, auto-credit, auto-publish, image generation, unsupported provider | Seven parametrized cases of `test_unsafe_configuration_is_rejected` |

18 cases total; one parametrized function contributes 7 cases.

## SQLite volume persistence

Inserted only test row `PHASE1_9_PERSISTENCE_20261215` (temporary title/body) into the BlogPilot volume, confirmed its ID was 1, recreated `blogpilot_app` without removing the volume, re-read the same ID from the same `blogpilot_data` volume, then deleted exactly the temporary row. Delete count 1. The volume was retained. No downgrade ran against this volume; downgrade was covered only in the test's temporary DB.

## Dependency, image and source scan

- `pip-audit -r requirements.lock`: no known Python package vulnerabilities; advisory lookup succeeded.
- Docker Scout initially reported 8 Critical and 59 High findings on old Bookworm base. Updated to pinned Python 3.12.16 slim-trixie and applied Debian security updates, then rescanned final image (165 packages): 0 Critical, 1 High, 6 Medium, 28 Low. Remaining High is CVE-2026-148636 for Debian `perl-base`, with no fixed version reported; unresolved. Thus image scan is not clean.
- `gitleaks`, `trivy`, `grype`, `syft`, and standalone `pip-audit` were initially absent; `pip-audit` was installed in a disposable `%TEMP%` venv. Docker Scout was available. No paid account/service was used.
- Git tracks only upstream `LICENSE` at this point; `.env` is confirmed ignored. Pattern scan over working tree found no API/token-like strings. This is not a full secret-scanner equivalence.
- GitHub Actions reviewed: read-only contents permission; checkout/setup-python pinned to verified upstream action SHAs.

## Limits, side effects and counts

- PublicHub files/resources: none changed. No PublicHub resources were visible in the selected Docker context before or after.
- Actual OpenAI AI inference: **0**. OAuth/token exchange: **0**.
- Tistory logins/posts: **0**. Ubuntu deployment: **0**.
- Git commit/push/merge: **0**.
- BlogPilot container, network, and volume were created and remain running for local use. 8091 is currently bound to loopback.
- Browser visual verification of final build: unverified after UI tool was stopped by user.
- Image High CVE remains unresolved; Docker Scout reports no fix. PublicHub on any other Docker context and Ubuntu server were not checked.

## Changed working files

`README.md`, `.dockerignore`, `.env.example`, `.gitignore`, `.github/workflows/ci.yml`, `Dockerfile`, `docker-compose.yml`, `pyproject.toml`, `requirements.lock`, `alembic.ini`; `app/__init__.py`, `app/main.py`, `app/api/{__init__.py,routes.py}`, `app/core/{__init__.py,config.py}`, `app/db/{__init__.py,session.py}`, `app/models/{__init__.py,article.py,records.py}`, `app/repositories/__init__.py`, `app/schemas/{__init__.py,system.py}`, `app/services/__init__.py`, `app/services/ai/{__init__.py,providers.py}`, `app/services/{publishing,research,validation}/__init__.py`, `app/templates/index.html`, `app/static/app.css`; `migrations/env.py`, `migrations/script.py.mako`, `migrations/versions/0001_initial.py`; `tests/conftest.py`, `tests/test_app.py`; `docs/{AI_AUTH_RESEARCH.md,ARCHITECTURE.md,PHASE_0_REPORT.md,PHASE_1_REPORT.md,PHASE_1_9_REPORT.md,ROADMAP.md,SECURITY.md}`. `LICENSE` is unchanged. `.env` is ignored and not tracked.

## Completion decision

The local application, container runtime, APIs, tests, migration, and volume persistence are verified. **Phase 1 is not marked fully complete** because the final Docker image still has one High finding without a listed fix and final browser visual verification was stopped. No inference/publishing functionality was added. Reassess the OS CVE against vendor guidance and rerun the browser check before declaring security verification complete.
