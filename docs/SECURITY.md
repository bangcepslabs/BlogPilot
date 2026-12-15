# Security baseline and Phase 1-10 verification

## Application controls

- `.env`, credential files, SQLite files and sidecars, logs, backups, and evidence/screenshot folders are ignored by Git. `.env.example` contains only safe local settings.
- Provider configuration accepts `disabled` or `mock`; `mock` is rejected unless `APP_ENV=test`.
- External AI, paid APIs, fallback, automatic credit purchase, image generation, and auto-publishing flags fail closed.
- No OAuth client/token storage, external AI HTTP integration, Tistory login, or publishing implementation exists.
- The service binds to `127.0.0.1:8091`; authentication has not been implemented, so do not expose it publicly.
- Container runs as UID 999 with a read-only root filesystem, all capabilities dropped, `no-new-privileges`, 1 CPU, 512 MiB memory, 100 PIDs, and 10 MiB × 3 rotating JSON logs. Its network and named data volume are BlogPilot-only. Docker socket is absent; privileged mode and host networking are disabled.
- Bootstrap 5.3.9 CSS is bundled locally, pinned with the official integrity hash, and carries its MIT license. The dashboard makes no external asset requests.
- GitHub Actions uses `contents: read`; checkout and setup-python actions are pinned to verified commit SHAs. CI runs Ruff, Pytest, pip-audit, Compose config validation, Docker build, and a Trivy High/Critical gate using a scanner image pinned by digest.

## Phase 1-10 scan results

- Final image: `python:3.12.16-alpine3.25@sha256:bc21b0346f531d55bcf3759f1f03df668fa0f0ba6bb1f5fa50f395f9dd680ea7`, with Alpine security updates applied. Docker Scout reports 0 Critical, 0 High, 0 Medium, 0 Low. Trivy's latest downloaded DB reports no High/Critical findings; scan exit code 0.
- `pip-audit -r requirements.lock`: no known vulnerabilities; advisory lookup completed successfully. pip and setuptools are build-only and removed from the runtime image.
- Trixie candidate Scout scan: 0 Critical, 1 High, 1 Medium, 27 Low. The High is CVE-2026-148636 mapped to Debian source package `perl`; the installed binary package is essential `perl-base` 5.40.1-6+deb13u1. Do not remove it. The Debian tracker lists no fix for Trixie.
- Current Trixie image contains `/usr/bin/perl`, but `CPAN::Meta::YAML` is not installed (`perl -MCPAN::Meta::YAML` fails and no module file exists). BlogPilot code has no Perl execution/use. These facts narrow runtime exposure but do not make the Debian source-package finding a scanner false positive or a clean result.
- Git secret inspection: see [Phase 1-10 report](PHASE_1_10_REPORT.md). No real `.env`, key/token files, DB, log, or test fixture is intended for Git.
- Docker tests run with `--network none`; Python network hooks fail if used. No real AI, OAuth, or Tistory request was made.

## Scope limits

No PublicHub container/resource was visible in the selected local Docker context before or after. This says nothing about other Docker contexts or the Ubuntu server. Ubuntu was not accessed. No AI inference, OAuth exchange, paid API call, Tistory login/post, or production deployment occurred. Phase 1 completion and Git publish decision are in the Phase 1-10 report.
