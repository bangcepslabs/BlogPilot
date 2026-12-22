# Tistory Publisher host worker

## Purpose and limits

The optional host worker uses Python Playwright and its bundled Chromium to enter an administrator-approved, manually fact-checked article in the official Tistory web editor. It uses the visible editor UI and a dedicated persistent browser profile. It does not call Tistory APIs, store a Kakao password, bypass a challenge, save a draft, or submit public publication. Title, body, formatting, category, and visible tag chips are read back after entry; the operator reviews the result and completes publication settings manually.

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

By default Chromium is visible (`headful`) and launched with its Chromium sandbox enabled. The worker checks the blog-specific editor URL and visible title field before it claims at most one queued article. If login or verification is needed, complete it directly in that same window; the worker then enters the title and sanitized HTML through the editor's clipboard paste path and keeps the editor open for manual review. It maps the BlogPilot category through `BLOGPILOT_TISTORY_CATEGORY_MAP` (with Linux/Ubuntu/Docker defaults) and commits tags with the editor's comma action, then reads back the selected category and visible tag chips. A missing category or chip fails closed. The worker never opens the publication dialog or clicks a save/publish control. Use `--headless` only with a pre-authenticated profile and when a visible review window is not needed; public publication remains a manual action in either mode.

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

## Persistent watch worker (Phase 8-2 follow-up)

`python scripts/run_tistory_publisher.py run-once` remains the attended one-item command. The separate `--watch` mode requires `BLOGPILOT_TISTORY_WATCH_ENABLED=1`, keeps one persistent Chromium context alive, and polls the authenticated loopback API every 10 seconds. It only claims already queued, approved, fact-checked work; it does not prepare or publish posts. Public publication remains unavailable to the worker. A filled unsaved editor blocks the next claim until an operator opens a blank official editor in the same context, preventing one post from overwriting another. A claimed job that fails verification becomes uncertain and is never replayed.

The administrator can pause/resume the watch worker from the Tistory publisher page. Pause is persisted in the publisher heartbeat table and also enforced by the claim endpoint. Login expiry changes the heartbeat to `AUTH_REQUIRED` and suppresses claims until the official editor is available again. The status endpoint reports only state, timestamps, headless mode, pause state, and confirmed publication times; no profile path or credential is returned. Automatic publication is always `false`.

### Ubuntu Xvfb service preparation (not deployed)

The standalone unit `deploy/systemd/blogpilot-tistory-publisher.service` uses the dedicated `blogpilot-publisher` account, a `0700` state/profile directory, the separate `/opt/blogpilot-publisher/venv`, fixed Xvfb display `:99`, and an Xauthority cookie stored mode `0600` under the private state directory. Xvfb listens only on its Unix socket (`-nolisten tcp`). A failed process may restart after 10 seconds, with a three-start systemd limit per five minutes; a normal stop does not restart. An ambiguous editor attempt is still terminal and is never re-claimed. It does not share the Codex worker account, virtual environment, or profile. Configure `/etc/blogpilot/publisher.env` as root-owned mode `0600` with the loopback worker URL, worker token, and selected blog editor URL. Watch remains disabled unless an operator explicitly sets `BLOGPILOT_TISTORY_WATCH_ENABLED=1` in that protected file; the CLI rejects `--watch` without that switch. Do not enable it on an operating server as part of this source change.

Install Python 3.12, Xvfb, xauth, x11-utils (`xdpyinfo`), x11vnc, and the browser libraries documented by Playwright for the Ubuntu release, then create and protect the dedicated account and environment:

```sh
sudo useradd --system --create-home --home-dir /var/lib/blogpilot-publisher --shell /usr/sbin/nologin blogpilot-publisher
sudo install -d -o blogpilot-publisher -g blogpilot-publisher -m 0700 /var/lib/blogpilot-publisher
sudo install -d -o root -g root -m 0755 /opt/blogpilot-publisher
sudo install -d -o root -g root -m 0755 /etc/blogpilot
sudo python3.12 -m venv /opt/blogpilot-publisher/venv
sudo /opt/blogpilot-publisher/venv/bin/pip install -r /opt/blogpilot/requirements-publisher.lock
sudo /opt/blogpilot-publisher/venv/bin/python -m playwright install chromium
sudo /opt/blogpilot-publisher/venv/bin/python -m playwright install-deps chromium
sudo install -o root -g root -m 0600 /dev/null /etc/blogpilot/publisher.env
```

Grant the dedicated account read/execute access only to the application source it imports. Do not recursively grant access to `/opt/blogpilot/.env`, the SQLite data directory, or the Codex worker state:

```sh
sudo setfacl -m u:blogpilot-publisher:--x /opt
sudo setfacl -m u:blogpilot-publisher:r-x /opt/blogpilot
sudo setfacl -R -m u:blogpilot-publisher:r-X /opt/blogpilot/app /opt/blogpilot/scripts
sudo setfacl -m u:blogpilot-publisher:r-- /opt/blogpilot/requirements-publisher.lock
```

The service sets `PYTHONPATH=/opt/blogpilot` explicitly. The wrapper creates a private Xauthority file before starting Xvfb, waits for `xdpyinfo` to confirm the display is ready, and removes the authority file when the worker stops. Verify the unit and restart policy before enabling it:

Populate the protected environment file without putting its values in shell history, then install the service and verify it before any future enablement:

```sh
sudo install -o root -g root -m 0644 /opt/blogpilot/deploy/systemd/blogpilot-tistory-publisher.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemd-analyze verify /etc/systemd/system/blogpilot-tistory-publisher.service
```

For first login or reauthentication, run `sudo -u blogpilot-publisher env DISPLAY=:99 XAUTHORITY=/var/lib/blogpilot-publisher/Xauthority x11vnc -display :99 -localhost -rfbport 5900 -forever` while the service is running. Connect from the operator workstation with `ssh -N -L 5900:127.0.0.1:5900 operator@server` and use a local VNC client against `127.0.0.1:5900`. The unit shares the local `/tmp/.X11-unix` socket for this purpose; Xvfb itself listens only on its Unix socket. Never bind VNC to a public interface or add an inbound firewall rule. Stop the temporary VNC process after manual authentication. The X server and browser profile persist only while the service process is running; verify session retention on the target host before relying on unattended watch polling. This configuration was not deployed or tested on Ubuntu in this phase.

## Ubuntu Chromium root-managed runtime

On the reported NAS, Chromium revision `1259` was installed beneath `/var/lib/blogpilot-publisher/browsers`, which is writable by the Publisher account. That ownership is not suitable for the executable named by a privileged AppArmor user-namespace exception: the service account must not be able to replace the browser or an ancestor of it.

The systemd example sets `PLAYWRIGHT_BROWSERS_PATH=/opt/blogpilot-runtime/pw-browsers`. Install Playwright's pinned Chromium revision into that root-owned, service-read-only path and update the dedicated AppArmor profile to the exact executable path. Keep `kernel.apparmor_restrict_unprivileged_userns=1` and launch with Chromium sandboxing enabled. Never add `--no-sandbox` or a global AppArmor exception. Inspect ownership of the Python interpreter and lock files before a root-run installer; do not run code writable by the service account as root. A root-managed installer environment is required if the existing venv is writable by Publisher.

The persistent authenticated profile remains `/var/lib/blogpilot-publisher/chromium`. Browser binaries and authentication profile are separate; updating the executable must not copy, delete, or replace the profile. After each Chromium revision update, install into a new versioned root-managed directory, update and reload only the dedicated AppArmor profile, verify the publisher cannot write the executable path, and check a renderer process for `NoNewPrivs: 1` and `Seccomp: 2`. Do not switch versions until the service starts with the sandbox and the audit log contains no relevant denial. The NAS procedure is documented in [Ubuntu operations](UBUNTU_OPERATIONS.md); this checkout did not perform the update.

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
