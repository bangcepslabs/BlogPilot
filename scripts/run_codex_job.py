"""Manually run one claimed BlogPilot draft job with the host Codex CLI."""

from __future__ import annotations

import json
import os
import shutil
import sys
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import ProxyHandler, Request, build_opener

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.ai.providers import CodexProvider

BASE_URL = os.environ.get("BLOGPILOT_BASE_URL", "http://127.0.0.1:8091").rstrip("/")
WORKER_TOKEN = os.environ.get("BLOGPILOT_WORKER_TOKEN", "")
OPENER = build_opener(ProxyHandler({}))


def resolve_codex_executable() -> str | None:
    candidate = os.environ.get("BLOGPILOT_CODEX_CLI", "codex")
    return shutil.which(candidate)


def local_base_url_is_valid() -> bool:
    parsed = urlparse(BASE_URL)
    return parsed.scheme == "http" and parsed.hostname in {"127.0.0.1", "localhost", "::1"} and not parsed.username


def api_json(path: str, *, method: str, payload: dict | None = None) -> dict:
    body = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = Request(
        f"{BASE_URL}{path}",
        data=body,
        method=method,
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {WORKER_TOKEN}"},
    )
    with OPENER.open(request, timeout=15) as response:
        return json.loads(response.read().decode("utf-8"))


def report_worker_status(
    *, available: bool, authenticated: bool, error_code: str, queue_state: str | None
) -> None:
    api_json(
        "/api/v1/worker/status",
        method="POST",
        payload={
            "available": available,
            "chatgpt_authenticated": authenticated,
            "error_code": error_code,
            "queue_state": queue_state,
        },
    )


def run_one_correction(provider, job_id: int) -> dict | None:
    """Run at most the server-claimed correction; never retry an uncertain call."""
    claim = api_json(
        f"/api/v1/worker/generation-jobs/{job_id}/correction/claim",
        method="POST",
        payload={},
    )
    if claim.get("attempt") != 1 or not claim.get("prompt"):
        return None
    try:
        output = provider.generate(claim["prompt"])
        return api_json(
            f"/api/v1/worker/generation-jobs/{job_id}/correction/complete",
            method="POST",
            payload={"output": output},
        )
    except (HTTPError, URLError, OSError, ValueError, RuntimeError) as exc:
        try:
            api_json(
                f"/api/v1/worker/generation-jobs/{job_id}/correction/fail",
                method="POST",
                payload={},
            )
        except (HTTPError, URLError, OSError, ValueError):
            pass
        if isinstance(exc, RuntimeError):
            failure_kind = getattr(exc, "failure_kind", "unknown")
            authentication_error = getattr(exc, "authentication_error", False) or failure_kind == "authentication"
            report_worker_status(
                available=True,
                authenticated=not authentication_error,
                error_code="authentication" if authentication_error else "runtime",
                queue_state="AUTH_REQUIRED" if authentication_error else "LIMIT_REACHED" if failure_kind == "usage_limit" else "PAUSED",
            )
        raise


def queue_watch(provider, *, poll_seconds: int = 10, max_cycles: int | None = None, sleeper=time.sleep) -> int:
    """Poll only the admin-enabled, per-job approved queue; never retry a claimed job."""
    cycles = 0
    while max_cycles is None or cycles < max_cycles:
        cycles += 1
        try:
            control = api_json("/api/v1/worker/queue/status", method="GET")
            persisted_state = control.get("queue_state")
            if persisted_state in {"LIMIT_REACHED", "PAUSED", "AUTH_REQUIRED"}:
                return 1
            if not control.get("enabled"):
                report_worker_status(
                    available=True, authenticated=True, error_code="none", queue_state="PAUSED"
                )
                sleeper(poll_seconds)
                continue
            claim = api_json("/api/v1/worker/queue/claim-next", method="POST", payload={})
            if claim.get("status") == "paused":
                sleeper(poll_seconds)
                continue
            if claim.get("status") == "idle":
                report_worker_status(
                    available=True, authenticated=True, error_code="none", queue_state="IDLE"
                )
                sleeper(poll_seconds)
                continue
            if claim.get("status") != "HOST_CLI_RUNNING":
                return 1
            job_id = int(claim["job_id"])
            try:
                output = provider.generate(claim["prompt"])
            except RuntimeError as exc:
                failure_kind = getattr(exc, "failure_kind", "unknown")
                authentication_error = getattr(exc, "authentication_error", False) or failure_kind == "authentication"
                queue_state = (
                    "AUTH_REQUIRED" if authentication_error
                    else "LIMIT_REACHED" if failure_kind == "usage_limit"
                    else "PAUSED"
                )
                report_worker_status(
                    available=True,
                    authenticated=not authentication_error,
                    error_code="authentication" if authentication_error else "runtime",
                    queue_state=queue_state,
                )
                try:
                    api_json(f"/api/v1/generation-jobs/{job_id}/fail", method="POST", payload={})
                except (HTTPError, URLError, OSError, ValueError):
                    pass
                raise
            result = api_json(
                f"/api/v1/generation-jobs/{job_id}/complete",
                method="POST",
                payload={"output": output},
            )
            if result.get("article") is None:
                print("Queue output requires review; worker stopped without retry.")
                return 1
            if result["article"].get("status") != "APPROVED":
                correction = run_one_correction(provider, job_id)
                if correction is not None:
                    status = correction.get("job", {}).get("status", "REVIEW_PENDING")
                    print(f"One-shot correction completed and fully rechecked; status={status}.")
            report_worker_status(
                available=True, authenticated=True, error_code="none", queue_state="IDLE"
            )
        except HTTPError as exc:
            if exc.code == 429:
                report_worker_status(
                    available=True, authenticated=True, error_code="none", queue_state="LIMIT_REACHED"
                )
            elif exc.code == 423:
                report_worker_status(
                    available=True,
                    authenticated=False,
                    error_code="authentication",
                    queue_state="AUTH_REQUIRED",
                )
            print(f"Queue worker stopped after HTTP {exc.code}; no automatic retry was attempted.")
            return 1
        except (URLError, OSError, KeyError, ValueError, RuntimeError) as exc:
            print(f"Queue worker stopped ({type(exc).__name__}); no automatic retry was attempted.")
            return 1
    return 0


def main() -> int:
    if len(sys.argv) != 2 or (not sys.argv[1].isdigit() and sys.argv[1] not in {"--next", "--check", "--watch"}):
        print("Usage: python scripts/run_codex_job.py JOB_ID|--next|--check|--watch")
        return 2
    if not WORKER_TOKEN:
        print("Set BLOGPILOT_WORKER_TOKEN before running the host worker.")
        return 2
    if not local_base_url_is_valid():
        print("BLOGPILOT_BASE_URL must target a local HTTP loopback address.")
        return 2
    codex_executable = resolve_codex_executable()
    provider = CodexProvider(executable=codex_executable or "codex", timeout_seconds=180)
    available = codex_executable is not None
    authenticated = False
    error_code = "cli_unavailable" if not available else "none"
    if available:
        try:
            provider._require_chatgpt_login()
            authenticated = True
        except RuntimeError as exc:
            error_code = "authentication" if getattr(exc, "authentication_error", False) else "runtime"
    try:
        report_worker_status(
            available=available,
            authenticated=authenticated,
            error_code=error_code,
            # A fresh process heartbeat must not clear durable PAUSED/LIMIT_REACHED stops.
            queue_state=None if authenticated else "AUTH_REQUIRED",
        )
    except (HTTPError, URLError, OSError, ValueError) as exc:
        print(f"Host worker could not report status ({type(exc).__name__}).")
        return 1
    if not available or not authenticated:
        print("Codex CLI or ChatGPT authentication is unavailable; AI is paused and no generation was started.")
        return 1
    if sys.argv[1] == "--check":
        print("Codex CLI is available and ChatGPT authentication is active; no generation was started.")
        return 0
    if sys.argv[1] == "--watch":
        poll_seconds = int(os.environ.get("BLOGPILOT_WORKER_POLL_SECONDS", "10"))
        if not 2 <= poll_seconds <= 300:
            print("BLOGPILOT_WORKER_POLL_SECONDS must be between 2 and 300.")
            return 2
        return queue_watch(provider, poll_seconds=poll_seconds)
    job_id: int | None = None
    claimed_job = False
    try:
        if sys.argv[1] == "--next":
            claim = api_json("/api/v1/worker/claim-next", method="POST", payload={})
            if claim.get("status") == "idle":
                print("No generation jobs are waiting.")
                return 0
            job_id = int(claim["job_id"])
            claimed_job = claim.get("status") == "HOST_CLI_RUNNING"
        else:
            requested_job_id = int(sys.argv[1])
            claim = api_json(f"/api/v1/generation-jobs/{requested_job_id}/claim", method="POST", payload={})
            job_id = requested_job_id
            claimed_job = claim.get("status") == "HOST_CLI_RUNNING"
        if claim.get("status") != "HOST_CLI_RUNNING":
            print("Job was not claimed; no Codex request was sent.")
            return 1
        try:
            output = provider.generate(claim["prompt"])
        except RuntimeError as exc:
            failure_kind = getattr(exc, "failure_kind", "unknown")
            authentication_error = getattr(exc, "authentication_error", False) or failure_kind == "authentication"
            queue_state = (
                "AUTH_REQUIRED" if authentication_error
                else "LIMIT_REACHED" if failure_kind == "usage_limit"
                else "PAUSED"
            )
            report_worker_status(
                available=True,
                authenticated=not authentication_error,
                error_code="authentication" if authentication_error else "runtime",
                queue_state=queue_state,
            )
            raise
        result = api_json(
            f"/api/v1/generation-jobs/{job_id}/complete",
            method="POST",
            payload={"output": output},
        )
        article = result.get("article")
        if article:
            if article.get("status") == "APPROVED":
                print(
                    "Automated checks approved the article; human fact-check was not recorded: "
                    f"/articles/{article['id']}"
                )
            else:
                print(f"Draft saved for administrator review: /articles/{article['id']}")
            return 0
        print("Codex output was saved for review, but it failed the draft schema checks.")
        return 1
    except (HTTPError, URLError, OSError, KeyError, ValueError, RuntimeError) as exc:
        try:
            if job_id is not None and claimed_job:
                api_json(f"/api/v1/generation-jobs/{job_id}/fail", method="POST", payload={})
        except (HTTPError, URLError, OSError, ValueError):
            pass
        print(f"Manual generation stopped ({type(exc).__name__}); no automatic retry was attempted.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
