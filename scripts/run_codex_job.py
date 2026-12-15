"""Manually run one claimed BlogPilot draft job with the host Codex CLI."""

from __future__ import annotations

import json
import sys
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener

from app.services.ai.providers import CodexProvider

BASE_URL = "http://127.0.0.1:8091"
OPENER = build_opener(ProxyHandler({}))


def api_json(path: str, *, method: str, payload: dict | None = None) -> dict:
    body = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = Request(
        f"{BASE_URL}{path}",
        data=body,
        method=method,
        headers={"Content-Type": "application/json"},
    )
    with OPENER.open(request, timeout=15) as response:
        return json.loads(response.read().decode("utf-8"))


def main() -> int:
    if len(sys.argv) != 2 or not sys.argv[1].isdigit():
        print("Usage: python scripts/run_codex_job.py JOB_ID")
        return 2
    job_id = int(sys.argv[1])
    try:
        claim = api_json(f"/api/v1/generation-jobs/{job_id}/claim", method="POST", payload={})
        if claim.get("status") != "HOST_CLI_RUNNING":
            print("Job was not claimed; no Codex request was sent.")
            return 1
        output = CodexProvider(timeout_seconds=180).generate(claim["prompt"])
        result = api_json(
            f"/api/v1/generation-jobs/{job_id}/complete",
            method="POST",
            payload={"output": output},
        )
        article = result.get("article")
        if article:
            print(f"Draft saved for administrator review: /articles/{article['id']}")
            return 0
        print("Codex output was saved for review, but it failed the draft schema checks.")
        return 1
    except (HTTPError, URLError, OSError, KeyError, ValueError, RuntimeError) as exc:
        try:
            api_json(f"/api/v1/generation-jobs/{job_id}/fail", method="POST", payload={})
        except (HTTPError, URLError, OSError, ValueError):
            pass
        print(f"Manual generation stopped ({type(exc).__name__}); no automatic retry was attempted.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
