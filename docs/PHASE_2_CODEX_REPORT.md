# BlogPilot Phase 2 — Codex CLI report

**Status date:** 2026-12-16
**Branch:** `feature/phase-2-siwc-auth`

## Result

The SIWC OAuth implementation remains on hold. BlogPilot includes an isolated, read-only `CodexProvider`, but it is not wired into the Docker app or scheduler. On 2026-12-15, after the account owner confirmed that included Codex usage was sufficient, the credit balance was zero, and automatic reload was off, one manually requested FastAPI health-check draft was generated with the ChatGPT-authenticated Codex CLI. The user supplied the account checks; the agent did not inspect or change account settings. The draft is at `drafts/fastapi-health-check-api-2026-12-15.md`.

## Runtime and safeguards

- Codex CLI: `0.178.0-alpha.5`; `codex login status` reported `Logged in using ChatGPT`.
- The single `codex exec` returned exit code 0 in 18.72 seconds. There were no retries or subsequent generation requests.
- `CodexProvider` uses `subprocess` with `shell=False`, a fresh temporary Git workspace, `--ephemeral`, and the read-only sandbox. It checks ChatGPT login before invoking `codex exec`, filters API-key and custom API endpoint variables, applies a timeout, and reads the saved final response only.
- The authentication preflight was corrected to read stdout and stderr because this CLI writes the login result to stderr. The actual successful run also exposed cp949 decoding warnings; subprocess output capture now explicitly uses UTF-8 with replacement handling. Regression tests cover both behaviors.
- The generated draft was manually edited to follow the requested Korean `~한다` style and remove unsupported setup claims. Its embedded sample was not independently executed as part of Phase 2; that verification is recorded in the Phase 3 report.
- OpenAI documents Codex access through supported ChatGPT plans and separately documents flexible credits. Account limits and billing controls remain account-specific. See [Codex plan usage](https://help.openai.com/en/articles/11369540-using-codex-with-your-chatgpt-plan) and [credits](https://help.openai.com/en/articles/12642688-using-credits-for-flexible-usage-in-chatgpt-personal-plans).

## Tests

- Python 3.12.16 container: 29 tests passed.
- The draft’s two Python code blocks were extracted from the Markdown and tested in a disposable, network-disabled Python 3.12 container: 1 test passed.
- Ruff: the project’s configured default rules passed. The first bind-mounted run also raised EXE002 because Windows-mounted files appear executable to Linux; that filesystem metadata does not match the tracked Git file mode. A separate real lint finding (`import *`) was corrected to an explicit model-registration import and lint passed afterward.
- GitHub Actions also runs Ruff, pip-audit, Docker build, and a Trivy High/Critical scan.
- The provider is not exposed through the web dashboard and no unattended generation path is enabled.

## Restricted actions

- Codex model requests: **1** (manual draft request only).
- API key or paid API fallback: **0**.
- Credit purchase or automatic reload change: **0**.
- OAuth login/token exchange: **0**.
- Tistory login or publishing: **0**.
- PublicHub changes or production deployment: **0**.
- Commit, push, or merge: **0** (prior to this Phase 2 completion work).
