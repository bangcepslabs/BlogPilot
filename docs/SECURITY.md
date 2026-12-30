# Security baseline and Phase 1-10 verification

## Application controls

- `.env`, credential files, SQLite files and sidecars, logs, backups, and evidence/screenshot folders are ignored by Git. `.env.example` contains only safe local settings.
- The Docker app does not run an AI provider. An isolated host Worker invokes only the official Codex CLI with its existing ChatGPT login, a read-only sandbox, `shell=False`, and a timeout; API-key and paid API fallback are not implemented.
- Scheduled generation and automatic approval are persisted opt-ins with daily/concurrency limits and durable authentication, quota, and failure stops. Automatic approval is not recorded as a human fact-check.
- Tistory Open API posting is discontinued. The isolated Playwright Publisher only enters an approved article in the official editor; save and publication are not automated. Login challenges stop work, and ambiguous attempts are not retried.
- The service binds to `127.0.0.1:8091`; administrator sessions and CSRF protection are implemented. Keep the service loopback-only.
- Container runs as UID 999 with a read-only root filesystem, all capabilities dropped, `no-new-privileges`, 1 CPU, 512 MiB memory, 100 PIDs, and 10 MiB × 3 rotating JSON logs. Its network and named data volume are BlogPilot-only. Docker socket is absent; privileged mode and host networking are disabled.
- Bootstrap 5.3.9 CSS is bundled locally, pinned with the official integrity hash, and carries its MIT license. The dashboard makes no external asset requests.
- GitHub Actions uses `contents: read`; checkout and setup-python actions are pinned to verified commit SHAs. CI runs Ruff, Pytest, pip-audit, Compose config validation, Docker build, and a Trivy High/Critical gate using a scanner image pinned by digest.

## Phase 1-10 scan results

- Final image: `python:3.12.16-alpine3.25@sha256:bc21b0346f531d55bcf3759f1f03df668fa0f0ba6bb1f5fa50f395f9dd680ea7`, with Alpine security updates applied. Docker Scout reports 0 Critical, 0 High, 0 Medium, 0 Low. Trivy's latest downloaded DB reports no High/Critical findings; scan exit code 0.
- `pip-audit -r requirements.lock`: no known vulnerabilities; advisory lookup completed successfully. pip and setuptools are build-only and removed from the runtime image.
- Trixie candidate Scout scan: 0 Critical, 1 High, 1 Medium, 27 Low. The High is CVE-2026-148636 mapped to Debian source package `perl`; the installed binary package is essential `perl-base` 5.40.1-6+deb13u1. Do not remove it. The Debian tracker lists no fix for Trixie.
- Current Trixie image contains `/usr/bin/perl`, but `CPAN::Meta::YAML` is not installed (`perl -MCPAN::Meta::YAML` fails and no module file exists). BlogPilot code has no Perl execution/use. These facts narrow runtime exposure but do not make the Debian source-package finding a scanner false positive or a clean result.
- Git secret inspection: see [Phase 1-10 report](PHASE_1_10_REPORT.md). No real `.env`, key/token files, DB, log, or test fixture is intended for Git.
- Unit/regression tests run with `--network none`; network tests use `httpx.MockTransport`. The live feed smoke test used a disposable container, temporary in-memory SQLite, and only the seven fixed official feeds.

## Historical Phase 3 network and AI boundary

The following bullets record the state at the end of Phase 3; they are not current implementation claims.

- Feed collection is a manual request, not scheduled. It makes no more than one request per configured feed per run, uses a persistent five-minute cooldown, 10-second timeout, HTTPS host allow-list, three-redirect cap, and 2 MB response cap. Only RSS/Atom entries with an approved official HTTPS URL are saved; unique URL constraints prevent repeat records.
- The selected source page is fetched again before a generation job is created. Redirect destinations must remain on the configured publisher host; response time and size are bounded. Page/RSS contents are plain, untrusted evidence and never passed to a shell or evaluated as markup.
- The FastAPI process does not import or invoke CodexProvider. It stores an `AWAITING_HOST_CLI` prompt. A host script claims each job once, calls the official Codex CLI only when an operator manually runs it, and returns the result to the loopback app. There is no automatic retry, API key, paid API fallback, background job, or scheduler path.
- Generated and manually imported articles remain `REVIEW_PENDING`. The validator checks approved citation URLs and compares date/version/CVE text to the captured official-source evidence. Passing these checks is not factual verification; an administrator must review each draft.
- The one actual Codex inference is recorded in the Phase 2 generation report. Phase 3 made **zero** Codex/AI inference requests, OAuth exchanges, Tistory logins, or posts. The account owner confirmed included usage was sufficient, credit balance was zero, and auto reload was off before the Phase 2 test; the agent did not inspect or change account settings.
- The host-to-app script connects only to `127.0.0.1:8091`; no Docker socket, CLI auth cache, or credentials are mounted/copied. This local API has no authentication, so localhost binding remains mandatory.

## Scope limits

No PublicHub container/resource was visible in the selected local Docker context before or after. This says nothing about other Docker contexts or the Ubuntu server. Ubuntu was not accessed. No AI inference, OAuth exchange, paid API call, Tistory login/post, or production deployment occurred. Phase 1 completion and Git publish decision are in the Phase 1-10 report.

## SIWC research boundary (2026-12-15)

- SIWC registration, scope, session, refresh, model, inference, preview limitations, and the self-hosted VM pattern were reviewed from current official documentation. This was research/design only; no client ID was registered and no OAuth or API request was made.
- The use of OAuth plan access with a recurring unattended blog scheduler is unresolved. A documented HTTP Responses route and preview exclusion of `background` do not conclusively answer whether scheduled requests are allowed. Keep scheduler and AI disabled until clarified.
- ChatGPT account-level settings control app usage limits, permission to use credits after included limits, and automatic reload. The app cannot guarantee zero extra cost from code alone. For the single Phase 2 test the owner confirmed included usage was sufficient, no purchased credits remained, and automatic reload was off; the agent did not open or change these account settings.
- Any future credential design must follow the documented owner-only local storage and single-host refresh ownership; no credentials currently exist in BlogPilot. Windows DPAPI ciphertext is not portable to Ubuntu. Use a separately protected transfer channel and server-side secret store; the Ubuntu key-storage design remains untested.
- See [eligibility](SIWC_ELIGIBILITY.md), [auth design](SIWC_AUTH_DESIGN.md), [billing guard](AI_BILLING_GUARD.md), and [credential security](AI_CREDENTIAL_SECURITY.md).

## Codex CLI subprocess prototype (2026-12-15)

- The official Codex CLI is installed on the Windows development host and reports ChatGPT authentication. The CLI auth cache is not inspected, copied, mounted in Docker, or logged.
- The subprocess adapter requires ChatGPT auth at invocation time, removes API keys and custom API-origin variables from the child environment, uses a fresh temporary Git repo, `--sandbox read-only`, ephemeral execution, and a finite timeout. It launches no retry and does not expose progress/error output to the caller.
- The adapter is not imported by FastAPI routes, a worker service, or APScheduler. The Docker web app can only prepare and claim a job; the operator manually runs the host script which invokes the provider.
- Codex tasks consume plan usage; if purchased credits are available, Codex may use them after included limits. Check the account controls before each manual run; do not accept a purchase or paid reset.
- See [Phase 2 Codex report](PHASE_2_CODEX_REPORT.md) for official source review, tests, runtime boundary, and remaining issues.

## Phase 3 verification

Live feed and UI/test results, scanner status, PublicHub context, data-volume migration, and remaining limitations are recorded in [Phase 3 report](PHASE_3_REPORT.md).
