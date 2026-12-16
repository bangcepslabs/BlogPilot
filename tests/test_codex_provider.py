import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.services.ai.providers import CodexExecutionError, CodexProvider


def test_codex_provider_uses_chatgpt_auth_read_only_and_returns_saved_final_message(monkeypatch):
    calls = []

    def fake_run(args, **kwargs):
        calls.append((args, kwargs))
        if args[1:3] == ["login", "status"]:
            return SimpleNamespace(returncode=0, stdout="", stderr="Logged in using ChatGPT")
        if args[0] == "git":
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        output_file = Path(args[args.index("--output-last-message") + 1])
        output_file.write_text("# Final draft\n", encoding="utf-8")
        return SimpleNamespace(returncode=0, stdout="progress and non-final text", stderr="")

    monkeypatch.setattr("app.services.ai.providers.subprocess.run", fake_run)
    result = CodexProvider(timeout_seconds=60).generate("Write an outline about SQLite backups.")

    assert result == "# Final draft"
    assert len(calls) == 3
    login_args, login_options = calls[0]
    assert login_args == ["codex", "login", "status"]
    assert login_options["shell"] is False
    assert login_options["encoding"] == "utf-8"
    assert login_options["errors"] == "replace"

    git_args, git_options = calls[1]
    assert git_args[:3] == ["git", "init", "--quiet"]
    assert git_options["shell"] is False
    assert git_options["cwd"] != Path.cwd()

    exec_args, exec_options = calls[2]
    assert exec_args[1:7] == [
        "exec",
        "--ephemeral",
        "--ignore-user-config",
        "--sandbox",
        "read-only",
        "--output-last-message",
    ]
    assert exec_args[-1] == "Write an outline about SQLite backups."
    assert exec_options["shell"] is False
    assert exec_options["timeout"] == 60
    assert exec_options["cwd"] != Path.cwd()


def test_codex_provider_rejects_api_key_auth_without_starting_generation(monkeypatch):
    calls = []

    def fake_run(args, **kwargs):
        calls.append(args)
        return SimpleNamespace(returncode=0, stdout="Logged in using API key", stderr="")

    monkeypatch.setattr("app.services.ai.providers.subprocess.run", fake_run)
    with pytest.raises(CodexExecutionError, match="ChatGPT") as error:
        CodexProvider().generate("draft")
    assert calls == [["codex", "login", "status"]]
    assert error.value.authentication_error is True


def test_codex_provider_classifies_runtime_auth_error_without_returning_cli_output(monkeypatch):
    def fake_run(args, **kwargs):
        if args[1:3] == ["login", "status"]:
            return SimpleNamespace(returncode=0, stdout="Logged in using ChatGPT", stderr="")
        if args[0] == "git":
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        return SimpleNamespace(returncode=1, stdout="", stderr="401 Unauthorized private-token-value")

    monkeypatch.setattr("app.services.ai.providers.subprocess.run", fake_run)
    with pytest.raises(CodexExecutionError) as error:
        CodexProvider().generate("test-only prompt")
    assert error.value.authentication_error is True
    assert "private-token-value" not in str(error.value)


def test_codex_provider_removes_api_keys_and_custom_api_endpoints_from_child_env(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "do-not-forward")
    monkeypatch.setenv("CODEX_API_KEY", "do-not-forward")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://example.invalid")
    provider = CodexProvider()

    env = provider._environment()

    assert "OPENAI_API_KEY" not in env
    assert "CODEX_API_KEY" not in env
    assert "OPENAI_BASE_URL" not in env
    assert env["GIT_CONFIG_NOSYSTEM"] == "1"
    assert env["GIT_CONFIG_GLOBAL"]


def test_codex_provider_does_not_retry_a_failed_exec(monkeypatch):
    calls = []

    def fake_run(args, **kwargs):
        calls.append(args)
        if args[1:3] == ["login", "status"]:
            return SimpleNamespace(returncode=0, stdout="Logged in using ChatGPT", stderr="")
        if args[0] == "git":
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        return SimpleNamespace(returncode=1, stdout="private diagnostic", stderr="secret")

    monkeypatch.setattr("app.services.ai.providers.subprocess.run", fake_run)
    with pytest.raises(CodexExecutionError, match="status 1") as error:
        CodexProvider().generate("draft")
    assert len(calls) == 3
    assert "secret" not in str(error.value)
    assert "private diagnostic" not in str(error.value)


def test_codex_provider_timeout_stops_without_retry(monkeypatch):
    calls = []

    def fake_run(args, **kwargs):
        calls.append(args)
        if args[1:3] == ["login", "status"]:
            return SimpleNamespace(returncode=0, stdout="Logged in using ChatGPT", stderr="")
        if args[0] == "git":
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        raise subprocess.TimeoutExpired(args, timeout=kwargs["timeout"])

    monkeypatch.setattr("app.services.ai.providers.subprocess.run", fake_run)
    with pytest.raises(CodexExecutionError, match="timed out"):
        CodexProvider(timeout_seconds=5).generate("draft")
    assert len(calls) == 3


@pytest.mark.parametrize("prompt", ["", "   ", "x" * 20_001])
def test_codex_provider_rejects_empty_or_oversized_prompts(prompt):
    with pytest.raises(ValueError):
        CodexProvider().generate(prompt)
