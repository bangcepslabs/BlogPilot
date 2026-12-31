# BlogPilot Tistory publishing workflow

Phase 8-1 introduced manual copying. Phase 8-2 adds an optional, attended Playwright host worker for direct input into Tistory's official editor. The host worker is separate from the Docker app and Codex worker. Installation, profile protection, Windows/Ubuntu commands, operation states, and recovery are in [Tistory Publisher host worker](TISTORY_PUBLISHER_WORKER.md).

## Worker modes

- `MANUAL` retains the attended path: the worker enters and verifies the editor, then leaves it open without saving or publishing.
- `AUTO_DRAFT` uses the visible temporary-save button and requires the editor's success confirmation.
- `AUTO_PRIVATE` opens the visible completion dialog, selects private visibility, submits once, and records the confirmed title and Tistory URL.
- `AUTO_PUBLIC` selects public visibility and submits once. The worker and server both verify the returned URL and exact title before recording `PUBLISHED`.

Automatic modes require the persisted administrator switch, a non-manual mode, and the host `AUTO_PUBLISH=true` master gate. All switches default off. The scheduler queues no more than one publication attempt per KST day, and a queued, failed, or uncertain attempt consumes that day's automatic slot. The worker never calls a private endpoint. It does not bypass authentication, CAPTCHA, or access controls. If an attempt may have reached the final button but no result can be confirmed, it records `PUBLISH_UNCERTAIN` and does not retry.

The editor input is compared with the stored title/body and visible category/tag chips before a submit action. An existing unsaved editor blocks a new claim. Completion, visibility choice, submit, URL extraction, and status persistence are covered by a local Playwright fixture. A user-authorized Windows test verified the current Tistory UI and one public test post on 2026-12-31. Tistory's permission for unattended Playwright publication and NAS UI compatibility remain unverified.

## Official policy boundary

The [Tistory Open API end notice](https://notice.tistory.com/2664) says API-based writing/editing has ended and directs members to use the editor. The [Tistory operating policy](https://www.tistory.com/m/info/policy) and [Daum operating policy](https://policy.daum.net/policy/oppolicy) were checked; they do not expressly confirm or reject this specific Playwright UI workflow. This implementation is attended and limited to visible official UI. It does not use an undocumented API, reverse engineering, CAPTCHA solving, login automation, or security-detection evasion. Formal permission scope remains unconfirmed; stop if Tistory support or a service prompt says this usage is not allowed.

## Administrator setup

Open `/operations`, choose a publication mode and one or more times, and enable the automatic publication switch. The UI setting alone is not sufficient: the protected app environment must also explicitly set `AUTO_PUBLISH=true`. Keep this host gate false unless the account owner has independently reviewed the platform policy and tested the account UI. `AUTO_PUBLIC` is not a default and this change does not assert that unattended publication is permitted by Tistory.

Discord operational-event notifications can report successful, failed, or uncertain publication outcomes when the existing notification switch and secret webhook are configured. Notification failure does not change publication state.

## Publication states

| State | Meaning | Operator action |
| --- | --- | --- |
| `NOT_PUBLISHED` | No preparation exists | Complete approval and fact-check |
| `PUBLISH_PENDING` | Prepared for editor entry or ready for final review | Enter/review the official editor, then decide manually |
| `PUBLISHING` | One editor-entry job is queued or running | Wait for the one-shot worker; don't enqueue a second job |
| `PUBLISHED` | Administrator confirmed a public URL | Duplicate preparation is blocked |
| `PUBLISH_FAILED` | Worker did not enter the editor, e.g. session required | Fix the issue, inspect Tistory, then explicitly prepare again |
| `PUBLISH_UNCERTAIN` | Editor entry started but completion is unclear | Inspect the official editor and post list before any new request |

Publication events and the timestamp at which an administrator confirms the public result are stored in SQLite. Public URL duplication checks remain enabled. The safe admin status response contains only worker state, last-seen time, headless mode, and the fact that automatic publication is disabled.

On 2026-12-31, one user-authorized synthetic test article was publicly submitted on the real Tistory blog from a disposable local app DB. The article was independently confirmed at `https://bangceps.tistory.com/50` with an exact title and body marker plus bold, table, code-block, and link markup. The Publisher initially recorded an uncertain result because it did not discover the public URL; there was no retry, and the isolated DB was reconciled only after the public page was verified. The public-index lookup now has a live read-only verification, but the updated worker's post-click fallback was not run by creating another public post. Codex generation, the RSS-to-publication pipeline, NAS deployment, PublicHub, and Immich were not part of this test. Tistory's policy permission for unattended Playwright publication remains unconfirmed.

Current status after the live test: the user reports changing the test post to private. An unauthenticated read returned HTTP 200 for the blog index without the test title, while the former article URL returned HTTP 403. This is consistent with private visibility but cannot distinguish it from another access restriction. The disposable BlogPilot DB still records the original verified public success and was not rewritten after the manual visibility change. Future test posts should use private registration; public mode is reserved for an explicitly authorized operating test.
