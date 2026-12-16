from pathlib import Path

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


def test_systemd_workers_use_python_312_venv_and_never_restart_automatically():
    root = Path(__file__).resolve().parents[1]
    one_shot = (root / "deploy/systemd/blogpilot-codex@.service").read_text(encoding="utf-8")
    queue = (root / "deploy/systemd/blogpilot-worker.service").read_text(encoding="utf-8")
    assert "Restart=no" in one_shot
    assert "/opt/blogpilot-runtime/venv/bin/python" in one_shot
    assert "Restart=no" in queue
    assert "/opt/blogpilot-runtime/venv/bin/python" in queue
    assert "--watch" in queue
