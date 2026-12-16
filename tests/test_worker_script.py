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
