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
from pathlib import Path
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
        str(profile_path()), headless=headless, viewport={"width": 1440, "height": 1000}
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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("run-once",))
    parser.add_argument("--headless", action="store_true", help="Use a pre-authenticated profile without a visible window")
    args = parser.parse_args()
    manager = context = None
    article_id = None
    try:
        queued = api_call("/api/v1/worker/tistory/queue", method="GET")
        if not queued.get("pending"):
            print("No editor-entry request is queued; the browser profile was not opened.")
            return 0
        report_state("WORKING", headless=args.headless)
        manager, context = launch_browser(headless=args.headless)
        page = context.pages[0] if context.pages else context.new_page()
        from tistory_playwright import (
            TistoryEditorChanged,
            TistorySessionRequired,
            configured_editor_url,
            editor_diagnostics,
            editor_title_field,
            enter_official_editor,
            is_login_or_challenge,
        )

        editor_url = configured_editor_url(os.environ.get("BLOGPILOT_TISTORY_EDITOR_URL", ""))
        origin = urlsplit(editor_url)
        context.grant_permissions(
            ["clipboard-read", "clipboard-write"],
            origin=f"{origin.scheme}://{origin.netloc}",
        )
        response = page.goto(editor_url, wait_until="domcontentloaded", timeout=45_000)
        print(f"Tistory navigation HTTP status: {response.status if response else 'unknown'}")
        print("Tistory page structure: " + json.dumps(editor_diagnostics(page), ensure_ascii=False))
        if response is not None and response.status >= 400:
            raise TistoryEditorChanged(
                f"Official editor returned HTTP {response.status}; no job was claimed"
            )
        if is_login_or_challenge(page):
            if args.headless:
                report_state("AUTH_REQUIRED", headless=args.headless)
                raise TistorySessionRequired("Session required; complete login in a visible run-once window")
            while is_login_or_challenge(page):
                report_state("AUTH_REQUIRED", headless=args.headless)
                print("Complete Tistory login or account verification in this same browser window.")
                input("After the official editor appears, press Enter to recheck without closing the browser: ")
                print("Tistory page structure: " + json.dumps(editor_diagnostics(page), ensure_ascii=False))

        # Confirm the blog-specific editor is loaded before consuming a queued job.
        editor_title_field(page, wait_seconds=20)
        result = api_call("/api/v1/worker/tistory/claim-next")
        if result.get("status") == "idle":
            print("No editor-entry request is queued.")
            return 0
        article_id = int(result["article_id"])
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
        report_state("READY", headless=args.headless)
        entry = enter_official_editor(page, payload)
        if not (entry.title_entered and entry.body_entered) or entry.publication_submitted:
            raise TistoryEditorChanged("Editor verification did not pass")
        if not (entry.category_entered and entry.tags_entered):
            raise TistoryEditorChanged(
                "Editor metadata verification failed: "
                f"category_entered={entry.category_entered}; tags_entered={entry.tags_entered}"
            )
        api_call(
            f"/api/v1/worker/tistory/{article_id}/complete",
            data={
                "outcome": "EDITOR_READY",
                "details": (
                    f"category_entered={entry.category_entered}; "
                    f"tags_entered={entry.tags_entered}; manual review required"
                ),
            },
        )
        print(
            "Title/body entered. "
            f"Category entered: {entry.category_entered}; tags entered: {entry.tags_entered}. "
            "Complete any unavailable fields manually."
        )
        print("No save or publish action was submitted. Review the browser before closing it.")
        input("Press Enter to close this dedicated browser profile: ")
        return 0
    except Exception as exc:  # noqa: BLE001 - any Playwright/UI error must fail closed
        error_name = type(exc).__name__
        state = "AUTH_REQUIRED" if error_name == "TistorySessionRequired" else "ERROR"
        report_state(state, headless=args.headless)
        if article_id is not None:
            detail = (
                str(exc)[:900]
                if error_name in {"TistorySessionRequired", "TistoryEditorChanged"}
                else f"Worker stopped with {error_name}; inspect the official editor manually."
            )
            outcome = "PUBLISH_FAILED" if error_name == "TistorySessionRequired" else "PUBLISH_UNCERTAIN"
            try:
                api_call(
                    f"/api/v1/worker/tistory/{article_id}/complete",
                    data={"outcome": outcome, "details": detail},
                )
            except (OSError, RuntimeError, ValueError) as report_exc:
                print(
                    f"Could not record the failed attempt ({type(report_exc).__name__}).",
                    file=sys.stderr,
                )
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
            context.close()
        if manager is not None:
            manager.stop()


if __name__ == "__main__":
    raise SystemExit(main())
