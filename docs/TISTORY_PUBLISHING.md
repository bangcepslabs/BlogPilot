# BlogPilot Tistory publishing workflow

Phase 8-1 introduced manual copying. Phase 8-2 adds an optional, attended Playwright host worker for direct input into Tistory's official editor. The host worker is separate from the Docker app and Codex worker. Installation, profile protection, Windows/Ubuntu commands, operation states, and recovery are in [Tistory Publisher host worker](TISTORY_PUBLISHER_WORKER.md).

## What the worker does

- It only takes an approved article with a separate administrator fact-check record.
- It claims one SQLite request, opens the configured official Tistory editor in a dedicated persistent Chromium profile, and enters a sanitized HTML body through the normal clipboard paste route.
- It fills category and tags only when recognizable fields are available. Otherwise the administrator completes those fields in the visible editor.
- It leaves the browser open for the administrator to inspect. It does not save, publish, select public visibility, or automatically retry.
- A publish is recorded as successful only after the administrator opens the public post, verifies its URL, and submits that URL in the BlogPilot result form.

## Manual and direct-entry workflow

1. Review and approve the article in BlogPilot.
2. Compare its main facts to the cited source material and record the administrator fact-check.
3. Open the Tistory preparation page and inspect the title, tags, category, and sanitized preview.
4. Either use the rich clipboard copy controls, or request **Playwright 직접 작성** and manually run `python scripts/run_tistory_publisher.py run-once` on the host.
5. Inspect the official editor in the visible browser. Complete any category/tag/publication settings that the worker leaves for manual review.
6. Decide and perform any final publication yourself in Tistory. This implementation does not automate that action.
7. After a public post is visible, record its URL in BlogPilot. Do not record success from a local preview or an ambiguous editor result.

## Official policy boundary

The [Tistory Open API end notice](https://notice.tistory.com/2664) says API-based writing/editing has ended and directs members to use the editor. The [Tistory operating policy](https://www.tistory.com/m/info/policy) and [Daum operating policy](https://policy.daum.net/policy/oppolicy) were checked; they do not expressly confirm or reject this specific Playwright UI workflow. This implementation is attended and limited to visible official UI. It does not use an undocumented API, reverse engineering, CAPTCHA solving, login automation, or security-detection evasion. Formal permission scope remains unconfirmed; stop if Tistory support or a service prompt says this usage is not allowed.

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

No actual public Tistory post, Codex request, Ubuntu deployment, PublicHub change, or Immich change is part of this workflow.
