from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from app.api import admin_routes
from app.core.config import get_settings
from app.models.records import OperationalEvent
from app.services.deployment_approval import release_approval_ready
from app.services.release_updates import ReleaseCheckError, check_latest_release, version_tuple

SHA = "a" * 40


def test_version_tuple_rejects_non_stable_and_malformed_tags():
    assert version_tuple("v1.2.3") == (1, 2, 3)
    assert version_tuple("v1.2.3-rc1") is None
    assert version_tuple("latest") is None


def test_release_check_resolves_annotated_tag_and_requires_all_ci_checks():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/releases/latest"):
            return httpx.Response(200, json={
                "tag_name": "v0.5.0", "name": "BlogPilot v0.5.0", "draft": False,
                "prerelease": False, "body": "notes", "html_url": "https://github.com/bangcepslabs/BlogPilot/releases/tag/v0.5.0",
                "published_at": "2026-12-29T00:00:00Z",
            })
        if request.url.path.endswith("/git/ref/tags/v0.5.0"):
            return httpx.Response(200, json={"object": {"type": "tag", "sha": "b" * 40}})
        if request.url.path.endswith(f"/git/tags/{'b' * 40}"):
            return httpx.Response(200, json={"object": {"type": "commit", "sha": SHA}})
        if request.url.path.endswith(f"/commits/{SHA}/check-runs"):
            return httpx.Response(200, json={"check_runs": [
                {"status": "completed", "conclusion": "success"},
                {"status": "completed", "conclusion": "success"},
            ]})
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    try:
        result = check_latest_release(current_version="0.4.2", client=client)
    finally:
        client.close()
    assert result["sha"] == SHA
    assert result["checks"] == "SUCCESS"
    assert result["can_deploy"] is True


def test_release_check_does_not_approve_incomplete_checks():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/releases/latest"):
            return httpx.Response(200, json={
                "tag_name": "v0.5.0", "draft": False, "prerelease": False,
                "html_url": "https://github.com/bangcepslabs/BlogPilot/releases/tag/v0.5.0",
            })
        if request.url.path.endswith("/git/ref/tags/v0.5.0"):
            return httpx.Response(200, json={"object": {"type": "commit", "sha": SHA}})
        return httpx.Response(200, json={"check_runs": [{"status": "in_progress", "conclusion": None}]})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    try:
        result = check_latest_release(current_version="0.4.2", client=client)
    finally:
        client.close()
    assert result["checks"] == "INCOMPLETE"
    assert result["can_deploy"] is False


def test_release_check_rejects_truncated_successful_check_run_page():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/releases/latest"):
            return httpx.Response(200, json={
                "tag_name": "v0.5.0", "draft": False, "prerelease": False,
                "html_url": "https://github.com/bangcepslabs/BlogPilot/releases/tag/v0.5.0",
            })
        if request.url.path.endswith("/git/ref/tags/v0.5.0"):
            return httpx.Response(200, json={"object": {"type": "commit", "sha": SHA}})
        return httpx.Response(200, json={
            "total_count": 2,
            "check_runs": [{"status": "completed", "conclusion": "success"}],
        })

    client = httpx.Client(transport=httpx.MockTransport(handler))
    try:
        result = check_latest_release(current_version="0.4.2", client=client)
    finally:
        client.close()
    assert result["checks"] == "INCOMPLETE"
    assert result["can_deploy"] is False


def test_release_check_fails_closed_on_github_error():
    client = httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(503)))
    try:
        with pytest.raises(ReleaseCheckError):
            check_latest_release(current_version="0.4.2", client=client)
    finally:
        client.close()


def test_admin_release_approval_requires_latest_release_and_ci(client, db_session_factory, monkeypatch):
    release = {
        "tag": "v0.5.0", "sha": SHA, "can_deploy": True, "checks": "SUCCESS",
        "update_available": True,
    }
    monkeypatch.setattr(admin_routes, "check_latest_release", lambda **_: release)
    response = client.post("/api/v1/admin/releases/approve", json={"tag": "v0.5.0", "sha": SHA})
    assert response.status_code == 200
    assert response.json()["execution"] == "operator_cli_required"
    with db_session_factory() as db:
        event = db.query(OperationalEvent).filter_by(kind="DEPLOY_APPROVED").one()
        assert json.loads(event.details) == {"tag": "v0.5.0", "sha": SHA, "checks": "SUCCESS"}
        assert release_approval_ready(db, tag="v0.5.0", sha=SHA)

    release["can_deploy"] = False
    denied = client.post("/api/v1/admin/releases/approve", json={"tag": "v0.5.0", "sha": SHA})
    assert denied.status_code == 409


def test_homepilot_status_requires_separate_token_and_redacts_details(
    client, db_session_factory, monkeypatch
):
    token = "homepilot-test-token-" + ("x" * 40)
    monkeypatch.setenv("HOMEPILOT_STATUS_TOKEN", token)
    get_settings.cache_clear()
    try:
        with db_session_factory() as db:
            db.add(OperationalEvent(
                event_key="homepilot-redaction-probe",
                kind="TEST_PRIVATE_EVENT",
                severity="WARNING",
                details="private-prompt-marker",
            ))
            db.commit()
        assert client.get("/api/v1/monitoring/homepilot").status_code == 401
        response = client.get(
            "/api/v1/monitoring/homepilot", headers={"X-HomePilot-Token": token}
        )
        assert response.status_code == 200
        payload = response.json()
        serialized = json.dumps(payload)
        assert payload["service"] == "BlogPilot"
        assert "version" in payload
        assert "scheduler" in payload and "worker" in payload and "publisher" in payload
        assert "authorization" not in serialized.lower()
        assert token not in serialized
        assert "prompt" not in payload
        assert "article_body" not in payload
        assert all("details" not in event for event in payload["recent_events"])
        assert "private-prompt-marker" not in serialized
    finally:
        get_settings.cache_clear()


def test_failed_release_deployment_requires_a_new_approval(db_session_factory):
    now = datetime.now(UTC)
    approval = OperationalEvent(
        event_key="approval-before-failure",
        kind="DEPLOY_APPROVED",
        severity="INFO",
        status="OPEN",
        details=json.dumps({"tag": "v0.5.0", "sha": SHA, "checks": "SUCCESS"}, separators=(",", ":")),
        occurred_at=now,
    )
    with db_session_factory() as db:
        db.add(approval)
        db.commit()
        assert release_approval_ready(db, tag="v0.5.0", sha=SHA)

        db.add(OperationalEvent(
            event_key="failure-after-approval",
            kind="DEPLOY_FAILED",
            severity="ERROR",
            status="OPEN",
            details=json.dumps({"tag": "v0.5.0", "sha": SHA}),
            occurred_at=now + timedelta(seconds=1),
        ))
        db.commit()
        assert not release_approval_ready(db, tag="v0.5.0", sha=SHA)

        db.add(OperationalEvent(
            event_key="approval-after-failure",
            kind="DEPLOY_APPROVED",
            severity="INFO",
            status="OPEN",
            details=json.dumps({"tag": "v0.5.0", "sha": SHA, "checks": "SUCCESS"}, separators=(",", ":")),
            occurred_at=now + timedelta(seconds=2),
        ))
        db.commit()
        assert release_approval_ready(db, tag="v0.5.0", sha=SHA)

        db.add(OperationalEvent(
            event_key="success-after-reapproval",
            kind="DEPLOY_SUCCEEDED",
            severity="INFO",
            status="OPEN",
            details=json.dumps({"tag": "v0.5.0", "sha": SHA}),
            occurred_at=now + timedelta(seconds=3),
        ))
        db.commit()
        assert not release_approval_ready(db, tag="v0.5.0", sha=SHA)
