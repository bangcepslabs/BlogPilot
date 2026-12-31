import shutil
import subprocess
from pathlib import Path

import pytest

from app.services.ai.providers import CodexExecutionError
from scripts import run_codex_job


def test_worker_uses_configured_codex_path(monkeypatch):
    monkeypatch.setenv("BLOGPILOT_CODEX_CLI", "/opt/codex/bin/codex")
    monkeypatch.setattr("scripts.run_codex_job.shutil.which", lambda value: value)
    assert run_codex_job.resolve_codex_executable() == "/opt/codex/bin/codex"


def test_worker_only_accepts_loopback_service_url(monkeypatch):
    monkeypatch.setattr(run_codex_job, "BASE_URL", "http://127.0.0.1:8091")
    assert run_codex_job.local_base_url_is_valid() is True
    monkeypatch.setattr(run_codex_job, "BASE_URL", "https://blogpilot.example")
    assert run_codex_job.local_base_url_is_valid() is False


def test_worker_rejects_loopback_https_credentials_and_non_local_hosts(monkeypatch):
    for url in (
        "http://user@127.0.0.1:8091",
        "http://192.168.1.10:8091",
        "https://localhost:8091",
    ):
        monkeypatch.setattr(run_codex_job, "BASE_URL", url)
        assert run_codex_job.local_base_url_is_valid() is False


def test_queue_watch_stays_idle_and_never_invokes_provider_while_paused(monkeypatch):
    calls = []

    def api(path, *, method, payload=None):
        calls.append((path, method, payload))
        if path.endswith("/queue/status"):
            return {"enabled": False}
        return {"status": "recorded"}

    class Provider:
        def generate(self, prompt):
            raise AssertionError("paused queue must not call Codex")

    monkeypatch.setattr(run_codex_job, "api_json", api)
    slept = []
    assert run_codex_job.queue_watch(
        Provider(), max_cycles=2, sleeper=slept.append
    ) == 0
    assert slept == [10, 10]
    assert [item[2]["queue_state"] for item in calls if item[0].endswith("/worker/status")] == [
        "PAUSED",
        "PAUSED",
    ]


def test_queue_watch_stops_without_claiming_when_persisted_stop_state_is_present(monkeypatch):
    calls = []

    def api(path, *, method, payload=None):
        calls.append((path, payload))
        if path.endswith("/queue/status"):
            return {"enabled": True, "queue_state": "LIMIT_REACHED"}
        raise AssertionError("a durable stop must be handled before a queue claim")

    class Provider:
        def generate(self, prompt):
            raise AssertionError("a stopped queue must not invoke Codex")

    monkeypatch.setattr(run_codex_job, "api_json", api)
    assert run_codex_job.queue_watch(Provider(), max_cycles=1, sleeper=lambda _: None) == 1
    assert calls == [("/api/v1/worker/queue/status", None)]


def test_queue_watch_runs_only_server_claimed_single_correction(monkeypatch):
    calls = []

    def api(path, *, method, payload=None):
        calls.append((path, payload))
        if path.endswith("/queue/status"):
            return {"enabled": True, "queue_state": "IDLE"}
        if path.endswith("/queue/claim-next"):
            return {"status": "HOST_CLI_RUNNING", "job_id": 21, "prompt": "original"}
        if path.endswith("/21/complete"):
            return {"job": {"status": "REVIEW_PENDING"}, "article": {"id": 31, "status": "REVIEW_PENDING"}}
        if path.endswith("/correction/claim"):
            return {"job_id": 21, "attempt": 1, "prompt": "correct only listed failures"}
        if path.endswith("/correction/complete"):
            return {"job": {"status": "REVIEW_PENDING"}, "article": {"id": 31, "status": "REVIEW_PENDING"}}
        return {"status": "recorded"}

    class Provider:
        def __init__(self):
            self.prompts = []

        def generate(self, prompt):
            self.prompts.append(prompt)
            return "result"

    provider = Provider()
    monkeypatch.setattr(run_codex_job, "api_json", api)
    assert run_codex_job.queue_watch(provider, max_cycles=1, sleeper=lambda _: None) == 0
    assert provider.prompts == ["original", "correct only listed failures"]
    assert sum(path.endswith("/correction/claim") for path, _ in calls) == 1
    assert sum(path.endswith("/correction/complete") for path, _ in calls) == 1


@pytest.mark.parametrize(
    ("failure_kind", "authentication_error", "expected_state"),
    [
        ("usage_limit", False, "LIMIT_REACHED"),
        ("authentication", True, "AUTH_REQUIRED"),
        ("network", False, "PAUSED"),
        ("unknown", False, "PAUSED"),
    ],
)
def test_queue_watch_persists_stop_state_without_retrying_claimed_job(
    monkeypatch, failure_kind, authentication_error, expected_state
):
    calls = []

    def api(path, *, method, payload=None):
        calls.append((path, payload))
        if path.endswith("/queue/status"):
            return {"enabled": True, "queue_state": "IDLE"}
        if path.endswith("/claim-next"):
            return {"status": "HOST_CLI_RUNNING", "job_id": 4, "prompt": "fixture"}
        return {"status": "recorded"}

    class Provider:
        def generate(self, prompt):
            raise CodexExecutionError(
                "fixture failure",
                failure_kind=failure_kind,
                authentication_error=authentication_error,
            )

    monkeypatch.setattr(run_codex_job, "api_json", api)
    assert run_codex_job.queue_watch(Provider(), max_cycles=1, sleeper=lambda _: None) == 1
    status = next(payload for path, payload in calls if path.endswith("/worker/status"))
    assert status["queue_state"] == expected_state
    assert any(path.endswith("/generation-jobs/4/fail") for path, _ in calls)
    assert not any(path.endswith("/claim-next") for path, _ in calls[2:])


@pytest.mark.parametrize("persisted_state", ["LIMIT_REACHED", "PAUSED"])
def test_worker_startup_does_not_clear_persisted_stop(monkeypatch, persisted_state):
    calls = []

    class Provider:
        def __init__(self, **kwargs):
            pass

        def _require_chatgpt_login(self):
            return None

        def generate(self, prompt):
            raise AssertionError("a persisted stop must prevent provider execution")

    def api(path, *, method, payload=None):
        calls.append((path, payload))
        if path.endswith("/queue/status"):
            return {"enabled": True, "queue_state": persisted_state, "waiting": True}
        return {"status": "recorded"}

    monkeypatch.setattr(run_codex_job, "CodexProvider", Provider)
    monkeypatch.setattr(run_codex_job, "resolve_codex_executable", lambda: "codex")
    monkeypatch.setattr(run_codex_job, "api_json", api)
    monkeypatch.setattr(run_codex_job.sys, "argv", ["run_codex_job.py", "--watch"])
    monkeypatch.setenv("BLOGPILOT_WORKER_TOKEN", "test-only-token")
    monkeypatch.setattr(run_codex_job, "WORKER_TOKEN", "test-only-token")

    assert run_codex_job.main() == 1
    startup = next(payload for path, payload in calls if path.endswith("/worker/status"))
    assert startup["queue_state"] is None
    assert not any(path.endswith("/queue/claim-next") for path, _ in calls)


def test_systemd_workers_use_python_312_venv_and_never_restart_automatically():
    root = Path(__file__).resolve().parents[1]
    one_shot = (root / "deploy/systemd/blogpilot-codex@.service").read_text(encoding="utf-8")
    queue = (root / "deploy/systemd/blogpilot-worker.service").read_text(encoding="utf-8")
    assert "Restart=no" in one_shot
    assert "/opt/blogpilot-runtime/venv/bin/python" in one_shot
    assert "Restart=no" in queue
    assert "/opt/blogpilot-runtime/venv/bin/python" in queue
    assert "--watch" in queue


@pytest.mark.skipif(shutil.which("bash") is None, reason="bash is available in the Linux worker environment")
def test_linux_worker_entrypoint_has_valid_bash_syntax():
    script = Path(__file__).resolve().parents[1] / "scripts/run_codex_job_linux.sh"
    text = script.read_text(encoding="utf-8").replace("\r\n", "\n")
    result = subprocess.run(["bash", "-n"], check=False, input=text, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
