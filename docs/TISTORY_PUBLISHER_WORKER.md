# Tistory Publisher host worker

## Purpose and limits

The optional host worker uses Python Playwright and a dedicated persistent Chromium profile. The attended `MANUAL` editor-entry path remains available. Separate scheduled modes can save a draft, register privately, or publish publicly via visible editor controls; they are disabled by default and require both the persisted administrator switch and host `AUTO_PUBLISH=true` gate.

Tistory's official Open API end notice directs writing through the editor. The current Tistory and Daum policies reviewed here do not expressly confirm whether unattended Playwright publication is permitted. The implementation therefore uses no private API, credential automation, CAPTCHA solver, or detection evasion. Keep its host gate off until policy permission and real UI compatibility are confirmed.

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

By default Chromium is visible and sandboxed. Before claiming a queue item, the worker checks the configured official editor and refuses to overwrite nonblank content. `MANUAL` enters and verifies fields only. In an automatic mode it selects the requested visible save/publication controls once, then records a verified result or `PUBLISH_UNCERTAIN`; it never retries an unclear final action. Category and tag chips are checked before submission.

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

`python scripts/run_tistory_publisher.py run-once` remains the attended one-item command. The separate `--watch` mode requires `BLOGPILOT_TISTORY_WATCH_ENABLED=1`, keeps one persistent Chromium context alive, and polls the authenticated loopback API every 10 seconds. It claims approved and fact-checked work. With MANUAL it fills and verifies the editor; with an explicitly enabled automatic mode it performs the selected draft/private/public UI action once and records a verified result or `PUBLISH_UNCERTAIN`. Automatic publication also requires persisted admin settings and host `AUTO_PUBLISH=true`; both gates default off. A filled unsaved editor blocks the next claim. A claimed job with uncertain outcome is never replayed.

The administrator can pause/resume the watch worker from the Tistory publisher page. Pause is persisted in the publisher heartbeat table and also enforced by the claim endpoint. Login expiry changes the heartbeat to `AUTH_REQUIRED` and suppresses claims until the official editor is available again. The status endpoint reports only state, timestamps, headless mode, pause state, and confirmed publication times; no profile path or credential is returned. Automatic publication reports the effective persisted switch plus the host master gate; both are off by default.

### Ubuntu Xvfb service preparation (not deployed)

The standalone unit `deploy/systemd/blogpilot-tistory-publisher.service` uses the dedicated `blogpilot-publisher` account, a `0700` state/profile directory, the separate `/opt/blogpilot-publisher/venv`, fixed Xvfb display `:99`, and an Xauthority cookie stored mode `0600` under the private state directory. Xvfb listens only on its Unix socket (`-nolisten tcp`). A failed process may restart after 10 seconds, with a three-start systemd limit per five minutes; a normal stop does not restart. An ambiguous editor attempt is still terminal and is never re-claimed. It does not share the Codex worker account, virtual environment, or profile. Configure `/etc/blogpilot/publisher.env` as root-owned mode `0600` with the loopback worker URL, worker token, and selected blog editor URL. Watch remains disabled unless an operator explicitly sets `BLOGPILOT_TISTORY_WATCH_ENABLED=1` in that protected file; the CLI rejects `--watch` without that switch. Do not enable it on an operating server as part of this source change.

Install Python 3.12, Xvfb, xauth, x11-utils (`xdpyinfo`), x11vnc, and the browser libraries documented by Playwright for the Ubuntu release, then create and protect the dedicated account and environment:

```sh
sudo useradd --system --create-home --home-dir /var/lib/blogpilot-publisher --shell /usr/sbin/nologin blogpilot-publisher
sudo install -d -o blogpilot-publisher -g blogpilot-publisher -m 0700 /var/lib/blogpilot-publisher
sudo install -d -o root -g root -m 0755 /opt/blogpilot-publisher
sudo install -d -o root -g root -m 0755 /etc/blogpilot
sudo python3.12 -m venv /opt/blogpilot-publisher/venv
sudo /opt/blogpilot-publisher/venv/bin/pip install -r /opt/blogpilot/requirements.lock -r /opt/blogpilot/requirements-publisher.lock
sudo /opt/blogpilot-publisher/venv/bin/python -m playwright install chromium
sudo /opt/blogpilot-publisher/venv/bin/python -m playwright install-deps chromium
sudo install -o root -g root -m 0600 /dev/null /etc/blogpilot/publisher.env
```

Grant the dedicated account read/execute access only to the application source it imports. Do not recursively grant access to `/opt/blogpilot/.env`, the SQLite data directory, or the Codex worker state:

```sh
sudo setfacl -m u:blogpilot-publisher:--x /opt
sudo setfacl -m u:blogpilot-publisher:r-x /opt/blogpilot
sudo setfacl -R -m u:blogpilot-publisher:r-X /opt/blogpilot/app /opt/blogpilot/scripts
sudo setfacl -m u:blogpilot-publisher:r-- /opt/blogpilot/requirements.lock /opt/blogpilot/requirements-publisher.lock
```

The host venv stays separate from the app container and Codex worker, but it must install both lockfiles: the Publisher imports the shared publication-mode and public-URL verification modules from the app source. Startup checks these dependencies before it can claim a queue item. Installing only `requirements-publisher.lock` can otherwise let editor entry begin before a missing shared dependency fails the job. The service sets `PYTHONPATH=/opt/blogpilot` explicitly. The wrapper creates a private Xauthority file before starting Xvfb, waits for `xdpyinfo` to confirm the display is ready, and removes the authority file when the worker stops. Verify the unit and restart policy before enabling it:

Populate the protected environment file without putting its values in shell history, then install the service and verify it before any future enablement:

```sh
sudo install -o root -g root -m 0644 /opt/blogpilot/deploy/systemd/blogpilot-tistory-publisher.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemd-analyze verify /etc/systemd/system/blogpilot-tistory-publisher.service
```

For first login or reauthentication, run `sudo -u blogpilot-publisher env DISPLAY=:99 XAUTHORITY=/var/lib/blogpilot-publisher/Xauthority x11vnc -display :99 -localhost -rfbport 5900 -forever` while the service is running. Connect from the operator workstation with `ssh -N -L 5900:127.0.0.1:5900 operator@server` and use a local VNC client against `127.0.0.1:5900`. The unit shares the local `/tmp/.X11-unix` socket for this purpose; Xvfb itself listens only on its Unix socket. Never bind VNC to a public interface or add an inbound firewall rule. Stop the temporary VNC process after manual authentication. The X server and browser profile persist only while the service process is running; verify session retention on the target host before relying on unattended watch polling. This configuration was not deployed or tested on Ubuntu in this phase.

## Ubuntu Chromium root-managed runtime

The operator reports Playwright `1.66.0` with Chromium `160.0.8195.19` installed under root-managed `/opt/blogpilot-browser`. The systemd unit points `PLAYWRIGHT_BROWSERS_PATH` there and exposes it read-only to Publisher. The persistent profile remains `/var/lib/blogpilot-publisher/chromium`; it is a separate path and is not copied or changed by browser updates.

Keep `kernel.apparmor_restrict_unprivileged_userns=1` and launch Playwright with `chromium_sandbox=True`. The narrowly scoped AppArmor user-namespace exceptions identify only Chromium and Headless Shell executables below `/opt/blogpilot-browser`. If those entries use `flags=(unconfined)`, they grant the needed user namespace permission; they are not enforcing confinement profiles and must not be described as such. Do not add a global AppArmor relaxation or `--no-sandbox`.

The operator reports Chromium Sandbox started successfully, with renderer `NoNewPrivs=1` and `Seccomp=2`. Those are operator-provided NAS results, not independently re-observed from this checkout. On every Playwright/Chromium update, install into a root-managed path, review and reload only the dedicated AppArmor rules, check Publisher cannot write the executable or its parents, and verify a renderer again. Preserve the authenticated profile. The NAS procedure is documented in [Ubuntu operations](UBUNTU_OPERATIONS.md).

## States and recovery

- `PUBLISH_PENDING`: the article is prepared for the selected manual or automatic editor flow.
- `PUBLISHING`: one direct editor-entry request is queued or claimed. The global SQLite guard allows only one queued/running publisher task.
- `PUBLISH_FAILED`: authentication was missing before entry, or the worker reported a definite pre-entry failure. Resolve the issue, inspect Tistory, and explicitly prepare again.
- `PUBLISH_UNCERTAIN`: editor input began but the outcome could not be verified. Do not queue it again before inspecting the official editor and post list.
- `PUBLISHED`: only after a verified public URL/title result; manual verification or the explicitly enabled automatic public path records it. Draft/private outcomes use their separate states.

For automatic private publication, the worker now accepts an exact-title row from the visible Tistory management list only when that same row shows the selected private state. It records the post URL shown by Tistory and a numeric management ID when the UI exposes one. A URL displayed before submission is only used together with the matching private management row; the worker does not infer a URL from a title or ID. Public publication remains separate and still requires public-page URL/title verification. If neither UI result can be read, the task stays `PUBLISH_UNCERTAIN` and is never submitted again automatically.

An administrator can resolve an uncertain result from the article's Tistory page after checking the management list. The private confirmation form records the exact URL and optional numeric management ID, preserves the earlier uncertain log, and closes the matching scheduled run without retry. A queued automatic mode in the run history must match the visibility being confirmed. Existing English `development`, `backend`, and infrastructure category names map to the observed `서버 인프라` label unless an explicit `BLOGPILOT_TISTORY_CATEGORY_MAP` entry overrides that alias.

The read-only admin status endpoint exposes worker state, last-seen time, headless mode, and effective automatic-publication configuration. It does not expose credentials, browser cookies, profile paths, prompt contents, or raw internal logs. Automatic publication requires both persisted admin settings and the host `AUTO_PUBLISH=true` gate; both default off. Heartbeats older than three minutes display as offline.

## Verification

Mock/API tests verify eligibility, single claim, completion, uncertainty blocking, worker authentication, and safe status fields. They do not establish Tistory service compatibility. Actual editor input and supported category/tag selectors must be verified in an operator's own account before relying on the automation. The feature report records the actual verification performed.

## References

- [Tistory Open API end notice](https://notice.tistory.com/2664)
- [Tistory operating policy](https://www.tistory.com/m/info/policy)
- [Daum operating policy](https://policy.daum.net/policy/oppolicy)
- [Playwright Python installation](https://playwright.dev/python/docs/intro)
- [Playwright persistent browser context](https://playwright.dev/python/docs/api/class-browsertype#browser-type-launch-persistent-context)
- [Playwright authentication-state security](https://playwright.dev/python/docs/auth)


## Opt-in scheduled publication modes

The host worker keeps its persistent Chromium context and polls the one-item queue. A queued item includes a mode only when the administrator scheduler switch and host `AUTO_PUBLISH=true` gate are both enabled. `MANUAL` preserves editor-entry-only behavior; `AUTO_DRAFT`, `AUTO_PRIVATE`, and `AUTO_PUBLIC` use visible official editor buttons and never call an undocumented endpoint. Automatic publication is disabled by default.

Before submit, the worker runs the existing title, body, formatting, category, and tag checks. It selects the requested visibility using a visible dialog and clicks the final visible action at most once. The public mode verifies the public HTTPS Tistory page and title on the worker and again on the app before status persistence. The app records `DRAFT_SAVED`, `PRIVATE_REGISTERED`, or `PUBLISHED` separately. Any ambiguous result is `PUBLISH_UNCERTAIN`; the scheduled slot and article are not automatically retried. Login/challenge detection stops new claims. A browser or process failure after a possible final submit is conservatively treated as uncertain.

The local Playwright fixture covers all three submit modes, status matching, schedule idempotency and daily limit, auth stop, URL verification, and uncertain-result persistence. It does not prove compatibility with Tistory's live editor. Tistory's API end notice directs writing through the editor, while the current published policy text does not expressly settle unattended Playwright use. Permission remains unconfirmed; keep `AUTO_PUBLISH` off unless the owner has a confirmed basis to enable it. Never bypass CAPTCHA, login challenges, or access limits.

For isolated acceptance, apply the additive Alembic migration to a disposable DB, run the local fixture suite, and if a user-owned test account is available, manually start the dedicated worker in the visible profile. First use `AUTO_DRAFT` or `AUTO_PRIVATE` with a disposable test post, verify the saved entry in Tistory, then inspect the persisted BlogPilot URL/title/status. Do not begin with public mode. Stop if a challenge or access restriction appears. Do not use an operating DB/profile or record simulated fixture results as live publication.
