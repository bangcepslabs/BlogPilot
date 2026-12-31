from threading import Event

from app.core.config import get_settings
from app.models.records import OperationalEvent, SchedulerConfig
from app.services import discord_notifications
from app.services.operational_events import record_event
from app.services.scheduler import ensure_scheduler_config


def test_admin_automation_controls_are_persistent_and_clamped(client, db_session_factory):
    response = client.put(
        "/api/v1/admin/scheduler",
        json={
            "collection_enabled": True,
            "collection_times": ["06:00", "18:00"],
            "ai_generation_enabled": False,
            "ai_generation_times": ["09:00"],
            "ai_generation_support_confirmed": False,
            "minimum_recommendation_score": 71,
            "source_max_age_hours": 240,
            "daily_generation_limit": 1,
            "daily_scheduled_generation_limit": 0,
            "daily_publication_limit": 0,
        },
    )
    assert response.status_code == 200
    with db_session_factory() as db:
        config = db.get(SchedulerConfig, 1)
        assert config.minimum_recommendation_score == 71
        assert config.source_max_age_hours == 240
        assert config.daily_generation_limit == 1
        assert config.daily_scheduled_generation_limit == 0
        assert config.daily_publication_limit == 0

    state = client.get("/api/v1/admin/scheduler").json()
    assert state["minimum_recommendation_score"] == 71
    assert state["source_max_age_hours"] == 240
    assert state["daily_generation_limit"] == 1

    response = client.put(
        "/api/v1/admin/pipeline/control",
        json={
            "automatic_approval_enabled": True,
            "publisher_auto_queue_enabled": True,
            "discord_notifications_enabled": True,
        },
    )
    assert response.status_code == 200
    assert response.json()["publisher_auto_queue_enabled"] is True
    with db_session_factory() as db:
        config = db.get(SchedulerConfig, 1)
        assert config.automatic_approval_enabled is True
        assert config.discord_notifications_enabled is True


def test_admin_cannot_raise_generation_limits(client):
    response = client.put(
        "/api/v1/admin/scheduler",
        json={
            "collection_enabled": False,
            "collection_times": ["06:00"],
            "daily_generation_limit": 3,
            "daily_scheduled_generation_limit": 2,
            "daily_publication_limit": 2,
        },
    )
    assert response.status_code == 422


def test_admin_can_set_publication_limit_to_three_for_isolated_verification(
    client, db_session_factory
):
    response = client.put(
        "/api/v1/admin/scheduler",
        json={
            "collection_enabled": False,
            "collection_times": ["06:00"],
            "daily_publication_limit": 3,
        },
    )
    assert response.status_code == 200
    assert response.json()["daily_publication_limit"] == 3
    with db_session_factory() as db:
        assert db.get(SchedulerConfig, 1).daily_publication_limit == 3


def test_legacy_auto_approval_environment_is_imported_once(db_session_factory, monkeypatch):
    monkeypatch.setenv("AUTO_APPROVAL_ENABLED", "true")
    get_settings.cache_clear()
    try:
        with db_session_factory() as db:
            db.add(SchedulerConfig(id=1, automatic_approval_initialized=False))
            db.commit()
            config = ensure_scheduler_config(db)
            assert config.automatic_approval_enabled is True
            assert config.automatic_approval_initialized is True
            config.automatic_approval_enabled = False
            db.commit()
            assert ensure_scheduler_config(db).automatic_approval_enabled is False
    finally:
        get_settings.cache_clear()


def test_discord_alert_dispatches_after_commit_and_uses_no_event_details(
    db_session_factory, monkeypatch
):
    get_settings.cache_clear()
    monkeypatch.setenv(
        "DISCORD_WEBHOOK_URL",
        "https://discord.com/api/webhooks/123456789012345678/abcdefghijklmnopqrstuvwxyz0123456789",
    )
    called = Event()
    received = {}

    def fake_post(url, payload):
        received["url"] = url
        received["payload"] = payload
        called.set()

    monkeypatch.setattr(discord_notifications, "_post", fake_post)
    try:
        with db_session_factory() as db:
            ensure_scheduler_config(db).discord_notifications_enabled = True
            db.commit()
            event = record_event(
                db,
                event_key="test-discord-alert",
                kind="ARTICLE_REVIEW_REQUIRED",
                severity="WARNING",
                details="private article body must not be sent",
                related_job_id=7,
            )
            db.commit()
            assert db.get(OperationalEvent, event.id) is not None
        assert called.wait(2)
        assert "private article body" not in received["payload"]["content"]
        assert received["payload"]["allowed_mentions"] == {"parse": []}
    finally:
        get_settings.cache_clear()


def test_discord_webhook_rejects_non_discord_and_redirect_targets():
    assert not discord_notifications._allowed_webhook(
        "https://example.com/api/webhooks/123456789012345678/abcdefghijklmnopqrstuvwxyz0123456789"
    )
    assert not discord_notifications._allowed_webhook(
        "https://discord.com.evil.test/api/webhooks/123456789012345678/abcdefghijklmnopqrstuvwxyz0123456789"
    )
