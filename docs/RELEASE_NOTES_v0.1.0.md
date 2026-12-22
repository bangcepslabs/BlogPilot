# BlogPilot v0.1.0

Initial operational release of BlogPilot. This release packages the existing FastAPI/Jinja2 administrator workflow, SQLite-backed collection and review history, guarded generation queue, source and content checks, attended Tistory editor-entry worker, monitoring status, and verified backup/restore tooling.

## Included

- Feed collection, recommendation, duplicate checks, article drafting, review, and publication state history.
- Source evidence and automated content checks remain separate from administrator fact-checking and approval.
- Codex queue safeguards retain daily/concurrency limits, no automatic retry for uncertain work, and authentication/usage stop states.
- The Playwright Publisher enters approved content into the Tistory editor for administrator review. It does not save or publicly publish automatically.
- SQLite online backup integrity/checksum/marker validation and isolated restore tooling. Backup database files are not encrypted by default.
- Loopback-only service configuration and read-only operational status.

## Operator-reported NAS state at release preparation

At 2026-12-22 13:11 KST the operator reported NAS checkout `db31061`, a clean working tree synchronized with the feature branch, healthy BlogPilot DB/service, 130 collected feed items, two successful AI drafts, and no failed or pending AI/Publisher work. Worker and Publisher were active, and the backup timer was enabled with next run shown as 2026-12-23 04:30 KST. PublicHub and Immich were reported healthy. These are operator-provided results, not an independent NAS inspection by this release process.

Publisher was reported `AUTH_REQUIRED` and the AI queue `paused`. External AI APIs, unattended scheduled generation, and automatic public publication remain disabled.

## Known unverified items and operating limits

- Tistory final login/session persistence and actual public publishing.
- Unattended scheduled AI generation and the first scheduled backup execution.
- Recovery after a full NAS reboot, GPG-encrypted backup, HomePilot integration, and final authenticated monitoring API operation.
- Do not treat content-format checks as administrator fact-checking. Review official sources and approve each draft manually.
- Keep OAuth data, `.env`, database files, and Chromium profiles outside Git.

See [Phase 10 report](PHASE_10_REPORT.md), [Ubuntu operations](UBUNTU_OPERATIONS.md), and [backup and recovery](BACKUP_RECOVERY.md) for the complete verification boundary and operating procedures.
