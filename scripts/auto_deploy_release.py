"""Systemd release watcher with a closed-by-default, bounded version policy.

Install a root-owned copy for the dedicated deployment systemd unit. The web
application never receives Docker or host-service access. A prior RUNNING state
is treated as an uncertain deployment and blocks unattended replay.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

REPOSITORY = "bangcepslabs/BlogPilot"
API = f"https://api.github.com/repos/{REPOSITORY}"
_VERSION = re.compile(r"^v?(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$")
_SHA = re.compile(r"^[0-9a-f]{40}$")


class ReleasePolicyError(RuntimeError):
    pass


def version_tuple(value: str) -> tuple[int, int, int] | None:
    match = _VERSION.fullmatch(value)
    return tuple(int(part) for part in match.groups()) if match else None


def policy_enabled(environment: dict[str, str]) -> bool:
    return environment.get("BLOGPILOT_AUTO_DEPLOY_ENABLED", "false").strip().lower() == "true"


def release_allowed(
    *, tag: str, sha: str, current_version: str, environment: dict[str, str]
) -> bool:
    """Return true only for a newer stable release inside the explicit semver window."""
    if not policy_enabled(environment) or not _SHA.fullmatch(sha):
        return False
    candidate = version_tuple(tag)
    current = version_tuple(current_version)
    minimum = version_tuple(environment.get("BLOGPILOT_AUTO_DEPLOY_MIN_VERSION", ""))
    maximum = version_tuple(environment.get("BLOGPILOT_AUTO_DEPLOY_MAX_VERSION", ""))
    if None in (candidate, current, minimum, maximum) or minimum > maximum:
        return False
    return current < candidate and minimum <= candidate <= maximum


def _json_get(url: str) -> dict:
    request = Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "BlogPilot-release-policy-watcher",
        },
    )
    try:
        with urlopen(request, timeout=8) as response:
            if response.status != 200:
                raise ReleasePolicyError(f"GitHub returned HTTP {response.status}")
            payload = response.read(2_000_001)
            if len(payload) > 2_000_000:
                raise ReleasePolicyError("GitHub response exceeded the size limit")
            value = json.loads(payload)
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise ReleasePolicyError(f"GitHub release check failed ({type(exc).__name__})") from exc
    if not isinstance(value, dict):
        raise ReleasePolicyError("GitHub returned an invalid response")
    return value


def _tag_target(tag: str, get_json: Callable[[str], dict]) -> str:
    value = get_json(f"{API}/git/ref/tags/{tag}").get("object")
    for _ in range(8):
        if not isinstance(value, dict):
            break
        sha = value.get("sha")
        if value.get("type") == "commit" and isinstance(sha, str) and _SHA.fullmatch(sha):
            return sha
        if value.get("type") != "tag" or not isinstance(sha, str) or not _SHA.fullmatch(sha):
            break
        value = get_json(f"{API}/git/tags/{sha}").get("object")
    raise ReleasePolicyError("Release tag does not resolve to a full commit SHA")


def latest_verified_release(get_json: Callable[[str], dict] = _json_get) -> dict:
    release = get_json(f"{API}/releases/latest")
    tag = release.get("tag_name")
    if not isinstance(tag, str) or version_tuple(tag) is None:
        raise ReleasePolicyError("Latest release is not a stable semantic version")
    if release.get("draft") or release.get("prerelease"):
        raise ReleasePolicyError("Draft and prerelease updates are not accepted")
    sha = _tag_target(tag, get_json)
    checks_data = get_json(f"{API}/commits/{sha}/check-runs?per_page=100")
    checks = checks_data.get("check_runs")
    count = checks_data.get("total_count")
    if (
        not isinstance(checks, list)
        or not checks
        or not isinstance(count, int)
        or count != len(checks)
        or not all(
            isinstance(item, dict)
            and item.get("status") == "completed"
            and item.get("conclusion") == "success"
            for item in checks
        )
    ):
        raise ReleasePolicyError("Release CI is failed, incomplete, or missing")
    return {"tag": tag, "sha": sha, "checks": len(checks)}


def read_current_version(repository: Path) -> str:
    text = (repository / "app" / "version.py").read_text(encoding="utf-8")
    match = re.search(r'^APP_VERSION\s*=\s*[\"\']([^\"\']+)[\"\']', text, re.MULTILINE)
    if not match or version_tuple(match.group(1)) is None:
        raise ReleasePolicyError("Current application version is invalid")
    return match.group(1)


def _read_state(path: Path) -> dict | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, json.JSONDecodeError) as exc:
        raise ReleasePolicyError("Deployment state is unreadable; refusing automatic execution") from exc
    if not isinstance(value, dict) or not value:
        raise ReleasePolicyError("Deployment state has an invalid shape; refusing automatic execution")
    return value


def _write_state(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, temporary = tempfile.mkstemp(prefix=".auto-deploy-", dir=path.parent)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(value, stream, ensure_ascii=False, separators=(",", ":"))
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass


def process_once(
    *,
    repository: Path,
    state_file: Path,
    environment: dict[str, str],
    get_json: Callable[[str], dict] = _json_get,
    deploy: Callable[[dict[str, str]], int] | None = None,
) -> str:
    if not policy_enabled(environment):
        print("Automatic release deployment is disabled by policy.")
        return "DISABLED"
    previous = _read_state(state_file)
    if previous:
        status = previous.get("status")
        previous_tag = previous.get("tag")
        previous_sha = previous.get("sha")
        if (
            not isinstance(previous_tag, str)
            or version_tuple(previous_tag) is None
            or not isinstance(previous_sha, str)
            or not _SHA.fullmatch(previous_sha)
        ):
            previous["status"] = "BLOCKED_UNCERTAIN"
            previous["updated_at"] = datetime.now(UTC).isoformat()
            _write_state(state_file, previous)
            print("Deployment state identity is invalid; automatic execution is blocked for review.")
            return "BLOCKED_UNCERTAIN"
        if status == "RUNNING":
            previous["status"] = "BLOCKED_UNCERTAIN"
            previous["updated_at"] = datetime.now(UTC).isoformat()
            _write_state(state_file, previous)
            print("A prior deployment result is uncertain; automatic retry is blocked.")
            return "BLOCKED_UNCERTAIN"
        if status == "FAILED" or status == "BLOCKED_UNCERTAIN":
            print("A prior deployment failed or is uncertain; an administrator must clear the stop after review.")
            return "DEPLOYMENT_PAUSED"
        if status != "SUCCEEDED":
            previous["status"] = "BLOCKED_UNCERTAIN"
            previous["updated_at"] = datetime.now(UTC).isoformat()
            _write_state(state_file, previous)
            print("Deployment state is unknown; automatic execution is blocked for review.")
            return "BLOCKED_UNCERTAIN"

    release = latest_verified_release(get_json)
    current = read_current_version(repository)
    if not release_allowed(
        tag=release["tag"], sha=release["sha"], current_version=current, environment=environment
    ):
        print("No release inside the configured version policy is eligible.")
        return "NO_UPDATE"

    if (
        previous
        and previous.get("tag") == release["tag"]
        and previous.get("sha") == release["sha"]
        and previous.get("status") in {"FAILED", "BLOCKED_UNCERTAIN", "SUCCEEDED"}
    ):
        print("This release already has a terminal deployment result; automatic retry is blocked.")
        return "DUPLICATE_ATTEMPT_BLOCKED"

    state = {
        "tag": release["tag"],
        "sha": release["sha"],
        "status": "RUNNING",
        "started_at": datetime.now(UTC).isoformat(),
    }
    _write_state(state_file, state)
    if deploy is None:
        child_env = dict(environment)
        child_env.update(
            {
                "BLOGPILOT_RELEASE_TAG": release["tag"],
                "BLOGPILOT_RELEASE_SHA": release["sha"],
                "BLOGPILOT_DEPLOY_MODE": "scheduled-policy",
                "BLOGPILOT_AUTO_DEPLOY_VERIFIED_TAG": release["tag"],
                "BLOGPILOT_AUTO_DEPLOY_VERIFIED_SHA": release["sha"],
            }
        )
        deploy_script = Path(
            environment.get(
                "BLOGPILOT_DEPLOY_SCRIPT",
                str(repository / "scripts" / "deploy_release.sh"),
            )
        )
        result_code = subprocess.run(
            ["/bin/bash", str(deploy_script)],
            cwd=repository,
            env={**child_env, "BLOGPILOT_DEPLOY_REPOSITORY": str(repository)},
            shell=False,
            check=False,
        ).returncode
    else:
        deploy_environment = dict(environment)
        deploy_environment.update({
            "BLOGPILOT_RELEASE_TAG": release["tag"],
            "BLOGPILOT_RELEASE_SHA": release["sha"],
            "BLOGPILOT_DEPLOY_MODE": "scheduled-policy",
            "BLOGPILOT_AUTO_DEPLOY_VERIFIED_TAG": release["tag"],
            "BLOGPILOT_AUTO_DEPLOY_VERIFIED_SHA": release["sha"],
        })
        result_code = deploy(deploy_environment)
    state["status"] = "SUCCEEDED" if result_code == 0 else "FAILED"
    state["exit_code"] = result_code
    state["updated_at"] = datetime.now(UTC).isoformat()
    _write_state(state_file, state)
    return state["status"]


def main() -> int:
    if len(sys.argv) == 4 and sys.argv[1] == "--verify-policy":
        repository = Path(os.environ.get("BLOGPILOT_REPOSITORY", "/opt/blogpilot")).resolve()
        if release_allowed(
            tag=sys.argv[2],
            sha=sys.argv[3],
            current_version=read_current_version(repository),
            environment=dict(os.environ),
        ):
            return 0
        print("Release is outside the enabled automatic deployment policy.", file=sys.stderr)
        return 1
    repository = Path(os.environ.get("BLOGPILOT_REPOSITORY", "/opt/blogpilot")).resolve()
    state_file = Path(
        os.environ.get(
            "BLOGPILOT_AUTO_DEPLOY_STATE_FILE", "/var/lib/blogpilot-auto-deploy/state.json"
        )
    )
    try:
        result = process_once(repository=repository, state_file=state_file, environment=dict(os.environ))
    except (OSError, ReleasePolicyError, subprocess.SubprocessError) as exc:
        print(f"Automatic deployment stopped ({type(exc).__name__}); no retry was scheduled.", file=sys.stderr)
        return 1
    return 1 if result in {
        "FAILED",
        "BLOCKED_UNCERTAIN",
        "DEPLOYMENT_PAUSED",
        "DUPLICATE_ATTEMPT_BLOCKED",
    } else 0


if __name__ == "__main__":
    raise SystemExit(main())
