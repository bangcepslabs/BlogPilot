import sys
from pathlib import Path

from scripts import run_tistory_publisher as worker
from scripts import tistory_playwright


class FakePage:
    def __init__(self):
        self.navigations = []
        self.waits = []

    def goto(self, url, **_kwargs):
        self.navigations.append(url)

    def wait_for_timeout(self, milliseconds):
        self.waits.append(milliseconds)


def test_watch_reuses_same_page_for_successive_queue_polls(monkeypatch):
    page = FakePage()
    monkeypatch.setattr(tistory_playwright, "is_login_or_challenge", lambda _page: False)
    monkeypatch.setattr(tistory_playwright, "editor_title_field", lambda *_a, **_kw: object())
    handled = []
    states = []
    sleeps = []
    results = iter((True, False))
    monkeypatch.setattr(worker, "process_queued_job", lambda got, **_kw: handled.append(got) or next(results))
    monkeypatch.setattr(worker, "report_state", lambda state, **_kw: states.append(state))

    worker.watch_loop(
        page,
        "https://example.tistory.com/manage/newpost",
        headless=False,
        api=lambda path, **_kw: {"paused": False} if path.endswith("control") else {},
        sleep=sleeps.append,
        max_polls=2,
    )

    assert handled == [page, page]
    assert sleeps == [10, 10]
    assert states == ["IDLE", "IDLE"]


def test_watch_auth_required_does_not_process_or_claim(monkeypatch):
    page = FakePage()
    monkeypatch.setattr(tistory_playwright, "is_login_or_challenge", lambda _page: True)
    states = []
    monkeypatch.setattr(worker, "report_state", lambda state, **_kw: states.append(state))
    monkeypatch.setattr(worker, "process_queued_job", lambda *_a, **_kw: (_ for _ in ()).throw(AssertionError()))

    worker.watch_loop(
        page,
        "https://example.tistory.com/manage/newpost",
        headless=False,
        api=lambda _path, **_kw: {"paused": False},
        sleep=lambda _seconds: None,
        max_polls=2,
    )

    assert states == ["AUTH_REQUIRED", "AUTH_REQUIRED"]
    assert not page.navigations


def test_watch_uses_browser_wait_to_keep_events_processed(monkeypatch):
    page = FakePage()
    monkeypatch.setattr(tistory_playwright, "is_login_or_challenge", lambda _page: True)
    monkeypatch.setattr(worker, "report_state", lambda *_a, **_kw: None)
    monkeypatch.setattr(worker, "process_queued_job", lambda *_a, **_kw: (_ for _ in ()).throw(AssertionError()))

    worker.watch_loop(
        page,
        "https://example.tistory.com/manage/newpost",
        headless=False,
        api=lambda _path, **_kw: {"paused": False},
        max_polls=2,
    )

    assert page.waits == [10_000, 10_000]
    assert not page.navigations


def test_publisher_launch_keeps_chromium_sandbox_enabled(monkeypatch, tmp_path):
    import types

    captured = {}

    class BrowserType:
        def launch_persistent_context(self, profile, **kwargs):
            captured["profile"] = profile
            captured.update(kwargs)
            return object()

    class Manager:
        chromium = BrowserType()

        def start(self):
            return self

    sync_api = types.ModuleType("playwright.sync_api")
    sync_api.sync_playwright = Manager
    monkeypatch.setitem(sys.modules, "playwright", types.ModuleType("playwright"))
    monkeypatch.setitem(sys.modules, "playwright.sync_api", sync_api)
    monkeypatch.setattr(worker, "profile_path", lambda: tmp_path)

    manager, context = worker.launch_browser(headless=False)

    assert manager is not None and context is not None
    assert captured["chromium_sandbox"] is True
    assert captured["headless"] is False


def test_publisher_unit_uses_bounded_failure_restart_and_private_x11_auth():
    root = Path(__file__).resolve().parents[1]
    unit = (root / "deploy/systemd/blogpilot-tistory-publisher.service").read_text(encoding="utf-8")
    wrapper = (root / "scripts/run_tistory_publisher_xvfb.sh").read_text(encoding="utf-8")

    assert "StartLimitBurst=3" in unit
    assert "Restart=on-failure" in unit
    assert "RestartSec=10s" in unit
    assert "User=blogpilot-publisher" in unit
    assert "-auth \"$XAUTHORITY\"" in wrapper
    assert "-nolisten tcp" in wrapper
    assert "xauth -f \"$authority_file\" -q" in wrapper


def test_watch_paused_does_not_process_or_claim(monkeypatch):
    page = FakePage()
    states = []
    monkeypatch.setattr(worker, "report_state", lambda state, **_kw: states.append(state))
    monkeypatch.setattr(worker, "process_queued_job", lambda *_a, **_kw: (_ for _ in ()).throw(AssertionError()))

    worker.watch_loop(
        page,
        "https://example.tistory.com/manage/newpost",
        headless=False,
        api=lambda _path, **_kw: {"paused": True},
        sleep=lambda _seconds: None,
        max_polls=2,
    )

    assert states == ["PAUSED", "PAUSED"]
    assert not page.navigations


def test_nonempty_unsaved_editor_is_not_claimed_again(monkeypatch):
    page = FakePage()
    calls = []
    monkeypatch.setattr(tistory_playwright, "editor_title_field", lambda *_a, **_kw: object())
    monkeypatch.setattr(tistory_playwright, "editor_is_blank", lambda _page: False)
    monkeypatch.setattr(worker, "api_call", lambda *args, **_kw: calls.append(args))

    assert worker.process_queued_job(page, headless=False) is False
    assert calls == []


def test_watch_waits_without_claim_when_login_landed_outside_editor(monkeypatch):
    page = FakePage()
    states = []
    monkeypatch.setattr(tistory_playwright, "is_login_or_challenge", lambda _page: False)
    def missing_editor(*_args, **_kwargs):
        raise tistory_playwright.TistoryEditorChanged("no editor")
    monkeypatch.setattr(tistory_playwright, "editor_title_field", missing_editor)
    monkeypatch.setattr(worker, "report_state", lambda state, **_kw: states.append(state))
    monkeypatch.setattr(worker, "process_queued_job", lambda *_a, **_kw: (_ for _ in ()).throw(AssertionError()))

    worker.watch_loop(
        page,
        "https://example.tistory.com/manage/newpost",
        headless=False,
        api=lambda _path, **_kw: {"paused": False},
        sleep=lambda _seconds: None,
        max_polls=1,
    )

    assert states == ["IDLE"]
    assert not page.navigations
def test_watch_mode_is_disabled_without_explicit_opt_in(monkeypatch):
    monkeypatch.delenv("BLOGPILOT_TISTORY_WATCH_ENABLED", raising=False)
    monkeypatch.setattr(sys, "argv", ["run_tistory_publisher.py", "--watch"])
    assert worker.main() == 2
