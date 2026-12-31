"""Run one human-supervised Tistory editor-entry job outside the Docker app."""

from __future__ import annotations

import argparse
import ipaddress
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from functools import lru_cache
from pathlib import Path
from threading import Event, Thread
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

if not os.environ.get("BLOGPILOT_WORKER_TOKEN"):
    env_file = Path(__file__).resolve().parents[1] / ".env"
    try:
        for line in env_file.read_text(encoding="utf-8").splitlines():
            name, separator, value = line.partition("=")
            if separator and name.strip() == "WORKER_TOKEN":
                os.environ["BLOGPILOT_WORKER_TOKEN"] = value.strip().strip("\"'")
                break
    except OSError:
        pass


def profile_path() -> Path:
    configured = os.environ.get("BLOGPILOT_TISTORY_PROFILE")
    if configured:
        path = Path(configured).expanduser()
    elif os.name == "nt":
        path = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "BlogPilot" / "tistory-profile"
    else:
        path = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local" / "state")) / "blogpilot" / "tistory-profile"
    path.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        path.chmod(0o700)
        os.umask(0o077)
    else:
        user = os.environ.get("USERNAME", "")
        domain = os.environ.get("USERDOMAIN", "")
        if not user:
            raise RuntimeError("Cannot determine the Windows profile owner")
        principal = f"{domain}\\{user}" if domain else user
        secured = subprocess.run(
            [
                "icacls", str(path), "/inheritance:r", "/grant:r",
                f"{principal}:(OI)(CI)F", "/grant:r", "*S-1-5-18:(OI)(CI)F",
                "/grant:r", "*S-1-5-32-544:(OI)(CI)F",
            ],
            shell=False, capture_output=True, check=False,
        )
        if secured.returncode != 0:
            raise RuntimeError("Could not restrict access to the Tistory browser profile")
    return path


def api_call(path: str, *, method: str = "POST", data: dict | None = None) -> dict:
    base = os.environ.get("BLOGPILOT_URL", "http://127.0.0.1:8091").rstrip("/")
    service = urlsplit(base)
    host = service.hostname or ""
    loopback = host.lower() == "localhost"
    try:
        loopback = loopback or ipaddress.ip_address(host).is_loopback
    except ValueError:
        pass
    if service.scheme not in {"http", "https"} or not loopback or service.username or service.password:
        raise RuntimeError("BLOGPILOT_URL must use a loopback host without embedded credentials")
    token = os.environ.get("BLOGPILOT_WORKER_TOKEN", "")
    if len(token) < 32:
        raise RuntimeError("BLOGPILOT_WORKER_TOKEN must be configured in the host environment")
    body = json.dumps(data).encode() if data is not None else b"{}"
    request = urllib.request.Request(
        f"{base}{path}", data=body if method != "GET" else None,
        method=method,
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            return None

    opener = urllib.request.build_opener(NoRedirect)
    try:
        with opener.open(request, timeout=15) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"BlogPilot worker API returned HTTP {exc.code}") from None


def launch_browser(*, headless: bool):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError("Install requirements-publisher.lock and run playwright install chromium") from exc
    manager = sync_playwright().start()
    context = manager.chromium.launch_persistent_context(
        str(profile_path()),
        headless=headless,
        chromium_sandbox=True,
        viewport={"width": 1440, "height": 1000},
    )
    return manager, context


def report_state(state: str, *, headless: bool) -> None:
    try:
        api_call(
            "/api/v1/worker/tistory/heartbeat",
            data={"state": state, "headless": headless},
        )
    except (OSError, RuntimeError, ValueError) as exc:
        # The editor flow remains usable when the admin status endpoint is offline.
        print(f"Publisher heartbeat was not recorded ({type(exc).__name__}).", file=sys.stderr)


def start_task_heartbeat(*, headless: bool, interval_seconds: float = 20.0) -> tuple[Event, Thread]:
    """Keep a claimed Publisher lease fresh while Playwright is waiting on the UI."""
    stop = Event()

    def pump() -> None:
        while not stop.wait(interval_seconds):
            report_state("RUNNING", headless=headless)

    thread = Thread(target=pump, name="blogpilot-publisher-heartbeat", daemon=True)
    thread.start()
    return stop, thread


@lru_cache(maxsize=1)
def load_publication_runtime():
    """Load shared publication rules before a queue item can be claimed."""
    try:
        from httpx import HTTPError

        from app.services.publishing import PublicationMode
        from app.services.publishing.verification import (
            find_publication_by_title,
            verify_publication,
        )
    except ModuleNotFoundError as exc:
        missing = exc.name or "an application runtime dependency"
        raise RuntimeError(
            f"Publisher runtime is missing {missing}; install requirements.lock and "
            "requirements-publisher.lock in the host Publisher environment."
        ) from exc
    return PublicationMode, verify_publication, find_publication_by_title, HTTPError


def editor_failure_detail(error: Exception) -> str:
    """Record the fail-closed UI reason without including editor contents."""
    return f"Editor validation stopped before a final submit: {str(error)[:800]}"


def process_queued_job(page, *, headless: bool) -> bool:
    (
        PublicationMode,
        verify_publication,
        find_publication_by_title,
        HTTPError,
    ) = load_publication_runtime()
    from scripts.tistory_playwright import (
        PublicationResultUncertain,
        TistoryEditorChanged,
        TistorySessionRequired,
        configured_editor_url,
        editor_is_blank,
        editor_title_field,
        editor_url_for_draft,
        enter_official_editor,
        publish_official_editor,
    )

    editor_title_field(page, wait_seconds=20)
    if not editor_is_blank(page):
        print("Editor contains unsaved content; refusing to claim another article.")
        return False
    result = api_call("/api/v1/worker/tistory/claim-next")
    if result.get("status") == "idle":
        return False
    article_id = int(result["article_id"])
    mode = result.get("publication_mode", "MANUAL")
    automatic_submission_started = False
    heartbeat_stop, heartbeat_thread = start_task_heartbeat(headless=headless)

    class PublicationNotAuthorized(RuntimeError):
        pass

    try:
        payload = type(
            "PublisherPayload",
            (),
            {
                "title": result["title"],
                "body_html": result["body_html"],
                "category": result["category"],
                "tags": tuple(result["tags"]),
            },
        )()
        editor_authorization = api_call(
            f"/api/v1/worker/tistory/{article_id}/authorize",
            data={"stage": "EDITOR", "mode": mode},
        )
        if not editor_authorization.get("authorized"):
            raise PublicationNotAuthorized(str(editor_authorization.get("reason") or "editor entry is no longer authorized"))
        draft_id = str(result.get("publisher_draft_id") or "")
        if draft_id:
            draft_url = editor_url_for_draft(
                os.environ.get("BLOGPILOT_TISTORY_EDITOR_URL", ""), draft_id
            )
            page.goto(draft_url, wait_until="domcontentloaded", timeout=45_000)
        editor_title_field(page, wait_seconds=20)
        report_state("RUNNING", headless=headless)
        entry = enter_official_editor(page, payload)
        if not (entry.title_entered and entry.body_entered) or entry.publication_submitted:
            raise TistoryEditorChanged("Editor validation did not pass")
        if not (entry.category_entered and entry.tags_entered):
            raise TistoryEditorChanged("Editor category or tag verification did not pass")
        if mode == "MANUAL":
            api_call(
                f"/api/v1/worker/tistory/{article_id}/complete",
                data={"outcome": "EDITOR_READY", "details": "Editor input verified; no save or publish action submitted."},
            )
            print(f"Attended editor entry verified for article {article_id}; no save or publish action submitted.")
            return True

        def authorize_final_action() -> None:
            nonlocal automatic_submission_started
            automatic_submission_started = True
            authorization = api_call(
                f"/api/v1/worker/tistory/{article_id}/authorize",
                data={"stage": "FINAL_ACTION", "mode": mode},
            )
            if not authorization.get("authorized"):
                automatic_submission_started = False
                raise PublicationNotAuthorized(
                    str(authorization.get("reason") or "final publication action is no longer authorized")
                )

        def verify_public_result(candidate_url: str, expected_title: str):
            if candidate_url:
                try:
                    return verify_publication(candidate_url, expected_title)
                except (HTTPError, ValueError) as exc:
                    print(
                        f"Direct publication URL verification failed ({type(exc).__name__}); "
                        "checking the configured public blog index.",
                        file=sys.stderr,
                    )
            return find_publication_by_title(
                os.environ.get("BLOGPILOT_TISTORY_EDITOR_URL", ""), expected_title
            )

        submission = publish_official_editor(
            page,
            payload,
            PublicationMode(mode),
            verify_public=verify_public_result if mode == "AUTO_PUBLIC" else None,
            before_final_submit=authorize_final_action,
        )
        api_call(
            f"/api/v1/worker/tistory/{article_id}/complete",
            data={
                "outcome": submission.status,
                "publication_url": submission.url,
                "published_title": submission.title,
                "draft_id": submission.draft_id,
                "tistory_post_id": getattr(submission, "tistory_post_id", ""),
                "details": "Visible official-editor controls submitted once; result confirmed.",
            },
        )
        print(f"Automatic editor result recorded for article {article_id}: {submission.status}.")
        if os.environ.get("BLOGPILOT_TISTORY_WATCH_ENABLED", "").lower() in {"1", "true", "yes"}:
            target = configured_editor_url(os.environ.get("BLOGPILOT_TISTORY_EDITOR_URL", ""))
            page.goto(target, wait_until="domcontentloaded", timeout=45_000)
        return True
    except Exception as exc:
        heartbeat_stop.set()
        error_name = type(exc).__name__
        auth_expired = isinstance(exc, TistorySessionRequired)
        uncertain = isinstance(exc, PublicationResultUncertain) or automatic_submission_started
        report_state("AUTH_REQUIRED" if auth_expired else "ERROR", headless=headless)
        outcome = "PUBLISH_UNCERTAIN" if uncertain else "PUBLISH_FAILED"
        if auth_expired:
            detail = "Tistory authentication is required; sign in manually before a new job is claimed."
        elif isinstance(exc, TistoryEditorChanged):
            detail = editor_failure_detail(exc)
        elif isinstance(exc, PublicationNotAuthorized) and not uncertain or uncertain:
            detail = str(exc)[:900]
        else:
            detail = f"Publisher stopped with {error_name}; automatic retry is disabled."
        try:
            api_call(
                f"/api/v1/worker/tistory/{article_id}/complete",
                data={"outcome": outcome, "details": detail},
            )
        except (OSError, RuntimeError, ValueError) as report_exc:
            print(f"Could not record stopped result ({type(report_exc).__name__}).", file=sys.stderr)
        raise
    finally:
        heartbeat_stop.set()
        heartbeat_thread.join(timeout=2)


def watch_loop(
    page,
    editor_url: str,
    *,
    headless: bool,
    api=api_call,
    sleep=None,
    max_polls: int | None = None,
) -> None:
    """Poll the authenticated queue using one page and one persistent context."""
    from scripts.tistory_playwright import (
        TistoryEditorChanged,
        editor_title_field,
        is_login_or_challenge,
    )

    polls = 0
    editor_wait_reported = False

    def wait_for_next_poll() -> None:
        if sleep is not None:
            sleep(10)
        else:
            page.wait_for_timeout(10_000)

    while max_polls is None or polls < max_polls:
        polls += 1
        control = api("/api/v1/worker/tistory/control", method="GET")
        if control.get("paused"):
            report_state("PAUSED", headless=headless)
            wait_for_next_poll()
            continue
        if is_login_or_challenge(page):
            report_state("AUTH_REQUIRED", headless=headless)
            wait_for_next_poll()
            continue
        try:
            editor_title_field(page, wait_seconds=0)
        except TistoryEditorChanged:
            if not editor_wait_reported:
                print("After login, open the selected blog's official editor in this same window.")
                editor_wait_reported = True
            report_state("IDLE", headless=headless)
            wait_for_next_poll()
            continue
        editor_wait_reported = False
        try:
            process_queued_job(page, headless=headless)
        except Exception as exc:
            if type(exc).__name__ == "TistorySessionRequired" or is_login_or_challenge(page):
                report_state("AUTH_REQUIRED", headless=headless)
                wait_for_next_poll()
                continue
            report_state("ERROR", headless=headless)
            print(f"Publisher stopped after a claimed job ({type(exc).__name__}).", file=sys.stderr)
            raise
        report_state("IDLE", headless=headless)
        wait_for_next_poll()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("run-once",), nargs="?", default="run-once")
    parser.add_argument("--watch", action="store_true", help="Keep one browser context and poll the queue")
    parser.add_argument("--headless", action="store_true", help="Use a pre-authenticated profile without a visible window")
    args = parser.parse_args()
    watch = args.watch
    if watch and os.environ.get("BLOGPILOT_TISTORY_WATCH_ENABLED", "").lower() not in {"1", "true", "yes"}:
        print("Watch mode is disabled; set BLOGPILOT_TISTORY_WATCH_ENABLED=1 to opt in.", file=sys.stderr)
        return 2
    manager = context = None
    try:
        load_publication_runtime()
        queued = api_call("/api/v1/worker/tistory/queue", method="GET")
        if not watch and not queued.get("pending"):
            print("No editor-entry request is queued; the browser profile was not opened.")
            return 0
        report_state("ONLINE" if watch else "WORKING", headless=args.headless)
        manager, context = launch_browser(headless=args.headless)
        page = context.pages[0] if context.pages else context.new_page()
        from scripts.tistory_playwright import (
            TistorySessionRequired,
            configured_editor_url,
            editor_diagnostics,
            editor_title_field,
            is_login_or_challenge,
        )

        editor_url = configured_editor_url(os.environ.get("BLOGPILOT_TISTORY_EDITOR_URL", ""))
        origin = urlsplit(editor_url)
        context.grant_permissions(
            ["clipboard-read", "clipboard-write"],
            origin=f"{origin.scheme}://{origin.netloc}",
        )
        def navigate_editor():
            response = page.goto(editor_url, wait_until="domcontentloaded", timeout=45_000)
            if response is not None and response.status >= 400:
                raise RuntimeError(f"Official editor returned HTTP {response.status}")

        navigate_editor()
        if not watch:
            print("Tistory page structure: " + json.dumps(editor_diagnostics(page), ensure_ascii=False))
            if is_login_or_challenge(page):
                if args.headless:
                    report_state("AUTH_REQUIRED", headless=args.headless)
                    raise TistorySessionRequired("Session required; use a visible run-once window")
                while is_login_or_challenge(page):
                    report_state("AUTH_REQUIRED", headless=args.headless)
                    input("Complete official login in this window, then press Enter to recheck: ")
                    print("Tistory page structure: " + json.dumps(editor_diagnostics(page), ensure_ascii=False))
            editor_title_field(page, wait_seconds=20)
            if process_queued_job(page, headless=args.headless):
                print("Review the editor; the worker will now close after Enter.")
                input("Press Enter to close this dedicated browser profile: ")
            else:
                print("No editor-entry request is queued.")
            return 0

        print("Publisher watch is active; polling every 10 seconds. Ctrl+C stops the worker.")
        watch_loop(
            page,
            editor_url,
            headless=args.headless,
        )
        return 0
    except Exception as exc:  # noqa: BLE001 - any Playwright/UI error must fail closed
        error_name = type(exc).__name__
        state = "AUTH_REQUIRED" if error_name == "TistorySessionRequired" else "ERROR"
        report_state(state, headless=args.headless)
        if context is not None and not args.headless and sys.stdin.isatty():
            print("The dedicated browser remains open for inspection; no automatic close will occur.")
            try:
                input("Press Enter only when you want this worker to close its browser window: ")
            except EOFError:
                pass
        print(f"Tistory editor worker stopped ({error_name}).", file=sys.stderr)
        return 1
    finally:
        if context is not None:
            try:
                context.close()
            except Exception as close_error:  # noqa: BLE001 - context may already have closed
                print(f"Browser context already closed ({type(close_error).__name__}).", file=sys.stderr)
        if manager is not None:
            try:
                manager.stop()
            except Exception as stop_error:  # noqa: BLE001 - tolerate interrupted Playwright shutdown
                print(f"Playwright manager already stopped ({type(stop_error).__name__}).", file=sys.stderr)


if __name__ == "__main__":
    raise SystemExit(main())
