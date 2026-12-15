# BlogPilot

BlogPilot is a local-first workflow for collecting official technology sources and preparing administrator-reviewed blog drafts. Phase 3 adds RSS/Atom collection, source verification, SQLite-backed review drafts, and a manual handoff from the Docker app to the official Codex CLI on the Windows host. The app itself never starts Codex and has no unattended generation path. There is no SIWC OAuth client, Tistory login, or publishing implementation.

## Local development

- Python 3.12.16
- FastAPI, Jinja2, local Bootstrap 5.3.9 CSS, SQLAlchemy, Alembic, SQLite
- Docker Compose project `blogpilot`
- Container `blogpilot_app`, network `blogpilot_net`, volume `blogpilot_data`
- Admin UI: `http://127.0.0.1:8091`
- Ubuntu has not been deployed.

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

The host runner uses the official CLI's existing ChatGPT login and makes no API-key or paid API fallback. Review the account's included usage, credits, and reload controls before manually running a job. The app does not know or enforce account-level billing settings. External AI in the Docker app, API fallback, automatic credit purchase, image generation, scheduled generation, automatic publishing, and Tistory publishing remain disabled. Automated source checks can flag mismatched citations, dates, CVEs, versions, or length, but they cannot certify factual correctness; every draft remains `REVIEW_PENDING`.

To prepare a Windows host for an explicitly approved manual job, install Node.js/npm, install the official [Codex CLI](https://learn.chatgpt.com/docs/codex/cli) with `npm install -g @openai/codex`, then run `codex --version`, `codex login` and choose **Sign in with ChatGPT**, and `codex login status`. Do not use API-key login. Check ChatGPT usage, purchased credits, and automatic reload before each real generation; a CLI login alone does not confirm billing conditions. Codex is intended as a coding agent. BlogPilot's prior one-off drafting trial does not establish general support for unattended or scheduled content generation.

The admin app has no authentication yet. Docker binds to `127.0.0.1`; do not expose it outside localhost. The `scripts/run_codex_job.py` host-to-container bridge is a manual, one-time job handoff and does not mount the Docker socket or copy Codex credentials into the container.

Tistory's Open API posting was discontinued; publishing remains manual. SIWC research remains preserved in the Phase 2-1 documents. See [Phase 2 Codex report](docs/PHASE_2_CODEX_REPORT.md), [Phase 2 generation report](docs/PHASE_2_CODEX_GENERATION_REPORT.md), and [Phase 3 report](docs/PHASE_3_REPORT.md).

For implementation status and the Phase 4 handoff plan, see [Development handoff](docs/DEVELOPMENT_HANDOFF.md).
