import os
import subprocess
import tempfile
from pathlib import Path
from typing import ClassVar, Protocol


class AIProvider(Protocol):
    @property
    def status(self) -> str: ...
    def generate(self, prompt: str) -> str: ...


class DisabledAIProvider:
    status = "disabled"

    def generate(self, prompt: str) -> str:
        raise RuntimeError("AI generation is disabled")


class MockAIProvider:
    status = "mock"

    def generate(self, prompt: str) -> str:
        return f"[MOCK ? no network request] {prompt[:200]}"


class CodexExecutionError(RuntimeError):
    """A safe, user-facing Codex CLI failure without subprocess output."""

    def __init__(
        self,
        message: str,
        *,
        authentication_error: bool = False,
        failure_kind: str = "unknown",
    ):
        super().__init__(message)
        self.authentication_error = authentication_error
        self.failure_kind = failure_kind


def classify_codex_failure(output: str) -> str:
    """Classify only recognizable CLI text; Codex does not document stable quota exit codes."""
    value = output.casefold()
    if any(marker in value for marker in (
        "rate limit exceeded", "usage limit reached", "usage limit exceeded",
        "you've reached your codex limit", "codex usage limit", "quota exceeded",
        "http 429", "status code 429", "too many requests",
    )):
        return "usage_limit"
    if any(marker in value for marker in (
        "not authenticated", "authentication required", "unauthorized", "login required",
    )):
        return "authentication"
    if any(marker in value for marker in (
        "connection refused", "connection reset", "failed to connect", "connection timed out",
        "temporary failure in name resolution", "name or service not known", "network is unreachable",
        "dns resolution failed", "could not resolve host",
    )):
        return "network"
    return "unknown"


class CodexProvider:
    """Run one explicit Codex CLI request in a fresh read-only Git workspace.

    This adapter is intentionally not wired to the application or scheduler.
    The official CLI and a ChatGPT-authenticated Codex session must be available
    in the same OS environment as this Python process.
    """

    status = "codex_cli"
    _secret_env_names: ClassVar[frozenset[str]] = frozenset(
        {
            "OPENAI_API_KEY",
            "CODEX_API_KEY",
            "CODEX_ACCESS_TOKEN",
            "OPENAI_BASE_URL",
            "OPENAI_API_BASE",
            "CODEX_BASE_URL",
        }
    )
    _environment_allowlist: ClassVar[frozenset[str]] = frozenset(
        {
            "PATH",
            "HOME",
            "USERPROFILE",
            "APPDATA",
            "LOCALAPPDATA",
            "SYSTEMROOT",
            "WINDIR",
            "TEMP",
            "TMP",
            "TMPDIR",
            "CODEX_HOME",
            "LANG",
            "LC_ALL",
            "TERM",
            "NO_COLOR",
        }
    )

    def __init__(self, executable: str = "codex", timeout_seconds: int = 180):
        if not 1 <= timeout_seconds <= 900:
            raise ValueError("timeout_seconds must be between 1 and 900")
        self.executable = executable
        self.timeout_seconds = timeout_seconds

    def _environment(self) -> dict[str, str]:
        env = {
            name: value
            for name, value in os.environ.items()
            if name.upper() in self._environment_allowlist
            and name.upper() not in self._secret_env_names
        }
        env["GIT_CONFIG_NOSYSTEM"] = "1"
        env["GIT_CONFIG_GLOBAL"] = os.devnull
        return env

    def _run(
        self, args: list[str], *, cwd: Path | None = None, timeout: int
    ) -> subprocess.CompletedProcess:
        try:
            return subprocess.run(
                args,
                cwd=cwd,
                env=self._environment(),
                shell=False,
                check=False,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
            )
        except subprocess.TimeoutExpired as exc:
            raise CodexExecutionError("Codex CLI timed out; no automatic retry was attempted") from exc
        except (OSError, ValueError) as exc:
            raise CodexExecutionError("Codex CLI could not be started") from exc

    def _require_chatgpt_login(self) -> None:
        result = self._run([self.executable, "login", "status"], timeout=10)
        status_output = f"{result.stdout}\n{result.stderr}".lower()
        if result.returncode != 0 or "logged in using chatgpt" not in status_output:
            raise CodexExecutionError(
                "Codex CLI is not authenticated with ChatGPT; API-key auth is not accepted",
                authentication_error=True,
            )

    def generate(self, prompt: str) -> str:
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("prompt must not be empty")
        if len(prompt) > 20_000:
            raise ValueError("prompt exceeds the 20,000 character limit")

        self._require_chatgpt_login()

        try:
            with tempfile.TemporaryDirectory(prefix="blogpilot-codex-") as temp_dir:
                workspace = Path(temp_dir).resolve()
                with tempfile.TemporaryDirectory(prefix="blogpilot-git-template-") as template_dir:
                    git = self._run(
                        ["git", "init", "--quiet", "--template", template_dir],
                        cwd=workspace,
                        timeout=10,
                    )
                if git.returncode != 0:
                    raise CodexExecutionError("Could not create the isolated Codex workspace")

                output_path = workspace / "final-response.md"
                command = [
                    self.executable,
                    "exec",
                    "--ephemeral",
                    "--ignore-user-config",
                    "--sandbox",
                    "read-only",
                    "--output-last-message",
                    str(output_path),
                    prompt,
                ]
                result = self._run(command, cwd=workspace, timeout=self.timeout_seconds)
                if result.returncode != 0:
                    output = f"{result.stdout}\n{result.stderr}".lower()
                    failure_kind = classify_codex_failure(output)
                    raise CodexExecutionError(
                        f"Codex CLI exited with status {result.returncode}; no automatic retry was attempted",
                        authentication_error=failure_kind == "authentication",
                        failure_kind=failure_kind,
                    )
                if not output_path.is_file():
                    raise CodexExecutionError("Codex CLI did not produce its final response file")
                response = output_path.read_text(encoding="utf-8").strip()
                if not response:
                    raise CodexExecutionError("Codex CLI produced an empty final response")
                return response
        except CodexExecutionError:
            raise
        except (OSError, UnicodeError, subprocess.SubprocessError) as exc:
            raise CodexExecutionError("Codex CLI result could not be read") from exc
