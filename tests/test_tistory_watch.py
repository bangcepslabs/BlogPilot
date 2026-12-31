import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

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


def test_missing_publication_runtime_dependencies_fail_before_queue_claim(monkeypatch):
    calls = []

    def fail_preflight():
        raise RuntimeError("Publisher runtime is missing sqlalchemy")

    monkeypatch.setattr(worker, "load_publication_runtime", fail_preflight)
    monkeypatch.setattr(worker, "api_call", lambda path, **_kwargs: calls.append(path) or {})

    with pytest.raises(RuntimeError, match="missing sqlalchemy"):
        worker.process_queued_job(FakePage(), headless=False)

    assert calls == []


def test_editor_failure_history_contains_actionable_reason_without_article_text():
    error = tistory_playwright.TistoryEditorChanged(
        "The visible editor completion control was not found"
    )

    detail = worker.editor_failure_detail(error)

    assert detail == (
        "Editor validation stopped before a final submit: "
        "The visible editor completion control was not found"
    )
    assert "title=" not in detail
    assert "body=" not in detail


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


def test_publisher_unit_uses_operator_verified_read_only_browser_path():
    unit = Path("deploy/systemd/blogpilot-tistory-publisher.service").read_text(encoding="utf-8")
    assert "Environment=PLAYWRIGHT_BROWSERS_PATH=/opt/blogpilot-browser" in unit
    assert "ReadOnlyPaths=/opt/blogpilot-browser" in unit
    assert "ReadWritePaths=/var/lib/blogpilot-publisher /tmp" in unit
    assert "NoNewPrivileges=true" in unit
    assert "ProtectSystem=strict" in unit
    assert "ProtectHome=true" in unit
    assert "--no-sandbox" not in unit


def test_publisher_wrapper_term_stop_succeeds_but_real_worker_failure_is_not_hidden(tmp_path):
    source = Path("scripts/run_tistory_publisher_xvfb.sh").read_text(encoding="utf-8")
    xvfb = tmp_path / "xvfb"
    xvfb.write_text("#!/bin/sh\nexec sleep 60\n", encoding="utf-8")
    xvfb.chmod(0o700)
    worker_stub = tmp_path / "worker"
    worker_stub.write_text(
        "#!/bin/sh\n"
        "touch \"$WORKER_READY\"\n"
        "if [ \"$WORKER_MODE\" = fail ]; then exit 23; fi\n"
        "if [ \"$WORKER_MODE\" = term ]; then kill -TERM \"$$\"; fi\n"
        "exec sleep 60\n",
        encoding="utf-8",
    )
    worker_stub.chmod(0o700)
    bindir = tmp_path / "bin"
    bindir.mkdir()
    for command, body in {
        "mcookie": "printf 'test-cookie\\n'\n",
        "xauth": "cat >/dev/null\n",
        "xdpyinfo": "exit 0\n",
    }.items():
        path = bindir / command
        path.write_text(f"#!/bin/sh\n{body}", encoding="utf-8")
        path.chmod(0o700)
    source = source.replace(
        "authority_file=/var/lib/blogpilot-publisher/Xauthority",
        f"authority_file={tmp_path / 'Xauthority'}",
    ).replace("/usr/bin/Xvfb", str(xvfb)).replace(
        "/opt/blogpilot-publisher/venv/bin/python /opt/blogpilot/scripts/run_tistory_publisher.py --watch &",
        f"{worker_stub} &",
    )
    wrapper = tmp_path / "publisher-wrapper.sh"
    wrapper.write_text(source, encoding="utf-8")
    env = {**os.environ, "PATH": f"{bindir}{os.pathsep}{os.environ['PATH']}",
           "WORKER_READY": str(tmp_path / "worker-ready"), "WORKER_MODE": "wait"}

    supervisor = subprocess.Popen(["bash", str(wrapper)], env=env)
    deadline = time.monotonic() + 5
    ready = Path(env["WORKER_READY"])
    while not ready.exists() and supervisor.poll() is None and time.monotonic() < deadline:
        time.sleep(0.02)
    assert ready.exists()
    supervisor.terminate()
    assert supervisor.wait(timeout=5) == 0

    env["WORKER_READY"] = str(tmp_path / "worker-failed-ready")
    env["WORKER_MODE"] = "fail"
    failed = subprocess.run(["bash", str(wrapper)], env=env, check=False, timeout=5)
    assert failed.returncode == 23

    env["WORKER_READY"] = str(tmp_path / "worker-terminated-ready")
    env["WORKER_MODE"] = "term"
    terminated_worker = subprocess.run(["bash", str(wrapper)], env=env, check=False, timeout=5)
    assert terminated_worker.returncode == 143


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


def test_watch_propagates_claimed_job_failure_to_systemd_process(monkeypatch):
    page = FakePage()
    monkeypatch.setattr(tistory_playwright, "is_login_or_challenge", lambda _page: False)
    monkeypatch.setattr(tistory_playwright, "editor_title_field", lambda *_a, **_kw: object())
    monkeypatch.setattr(worker, "report_state", lambda *_a, **_kw: None)
    monkeypatch.setattr(
        worker,
        "process_queued_job",
        lambda *_a, **_kw: (_ for _ in ()).throw(RuntimeError("fixture completion API failure")),
    )

    import pytest

    with pytest.raises(RuntimeError, match="fixture completion API failure"):
        worker.watch_loop(
            page,
            "https://example.tistory.com/manage/newpost",
            headless=False,
            api=lambda _path, **_kw: {"paused": False},
            sleep=lambda _seconds: None,
            max_polls=1,
        )


def test_long_running_publisher_task_refreshes_running_heartbeat(monkeypatch):
    reports = []
    monkeypatch.setattr(
        worker,
        "report_state",
        lambda state, **kwargs: reports.append((state, kwargs.get("headless"))),
    )

    stop, thread = worker.start_task_heartbeat(headless=True, interval_seconds=0.01)
    time.sleep(0.045)
    stop.set()
    thread.join(timeout=1)

    assert not thread.is_alive()
    assert reports
    assert all(item == ("RUNNING", True) for item in reports)
def test_watch_mode_is_disabled_without_explicit_opt_in(monkeypatch):
    monkeypatch.delenv("BLOGPILOT_TISTORY_WATCH_ENABLED", raising=False)
    monkeypatch.setattr(sys, "argv", ["run_tistory_publisher.py", "--watch"])
    assert worker.main() == 2
