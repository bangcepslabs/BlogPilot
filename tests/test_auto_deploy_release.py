from __future__ import annotations

import json
from pathlib import Path

from scripts import auto_deploy_release as updater

SHA = "a" * 40
TAG_OBJECT = "b" * 40


def _environment(**overrides: str) -> dict[str, str]:
    return {
        "BLOGPILOT_AUTO_DEPLOY_ENABLED": "true",
        "BLOGPILOT_AUTO_DEPLOY_MIN_VERSION": "0.4.4",
        "BLOGPILOT_AUTO_DEPLOY_MAX_VERSION": "0.4.99",
        **overrides,
    }


def _release_json(
    *, tag: str = "v0.4.4", sha: str = SHA, check_conclusion: str = "success", check_count: int = 1
):
    tag_object = TAG_OBJECT if sha == SHA else "c" * 40

    def get_json(url: str) -> dict:
        if url.endswith("/releases/latest"):
            return {"tag_name": tag, "draft": False, "prerelease": False}
        if url.endswith(f"/git/ref/tags/{tag}"):
            return {"object": {"type": "tag", "sha": tag_object}}
        if url.endswith(f"/git/tags/{tag_object}"):
            return {"object": {"type": "commit", "sha": sha}}
        if url.endswith(f"/commits/{sha}/check-runs?per_page=100"):
            return {
                "total_count": check_count,
                "check_runs": [{"status": "completed", "conclusion": check_conclusion}],
            }
        raise AssertionError(f"unexpected URL: {url}")

    return get_json


def _repository(tmp_path: Path) -> Path:
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "version.py").write_text('APP_VERSION = "0.4.3"\n', encoding="utf-8")
    (tmp_path / "scripts").mkdir()
    return tmp_path


def test_policy_is_closed_by_default_and_bounds_newer_stable_release():
    assert not updater.release_allowed(
        tag="v0.4.4", sha=SHA, current_version="0.4.3", environment={}
    )
    assert updater.release_allowed(
        tag="v0.4.4", sha=SHA, current_version="0.4.3", environment=_environment()
    )
    assert not updater.release_allowed(
        tag="v0.5.0", sha=SHA, current_version="0.4.3", environment=_environment()
    )
    assert not updater.release_allowed(
        tag="v0.4.3", sha=SHA, current_version="0.4.3", environment=_environment()
    )
    assert not updater.release_allowed(
        tag="v0.4.4", sha="short", current_version="0.4.3", environment=_environment()
    )


def test_latest_release_resolves_annotated_tag_and_requires_complete_successful_ci():
    assert updater.latest_verified_release(_release_json()) == {
        "tag": "v0.4.4",
        "sha": SHA,
        "checks": 1,
    }
    for get_json in (_release_json(check_conclusion="failure"), _release_json(check_count=2)):
        try:
            updater.latest_verified_release(get_json)
        except updater.ReleasePolicyError:
            pass
        else:
            raise AssertionError("incomplete or failed CI was accepted")


def test_successful_attempt_is_persisted_and_never_replayed(tmp_path: Path):
    repository = _repository(tmp_path)
    state_file = tmp_path / "state" / "state.json"
    calls: list[dict[str, str]] = []
    first = updater.process_once(
        repository=repository,
        state_file=state_file,
        environment=_environment(),
        get_json=_release_json(),
        deploy=lambda env: calls.append(env) or 0,
    )
    second = updater.process_once(
        repository=repository,
        state_file=state_file,
        environment=_environment(),
        get_json=_release_json(),
        deploy=lambda env: calls.append(env) or 0,
    )
    assert first == "SUCCEEDED"
    assert second == "DUPLICATE_ATTEMPT_BLOCKED"
    assert len(calls) == 1
    state = json.loads(state_file.read_text(encoding="utf-8"))
    assert state["status"] == "SUCCEEDED"
    assert state_file.stat().st_mode & 0o777 == 0o600


def test_failed_or_uncertain_attempt_is_not_automatically_retried(tmp_path: Path):
    repository = _repository(tmp_path)
    state_file = tmp_path / "state" / "state.json"
    assert updater.process_once(
        repository=repository,
        state_file=state_file,
        environment=_environment(),
        get_json=_release_json(),
        deploy=lambda _env: 1,
    ) == "FAILED"
    assert updater.process_once(
        repository=repository,
        state_file=state_file,
        environment=_environment(),
        get_json=_release_json(tag="v0.4.5", sha="c" * 40),
        deploy=lambda _env: (_ for _ in ()).throw(AssertionError("automatic deployment resumed")),
    ) == "DEPLOYMENT_PAUSED"

    state_file.write_text(
        json.dumps({"tag": "v0.4.4", "sha": SHA, "status": "RUNNING"}), encoding="utf-8"
    )
    assert updater.process_once(
        repository=repository,
        state_file=state_file,
        environment=_environment(),
        get_json=lambda _url: (_ for _ in ()).throw(AssertionError("uncertain state queried GitHub")),
        deploy=lambda _env: (_ for _ in ()).throw(AssertionError("uncertain state deployed")),
    ) == "BLOCKED_UNCERTAIN"


def test_unknown_state_fails_closed_before_release_check(tmp_path: Path):
    repository = _repository(tmp_path)
    state_file = tmp_path / "state.json"
    state_file.write_text(
        json.dumps({"tag": "v0.4.4", "sha": SHA, "status": ["PARTIAL_WRITE"]}),
        encoding="utf-8",
    )
    assert updater.process_once(
        repository=repository,
        state_file=state_file,
        environment=_environment(),
        get_json=lambda _url: (_ for _ in ()).throw(AssertionError("unknown state queried GitHub")),
        deploy=lambda _env: (_ for _ in ()).throw(AssertionError("unknown state deployed")),
    ) == "BLOCKED_UNCERTAIN"
    assert json.loads(state_file.read_text(encoding="utf-8"))["status"] == "BLOCKED_UNCERTAIN"


def test_non_object_state_file_stops_before_release_check(tmp_path: Path):
    repository = _repository(tmp_path)
    state_file = tmp_path / "state.json"
    state_file.write_text(json.dumps(["incomplete"]), encoding="utf-8")
    try:
        updater.process_once(
            repository=repository,
            state_file=state_file,
            environment=_environment(),
            get_json=lambda _url: (_ for _ in ()).throw(AssertionError("invalid state queried GitHub")),
            deploy=lambda _env: (_ for _ in ()).throw(AssertionError("invalid state deployed")),
        )
    except updater.ReleasePolicyError:
        pass
    else:
        raise AssertionError("non-object state was accepted")


def test_disabled_policy_does_not_query_github_or_deploy(tmp_path: Path):
    result = updater.process_once(
        repository=_repository(tmp_path),
        state_file=tmp_path / "state.json",
        environment={},
        get_json=lambda _url: (_ for _ in ()).throw(AssertionError("network call")),
        deploy=lambda _env: (_ for _ in ()).throw(AssertionError("deploy call")),
    )
    assert result == "DISABLED"
