# Tistory Publisher host worker

## Purpose and limits

The optional host worker uses Python Playwright and its bundled Chromium to enter an administrator-approved, manually fact-checked article in the official Tistory web editor. It uses the visible editor UI and a dedicated persistent browser profile. It does not call Tistory APIs, store a Kakao password, bypass a challenge, save a draft, or submit public publication. The operator checks the content and completes category/tag fields or publication settings that the current editor does not expose to the worker.

Tistory's official Open API end notice says writing and editing through the API ended and directs users to manage content through the editor. The current Tistory and Daum operating policies do not explicitly state that Playwright editor entry is permitted or forbidden. This implementation therefore stays attended, one article at a time, and stops on login, CAPTCHA, additional verification, or an unexpected editor layout. Do not use it for unattended posting. Check with Tistory support if the permitted automation scope must be formally established.

## Windows setup

Use Python 3.12, a checkout on the feature branch, Docker Desktop with the existing local BlogPilot service already running, and the worker token from the ignored `.env` file. The script reads `WORKER_TOKEN` silently from that file if `BLOGPILOT_WORKER_TOKEN` is not already set. It only contacts a loopback BlogPilot URL.

```powershell
py -3.12 -m venv .publisher-venv
.\.publisher-venv\Scripts\Activate.ps1
python -m pip install -r requirements-publisher.lock
python -m playwright install chromium
```

The dedicated Chromium profile is stored under `%LOCALAPPDATA%\BlogPilot\tistory-profile`. Windows ACLs are restricted to the current user, LocalSystem, and local Administrators. Do not run a separate login setup and close the browser before a queued entry: session cookies may not survive browser closure. The worker checks for a queued task before opening the profile, then prompts for manual Kakao login and continues to the editor in that same browser process.

The admin article page requires approval and a separate fact-check record. Choose **Playwright 직접 작성 요청**, then run one job:

```powershell
python scripts/run_tistory_publisher.py run-once
```

Before `run-once`, set `BLOGPILOT_TISTORY_EDITOR_URL` to the selected blog's own editor URL, for example `https://your-blog.tistory.com/manage/newpost`. The generic `www.tistory.com/manage/newpost` URL is not an editor and is rejected. The worker checks the response and visible title field before it claims a queued article, so a wrong blog URL does not consume the task.

By default Chromium is visible (`headful`). The worker checks the blog-specific editor URL and visible title field before it claims at most one queued article. If login or verification is needed, complete it directly in that same window; the worker then enters the title and sanitized HTML through the editor's clipboard paste path and keeps the editor open for manual review. If available, it also fills the category and tag fields. If those controls are in the editor's publication dialog or cannot be identified safely, finish them manually. The worker never opens that dialog or clicks a save/publish control. Use `--headless` only with a pre-authenticated profile and when a visible review window is not needed; public publication remains a manual action in either mode.

The profile directory is sensitive session material. Keep it outside the checkout, do not copy it to shared storage, do not commit it, and restrict access to the dedicated OS account. Do not run two Chromium processes against the same profile.

## Ubuntu preparation

Install Python 3.12 in a separate virtual environment on the host, not in the Docker app or Codex worker environment:

```sh
python3.12 -m venv /opt/blogpilot-publisher/venv
/opt/blogpilot-publisher/venv/bin/pip install -r /opt/blogpilot/requirements-publisher.lock
/opt/blogpilot-publisher/venv/bin/python -m playwright install chromium
```

Install Chromium's Ubuntu system dependencies according to the official Playwright Linux requirements. Store the token and selected blog's editor URL in a root-owned `/etc/blogpilot/publisher.env` (`0600`) and run the worker as a dedicated non-root account with a private `0700` state directory. Set `BLOGPILOT_URL=http://127.0.0.1:8091` and `BLOGPILOT_TISTORY_EDITOR_URL=https://your-blog.tistory.com/manage/newpost`. A copied Windows profile is not supported; complete the first Kakao login on the Ubuntu host in a temporary headful session, then use headless mode only if the account session remains valid. Do not make the profile, port, or worker API externally reachable.

This phase does not install system packages, create a systemd unit, or deploy to Ubuntu. A graphical login is required for first-time authentication and challenges. If using a future systemd one-shot service, set `Restart=no`; an interrupted or ambiguous editor attempt must be inspected manually, never replayed automatically.

## States and recovery

- `PUBLISH_PENDING`: the article is prepared for entry or is ready for final human review.
- `PUBLISHING`: one direct editor-entry request is queued or claimed. The global SQLite guard allows only one queued/running publisher task.
- `PUBLISH_FAILED`: authentication was missing before entry, or the worker reported a definite pre-entry failure. Resolve the issue, inspect Tistory, and explicitly prepare again.
- `PUBLISH_UNCERTAIN`: editor input began but the outcome could not be verified. Do not queue it again before inspecting the official editor and post list.
- `PUBLISHED`: only an administrator records this after checking the public page and its URL. Publication log time records when the result was confirmed.

The read-only admin status endpoint exposes only worker state, last-seen time, headless mode, and the constant `automatic_publication: false`. It does not expose credentials, browser cookies, profile paths, prompt contents, or raw internal logs. Heartbeats older than three minutes display as offline.

## Verification

Mock/API tests verify eligibility, single claim, completion, uncertainty blocking, worker authentication, and safe status fields. They do not establish Tistory service compatibility. Actual editor input and supported category/tag selectors must be verified in an operator's own account before relying on the automation. The feature report records the actual verification performed.

## References

- [Tistory Open API end notice](https://notice.tistory.com/2664)
- [Tistory operating policy](https://www.tistory.com/m/info/policy)
- [Daum operating policy](https://policy.daum.net/policy/oppolicy)
- [Playwright Python installation](https://playwright.dev/python/docs/intro)
- [Playwright persistent browser context](https://playwright.dev/python/docs/api/class-browsertype#browser-type-launch-persistent-context)
- [Playwright authentication-state security](https://playwright.dev/python/docs/auth)
