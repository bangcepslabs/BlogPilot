from datetime import datetime

from sqlalchemy import select

from app.models.records import OperationalEvent, SchedulerConfig
from app.services.operational_events import record_event


def test_event_deduplicates_and_resolves(client, db_session_factory):
    with db_session_factory() as db:
        first = record_event(db, event_key="codex-auth:job-12", kind="CODEX_AUTH_EXPIRED",
                             severity="ERROR", related_job_id=12, details="Authentication required")
        second = record_event(db, event_key="codex-auth:job-12", kind="CODEX_AUTH_EXPIRED",
                              severity="ERROR", related_job_id=12, details="repeat")
        assert first.id == second.id
        event_id = first.id
        db.commit()
    assert client.get("/api/v1/monitoring/status").status_code == 200
    resolved = client.post(f"/api/v1/admin/operational-events/{event_id}/resolve")
    assert resolved.json()["status"] == "RESOLVED"
    with db_session_factory() as db:
        assert db.scalar(select(OperationalEvent).where(OperationalEvent.id == event_id)).resolved_at


def test_monitoring_status_does_not_expose_credentials_or_article_body(client, db_session_factory):
    with db_session_factory() as db:
        record_event(db, event_key="publisher-offline:hour-1", kind="PUBLISHER_OFFLINE",
                     severity="WARNING", details="Publisher heartbeat is stale")
        db.commit()
    payload = client.get("/api/v1/monitoring/status").json()
    serialized = str(payload).lower()
    for forbidden in ("token", "password", "cookie", "browser_profile", "body_markdown", "codex_home"):
        assert forbidden not in serialized
    assert payload["events"][0]["type"] == "PUBLISHER_OFFLINE"


def test_invalid_severity_is_rejected(db_session_factory):
    with db_session_factory() as db:
        try:
            record_event(db, event_key="bad", kind="TEST", severity="FATAL")
        except ValueError:
            pass
        else:
            raise AssertionError("unsupported severity was accepted")


def test_repeated_errors_pause_automation(db_session_factory):
    with db_session_factory() as db:
        config = SchedulerConfig(id=1, publisher_auto_queue_enabled=True)
        db.add(config)
        for index in range(5):
            record_event(db, event_key=f"repeat-{index}", kind="CODEx_WORKER_FAILURE",
                         severity="ERROR", details="worker failed")
        db.commit()
        assert config.automation_paused is True


def test_monitoring_reports_configured_backup_timer_in_kst(client, monkeypatch):
    monkeypatch.setenv("BLOGPILOT_BACKUP_TIMER_ENABLED", "1")
    payload = client.get("/api/v1/monitoring/status").json()["backup"]
    assert payload["timer_enabled"] is True
    scheduled = datetime.fromisoformat(payload["next_scheduled_at"])
    assert scheduled.utcoffset().total_seconds() == 9 * 60 * 60
    assert (scheduled.hour, scheduled.minute) == (4, 30)
