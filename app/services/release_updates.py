"""Read-only GitHub release checks and guarded manual deployment approval."""

from __future__ import annotations

import re

import httpx

REPOSITORY = "bangcepslabs/BlogPilot"
API = "https://api.github.com"
_TAG = re.compile(r"^v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$")


class ReleaseCheckError(RuntimeError):
    pass


def version_tuple(value: str) -> tuple[int, int, int] | None:
    match = _TAG.fullmatch(value)
    if not match:
        return None
    return tuple(int(part) for part in match.groups())


def _json(client: httpx.Client, url: str) -> dict:
    response = client.get(url)
    if response.status_code != 200:
        raise ReleaseCheckError(f"GitHub 응답을 확인하지 못했다 ({response.status_code}).")
    value = response.json()
    if not isinstance(value, dict):
        raise ReleaseCheckError("GitHub 응답 형식이 올바르지 않다.")
    return value


def _tag_commit(client: httpx.Client, tag: str) -> str:
    url = f"{API}/repos/{REPOSITORY}/git/ref/tags/{tag}"
    obj = _json(client, url).get("object")
    for _ in range(6):
        if not isinstance(obj, dict):
            break
        sha = obj.get("sha")
        if obj.get("type") == "commit" and isinstance(sha, str) and re.fullmatch(r"[0-9a-f]{40}", sha):
            return sha
        if obj.get("type") != "tag" or not isinstance(sha, str):
            break
        obj = _json(client, f"{API}/repos/{REPOSITORY}/git/tags/{sha}").get("object")
    raise ReleaseCheckError("릴리스 태그가 가리키는 커밋 SHA를 확인할 수 없다.")


def check_latest_release(*, current_version: str, client: httpx.Client | None = None) -> dict:
    owns_client = client is None
    github = client or httpx.Client(
        timeout=httpx.Timeout(8.0, connect=3.0),
        follow_redirects=False,
        headers={
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "BlogPilot-release-check",
        },
    )
    try:
        release = _json(github, f"{API}/repos/{REPOSITORY}/releases/latest")
        tag = release.get("tag_name")
        parsed = version_tuple(tag) if isinstance(tag, str) else None
        current = version_tuple(f"v{current_version.removeprefix('v')}")
        if parsed is None or current is None or release.get("draft") or release.get("prerelease"):
            raise ReleaseCheckError("정식 버전 형식의 최신 릴리스가 아니다.")
        release_url = release.get("html_url")
        if not isinstance(release_url, str) or not release_url.startswith(
            f"https://github.com/{REPOSITORY}/releases/tag/"
        ):
            raise ReleaseCheckError("공식 BlogPilot 릴리스 URL이 아니다.")
        sha = _tag_commit(github, tag)
        checks_data = _json(
            github,
            f"{API}/repos/{REPOSITORY}/commits/{sha}/check-runs?per_page=100",
        )
        checks = checks_data.get("check_runs")
        total_checks = checks_data.get("total_count", len(checks) if isinstance(checks, list) else 0)
        if not isinstance(checks, list) or not checks:
            checks_state = "MISSING"
        elif not isinstance(total_checks, int) or total_checks != len(checks):
            checks_state = "INCOMPLETE"
        elif all(
            isinstance(item, dict)
            and item.get("status") == "completed"
            and item.get("conclusion") == "success"
            for item in checks
        ):
            checks_state = "SUCCESS"
        elif any(isinstance(item, dict) and item.get("conclusion") == "failure" for item in checks):
            checks_state = "FAILED"
        else:
            checks_state = "INCOMPLETE"
        newer = parsed > current
        return {
            "current_version": current_version,
            "tag": tag,
            "sha": sha,
            "url": release_url,
            "name": str(release.get("name") or tag)[:200],
            "notes": str(release.get("body") or "")[:20000],
            "published_at": release.get("published_at"),
            "update_available": newer,
            "checks": checks_state,
            "check_count": len(checks) if isinstance(checks, list) else 0,
            "can_deploy": newer and checks_state == "SUCCESS",
        }
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        if isinstance(exc, ReleaseCheckError):
            raise
        raise ReleaseCheckError("GitHub 릴리스 정보를 가져오지 못했다.") from exc
    finally:
        if owns_client:
            github.close()
