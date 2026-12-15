# Phase 2-1 report: SIWC eligibility and authentication design

**Date:** 2026-12-15
**Branch:** `feature/phase-2-siwc-auth` (local only)
**Base:** `8c5130c638649b565eec8cd3eecf1646322620f5`
**Scope:** official documentation review, design documents, and read-only Phase 1 regression checks.

## Result

OpenAI documents a dynamic SIWC registration and plan-usage flow for eligible open-source and locally hosted apps, and a separate self-hosted VM workflow. This is a technical match for BlogPilot's current single-user, self-hosted shape, but it does not guarantee eligibility for this account or approve unattended scheduled drafting. The OpenAI Terms also leave a material question about automatically or programmatically extracting Output. **Phase 2-2 remains blocked** until OpenAI authoritatively clarifies the scheduled workflow and the account owner confirms the credit-use and automatic-reload controls.

This phase performed no sign-in, OAuth registration, token exchange, model catalog request, inference request, account-setting change, or external service configuration. No code implementing authentication or AI requests was added.

## Environment and source-file recovery

- The working tree was clean before work. The local branch started at the same commit as `origin/feature/phase-1-foundation`: `8c5130c638649b565eec8cd3eecf1646322620f5`.
- `git ls-remote` showed no existing remote `feature/phase-2-siwc-auth` branch. Created the requested branch locally only. No commit or push was made.
- The previous `docs/AI_AUTH_RESEARCH.md` was valid UTF-8 but contained 1,237 literal ASCII question-mark characters in place of lost Korean text. The original SHA-256 was `0A207811DC1D7ACC367E5BB22E065D564C98551756DE090221E1F8E238C22566`.
- An exact copy was saved outside the repository at `C:\Users\Bang\AppData\Local\Temp\BlogPilot_AI_AUTH_RESEARCH_20261215_0A207811DC1D7ACC367E5BB22E065D564C98551756DE090221E1F8E238C22566.bak`; its SHA-256 was verified to match. The new research file is a reconstruction from current official sources, not a recovered original. Other existing Markdown files were UTF-8 readable; historical question-mark replacement in `PHASE_1_9_REPORT.md` was left untouched.

## Official documentation reviewed

Pages were opened on 2026-12-15. SIWC and account policies can change; recheck before implementation.

- [Sign in with ChatGPT overview](https://developers.openai.com/siwc)
- [Open-source plan usage](https://developers.openai.com/siwc/token-sharing-open-source)
- [Registration and sign-in](https://developers.openai.com/siwc/token-sharing-open-source/sign-in)
- [Profiles and sessions](https://developers.openai.com/siwc/token-sharing-open-source/profiles-and-sessions)
- [Models and inference](https://developers.openai.com/siwc/token-sharing-open-source/models-and-inference)
- [Self-hosted VMs](https://developers.openai.com/siwc/token-sharing-open-source/self-hosted-vms)
- [Errors and recovery](https://developers.openai.com/siwc/token-sharing-open-source/errors-and-recovery)
- [Token reference](https://developers.openai.com/siwc/token-sharing-open-source/token-reference)
- [UI/UX guidelines](https://developers.openai.com/siwc/ui-ux-guidelines)
- [Preview limitations](https://developers.openai.com/siwc/token-sharing-open-source/preview-limitations)
- [Commercial client-ID request](https://developers.openai.com/siwc/request-client-id) and [interest form](https://openai.com/form/sign-in-with-chatgpt-interest/) (read only; not submitted)
- [OpenAI Terms of Use](https://openai.com/policies/terms-of-use/)
- [Using a ChatGPT plan in other apps](https://help.openai.com/en/articles/20001542-using-your-chatgpt-plan-in-other-apps-and-sites)
- [Plus / Pro credits and reload](https://help.openai.com/en/articles/12642688-chatgpt-rate-card-plus-and-pro-plans)
- Microsoft [Credential Locker](https://learn.microsoft.com/en-us/windows/apps/develop/security/credential-locker) and [DPAPI](https://learn.microsoft.com/en-us/windows/win32/api/dpapi/nf-dpapi-cryptprotectdata) guidance

## Eligibility and policy assessment

- The OSS SIWC flow documents dynamic first-use registration with `dynamic_agent_client`, `agent_name_hint`, and a stable opaque `ext_agent_host_id`. The callback issues the client ID to retain. The OSS flow does not require a client secret or partner API key. The separate commercial client-ID flow is not the OSS registration mechanism.
- OpenAI documents locally hosted applications and a self-hosted VM workflow. OAuth completes on the computer running the browser; a loopback callback cannot reach a remote VM. The guide documents transferring the protected record over SSH and letting the VM own refresh. Each host needs a distinct persistent host ID. Ubuntu and Docker are not separately certified by name.
- Help Center material lists Plus as a plan whose eligible usage may be used by supported apps. Account, workspace, feature availability, and token scope eligibility remain unverified because no account was accessed. MIT licensing and a public repository do not by themselves guarantee admission.
- A user-requested text draft fits the documented Responses request pattern, subject to account eligibility and policy. The reviewed sources do not expressly decide whether unattended recurring blog drafts are eligible. The Terms prohibit automatically or programmatically extracting data or Output; this ambiguity requires an authoritative answer before scheduled generation.
- SIWC app usage draws on the account's plan usage. An app cap is a limit, not a separate allowance. Apps may use existing credits after included usage if separately allowed; automatic reload is a distinct control that can purchase credits. Disabling reload alone does not prevent existing credits from being used. No account controls or balances were inspected, so a zero-extra-charge guarantee cannot be made from code alone.
- The user interface should ask once before first enabling plan usage, show a clear plan-use indicator, and link to ChatGPT usage controls. Codex app-server is documented separately and was not selected; BlogPilot must never inspect or reuse Codex CLI credentials.

## Authentication design and guardrails

The design in [SIWC_AUTH_DESIGN.md](SIWC_AUTH_DESIGN.md) records the documented authorization and token endpoints, OIDC discovery, exact loopback URI behavior, state/nonce/PKCE validation, required granted scopes, fixed Responses API path, preview request restrictions, rotating refresh ownership, and fail-closed error handling. It explicitly excludes ChatGPT `backend-api`, API keys, silent retries, paid fallback, and Codex credential reuse.

Credential storage remains a proposal. Windows DPAPI is tied to the authorized user and machine and is not portable to Ubuntu. A future VM deployment needs a separately selected and tested protected secret store; plaintext `.env`, build args, logs, status APIs, and shared staging paths are disallowed. No credential material was created.

## Verification performed

### Regression checks

- Docker Compose configuration validation: `docker compose config --quiet` passed.
- Python 3.12.16 container, network disabled, read-only repository mount: `python -m pytest -p no:cacheprovider` passed **21 tests** in 4.24 seconds.
- Ruff passed with `ruff check --no-cache` after copying source to a temporary in-container directory and normalizing executable mode. The first read-only-mount attempt could not write Ruff's cache. A second attempt without cache reported `EXE002` because Docker Desktop exposed Windows-mounted files as executable; the checked-in Git modes are `100644`. The final check did not suppress the rule and passed against mode-normalized temporary copies.
- No application or test source code changed; these checks cover the unchanged Phase 1 code.

### Existing local runtime (read only)

The existing `blogpilot_app` container was inspected and queried without restart or recreation:

- Container ID: `0db674073fef9e2452049c1405a5023bc281b0b10a6b8cb6aa37d8547861a126`; restart count 0; running and healthy.
- Image ID: `sha256:3ccab8fdd1a582d60a0fbb09367ca4fce43d25fcd566fffc43bbf7388ecae864`; Python 3.12.16; process user `app` (UID 999).
- Compose resource names: `blogpilot_net`, `blogpilot_data`; container uses 1 CPU, 512 MiB memory, 100 PIDs, no privileged mode, no host network, no Docker socket mount, and binds host port 8091 to `127.0.0.1`.
- `GET /`, `/health`, `/ready`, and `/api/v1/system/status` each returned HTTP 200. Health and readiness returned `ok` / `ready` with database `ok`. System status reported service/database OK, AI disabled, scheduler false, auto-publish false, and external AI false. A search for access/refresh token names, `DATABASE_URL`, `/srv/blogpilot`, and `secret` found no sensitive values or internal path in the status response. The root HTML contained no external URLs.
- Browser rendering was not part of this research-only phase; no browser verification is claimed.
- The selected local Docker context showed no PublicHub-named containers, networks, or volumes. This is a local-context observation only; it does not establish the state of other Docker contexts or any Ubuntu server.

No database writes, volume changes, container restarts, image builds, or security scans were needed for this documentation-only phase.

## Files changed

- Updated: `README.md`, `docs/AI_AUTH_RESEARCH.md` (reconstructed; see backup note), `docs/ARCHITECTURE.md`, `docs/ROADMAP.md`, `docs/SECURITY.md`.
- Added: `docs/SIWC_ELIGIBILITY.md`, `docs/SIWC_AUTH_DESIGN.md`, `docs/AI_BILLING_GUARD.md`, `docs/AI_CREDENTIAL_SECURITY.md`, `docs/PHASE_2_1_REPORT.md`.
- Application code, tests, Docker configuration, database, and existing data were not changed.

## Restricted actions and counts

- AI inference requests: **0**.
- OAuth sign-ins, registrations, authorization-code exchanges, refreshes, and token revocations: **0**.
- Model-list API requests: **0**.
- API key creation, paid API use, payment or credit setting changes: **0**.
- Tistory logins and posts: **0**.
- PublicHub resource changes, Ubuntu server access, deployment, commit, push, and merge: **0**.

## Phase 2-2 decision

**Not eligible to proceed yet.** First obtain authoritative clarification about unattended scheduled drafting under the SIWC preview and Terms, then separately confirm account-level credit use and automatic reload are off and that use of included plan allowance is acceptable. These checks may require user-account actions; they were deliberately not performed here. Authentication and inference implementation remain out of scope until a later phase is authorized.
