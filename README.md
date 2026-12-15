# BlogPilot

BlogPilot is a local-first foundation for administrator-reviewed blog drafts. Phase 1 contains a status dashboard, health/readiness endpoints, SQLite schema, and disabled/mock provider abstractions. Phase 2 adds a standalone Codex CLI subprocess adapter for isolated experiments; it is not connected to the admin routes or scheduler. There is no SIWC OAuth client, Tistory login, or publishing implementation.

## Local development

- Python 3.12.16
- FastAPI, Jinja2, local Bootstrap 5.3.9 CSS, SQLAlchemy, Alembic, SQLite
- Docker Compose project `blogpilot`
- Container `blogpilot_app`, network `blogpilot_net`, volume `blogpilot_data`
- Admin UI: `http://127.0.0.1:8091`
- Ubuntu path `/opt/blogpilot` is documentation only; nothing has been deployed.

```powershell
Copy-Item .env.example .env
docker compose up --build -d
docker compose ps
Invoke-WebRequest http://127.0.0.1:8091/health
docker compose logs --tail 100 app
```

The app binds to loopback and runs non-root with a read-only root filesystem, resource/PID limits, dropped capabilities, and rotating JSON logs. Bootstrap CSS is bundled locally with an integrity hash, so the dashboard does not need a CDN request. The named database volume survives container recreation. `docker compose down` preserves the volume; never use system-wide prune commands.

## Test and lint

The current Alpine runtime image contains Pytest and Ruff, but omits pip and setuptools after installation to reduce runtime tooling. Tests can run offline:

```powershell
docker run --rm --network none --read-only --tmpfs /tmp:size=128m,mode=1777 `
  --mount "type=bind,source=${PWD}\tests,target=/tmp/tests,readonly" `
  blogpilot-app pytest -q -p no:cacheprovider /tmp/tests
```

Run Ruff from a Python 3.12 development environment with `ruff check app tests migrations` and `ruff format --check app tests migrations`. Pinned dependencies are in `requirements.lock`. Verification details are in [Phase 1-10 report](docs/PHASE_1_10_REPORT.md).

## Routes and safeguards

- `/`: local system dashboard, including live database readiness
- `/health`: process health
- `/ready`: database readiness
- `/api/v1/system/status`: safe operational flags only

AI defaults to disabled. The mock provider is accepted only when `APP_ENV=test`. `CodexProvider` requires the co-located official CLI to report ChatGPT authentication, strips API-key and custom API endpoint variables from its child environment, and runs once in a temporary read-only Git workspace. It has no automatic retry and returns only the final response file. The adapter is not exposed through the app, and the current Docker app does not contain Codex CLI or its login state. External AI, paid API, fallback, automatic credit purchase, image generation, and auto-publishing settings fail closed. The admin app has no authentication yet; do not expose it outside localhost.

Tistory's Open API posting was discontinued; publishing remains manual unless a supported official alternative is verified. SIWC research remains preserved in the Phase 2-1 documents. Codex CLI is the current prototype direction, but no real generation is enabled until blog-drafting support and account usage/credit conditions are confirmed. Keep scheduled generation disabled. See [Phase 2 Codex report](docs/PHASE_2_CODEX_REPORT.md).
