# Ubuntu operation guide (preparation only)

This guide describes a future single-host setup. It was not applied to an Ubuntu host. Do not expose BlogPilot outside loopback: Compose publishes the admin app at `127.0.0.1:8091`. Keep the existing `blogpilot_data` volume for SQLite. The app container runs as a non-root user with a read-only root filesystem, resource limits, and JSON log rotation (`10m`, three files); Compose uses `restart: unless-stopped` and a healthcheck.

## Collection scheduler

The scheduler configuration is stored in SQLite and survives app restarts. It starts disabled, uses `Asia/Seoul`, and defaults to 06:00 and 18:00. Sign in to the local admin UI and open `/operations` to edit times and enable or disable feed collection. Collection and recommendation scoring are one schedule. Scheduled runs store their start/end time, result counts, and a short failure category. Duplicate slot keys are ignored. A process restart marks an unfinished collection as failed; a later scheduled slot can still run.

The schedule only collects configured official feeds and computes scores for new sources. It does not create `GenerationJob` records, invoke Codex, publish articles, or create images. AI scheduling is deliberately locked off. OpenAI documents a non-interactive Codex CLI mode for scripts and CI, but those documents do not confirm that unattended scheduled blog-content generation is covered for this account or plan. Codex usage is plan-limited and varies by plan. Keep AI scheduling off unless the account owner separately verifies the applicable terms, plan, and usage allowance.

## Dedicated worker account

Install the repository and Python 3.12 under `/opt/blogpilot`. Create a dedicated `blogpilot` service account with no interactive login; do not add it to the Docker group. The app container already runs as a non-root user. Run the host CLI worker only as this dedicated account. Restrict the worker environment file to `root:blogpilot` with mode `0640`; it contains `BLOGPILOT_WORKER_TOKEN` and must stay outside Git. Do not pass API keys or Codex credentials into the container.

The worker uses the official Codex CLI, `shell=False`, the read-only sandbox, and a 180-second timeout. It resolves `codex` through `PATH`, or uses the absolute path in `BLOGPILOT_CODEX_CLI`. Set `CODEX_HOME` to the persistent systemd state directory so the service account's official ChatGPT CLI login survives restarts. Complete the interactive Codex login as that same service account before enabling any manual job. Run the check mode to report CLI/authentication availability; check mode sends no generation request:

```sh
sudo -u blogpilot env \
  CODEX_HOME=/var/lib/blogpilot-worker/codex \
  BLOGPILOT_WORKER_TOKEN='(read from the protected local environment file)' \
  BLOGPILOT_CODEX_CLI=/usr/local/bin/codex \
  bash /opt/blogpilot/scripts/run_codex_job_linux.sh --check
```

The token placeholder above is explanatory, not a value to copy. Prefer loading it from the protected environment file instead of putting it in shell history. The wrapper accepts `--check` or one explicit numeric job ID; it does not poll the queue. It rejects non-loopback app URLs.

## systemd one-shot worker

`deploy/systemd/blogpilot-codex@.service` is a reviewable example. Install it only after checking local paths and permissions. It requires a manual instance ID, e.g. `blogpilot-codex@123.service`; it is not enabled at boot and it is not a queue poller. `Restart=on-failure` can restart the process, but the job claim is one-time and a request reservation is committed before Codex starts. If the previous request may have reached Codex, another claim is rejected and no automatic retry is sent. An unfinished job after an app restart is marked `FAILED_NO_RETRY`. If only the host worker died and the app still shows a running job, inspect it in `/operations` and use the explicit “mark uncertain failed” action only after confirming the old process has stopped.

The unit runs as `blogpilot`, uses a private temporary directory, a restrictive umask, `NoNewPrivileges`, `ProtectSystem=strict`, `ProtectHome`, and a writable state directory only for Codex authentication. The app remains responsible for scheduled feed collection inside Docker; no separate collection worker is required.

## Credentials and file permissions

- Keep `ADMIN_PASSWORD_HASH`, `APP_SESSION_SECRET`, and `WORKER_TOKEN` in the ignored local `.env` or a root-managed secret file. Never put plaintext passwords, OAuth files, or tokens in Git, Docker image layers, command-line arguments, or logs.
- Create the admin values with `scripts/create_admin_secrets.py`; protect the resulting environment file as `0600` for the app owner or `0640` for root plus the dedicated group as appropriate.
- Log in to Codex CLI as `blogpilot` with its persistent `CODEX_HOME`. Do not copy a developer's Codex home directory or tokens onto the server. The app does not mount the Docker socket and the host worker does not use an API-key fallback.
- Keep admin port 8091 on loopback. Do not add a reverse proxy or public firewall rule as part of this guide.

## Logs, disk, backups, and recovery

Compose already caps the app's JSON logs at three 10 MiB files. The systemd worker writes to journald and does not log prompts, generated output, authorization headers, CLI stdout/stderr, or exception text. On an eventual host, configure a journald disk quota through the host's normal administration process, monitor the Docker data root and SQLite volume, and alert before disk exhaustion. This repository does not set a global host log policy or automatically delete SQLite records. Keep an offline, tested SQLite backup procedure and verify `PRAGMA integrity_check` before considering recovery complete.

On restart, the app rebuilds Cron jobs from the database configuration. APScheduler jobs are single-instance and coalesced; a persistent unique key prevents a scheduled slot from running twice. A task whose outcome is ambiguous is recorded as failed and is not automatically retried. Review the operation page before manually starting another job.

## Status API and HomePilot boundary

`GET /api/v1/system/status` keeps its existing fields and adds only service/DB health, collection schedule state and times, last/next collection times, pending count, current generation state, last success/failure times, daily reserved request count/limit, and worker online/offline/paused state. It never returns passwords, bearer tokens, prompts, raw worker error text, or internal logs. Health and readiness responses remain small. The status API is read-only; no HomePilot, Discord, or Kakao integration is included.

## Codex references

- [Codex non-interactive mode](https://learn.chatgpt.com/docs/non-interactive-mode) describes running Codex from scripts such as CI jobs.
- [Using Codex with a ChatGPT plan](https://help.openai.com/en/articles/11369540-using-codex-with-your-chatgpt-plan) explains that CLI activity uses plan limits and that limits vary. It does not establish this account's allowance or authorize unattended content-generation schedules.

Before any future Ubuntu deployment, separately review the current Docker configuration, host firewall, backup restore, filesystem ownership, service unit, account usage settings, and security scan results. No deployment is authorized or performed by this guide.
