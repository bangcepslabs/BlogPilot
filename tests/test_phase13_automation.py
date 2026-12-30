import json
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.models.article import Article, ArticleStatus
from app.models.records import AIRequestReservation, GenerationJob, SourceItem, ValidationResult
from app.services.auto_queue import process_approved_job_once
from app.services.publishing import PublicationStatus
from app.services.research.automation import run_generation_once
from app.services.scheduler import ensure_scheduler_config
from app.services.worker_safety import set_worker_status


class ScheduledDraftFixture:
    def __init__(self, source_url):
        self.source_url = source_url
        self.calls = 0

    def generate(self, _prompt):
        self.calls += 1
        claim = "Operators should verify official release details before changing server configuration."
        return json.dumps({
            "title": "Official Linux server update validation",
            "seo_description": "Check official Linux server update details before changing a managed system.",
            "category": "Server operations",
            "tags": ["Linux", "Server", "Operations", "Security", "Updates"],
            "body_markdown": (
                "Official Linux server update validation helps operators check release details.\n\n"
                "## Confirm the notice\n\n" + claim + "\n\n"
                "## Apply with a rollback plan\n\nRecord the current package state, verify the official source, "
                "and test changes before applying them to a production host.\n\n"
                f"Official source: [{self.source_url}]({self.source_url})"
            ),
            "official_sources": [self.source_url],
            "fact_claims": [{"claim": claim, "source_quote": claim}],
        })


def test_scheduled_mock_pipeline_auto_approves_and_queues_attended_publisher(
    db_session_factory, monkeypatch
):
    from app.services.research import auto_approval

    monkeypatch.setattr(auto_approval, "get_settings", lambda: type("Settings", (), {"auto_approval_enabled": True})())
    now = datetime.now(UTC)
    excerpt = (
        "Official Linux server update notes describe the supported release and configuration changes. "
        "Operators should verify official release details before changing server configuration. "
        "Check package state and rollback guidance before applying a change."
    )
    with db_session_factory() as db:
        config = ensure_scheduler_config(db)
        config.ai_generation_enabled = True
        config.ai_generation_support_confirmed = True
        config.queue_worker_enabled = True
        config.publisher_auto_queue_enabled = True
        config.automatic_approval_enabled = True
        config.automatic_approval_initialized = True
        config.automation_paused = False
        source = SourceItem(
            source_name="GitHub Blog",
            title="Official Linux server update guidance",
            url="https://github.blog/security/linux-server-update/",
            summary="Official Linux server package and configuration guidance.",
            category="Server operations",
            published_at=now - timedelta(hours=1),
        )
        db.add(source)
        db.flush()
        set_worker_status(db, available=True, chatgpt_authenticated=True, now=now)
        db.commit()

        def register_request(session, source_id, *, now):
            item = session.get(SourceItem, source_id)
            job = GenerationJob(
                status="AWAITING_HOST_CLI",
                source_item_id=item.id,
                prompt=f"fixture prompt for {item.url}",
                evidence_snapshot=json.dumps({"official_url": item.url, "page_excerpt": excerpt}),
                created_at=now,
            )
            session.add(job)
            session.flush()
            return job

        scheduled = run_generation_once(
            db,
            slot_key="generation:phase13:2026-12-28:09:00",
            scheduled_for=now,
            now=now,
            request_fn=register_request,
        )
        assert scheduled["status"] == "SUCCEEDED"
        job = db.get(GenerationJob, scheduled["job_id"])
        assert job.approved_for_queue is True

        provider = ScheduledDraftFixture(source.url)
        generated = process_approved_job_once(db, provider)

        assert provider.calls == 1
        assert generated["status"] == "SUCCEEDED"
        reservation = db.scalar(
            select(AIRequestReservation).where(
                AIRequestReservation.generation_job_id == generated["job_id"]
            )
        )
        assert reservation.status == "COMPLETED"
        article = db.get(Article, generated["article_id"])
        validation = db.scalar(select(ValidationResult).where(ValidationResult.article_id == article.id))
        assert article.status == ArticleStatus.APPROVED
        assert article.fact_checked_at is None
        assert article.publication_status == PublicationStatus.PUBLISHING.value
        details = json.loads(validation.details)
        assert details["automatic_approval"]["human_fact_check_recorded"] is False
        assert details["publisher_queue"]["status"] == "QUEUED_FOR_ATTENDED_EDITOR_INPUT"
        assert scheduled["job_id"] == job.id


def test_admin_page_reports_actual_automation_settings_and_controls_publisher_queue(
    client, db_session_factory, monkeypatch
):
    from app.core.config import get_settings

    monkeypatch.setenv("AUTO_APPROVAL_ENABLED", "true")
    get_settings.cache_clear()
    try:
        with db_session_factory() as db:
            config = ensure_scheduler_config(db)
            config.collection_enabled = True
            config.ai_generation_enabled = True
            config.ai_generation_support_confirmed = True
            db.commit()

        status = client.get("/api/v1/admin/pipeline").json()
        assert status["automatic_approval_enabled"] is True
        assert status["automatic_publisher_queue"] is False
        assert status["automatic_publication_enabled"] is False

        updated = client.put(
            "/api/v1/admin/pipeline/control",
            json={"publisher_auto_queue_enabled": True, "automation_paused": True},
        )
        assert updated.status_code == 200
        assert updated.json() == {"publisher_auto_queue_enabled": True, "automation_paused": True}

        page = client.get("/operations")
        assert page.status_code == 200
        assert 'id="pipeline-control-form"' in page.text
        assert 'id="automatic-approval-enabled"' in page.text
        assert 'id="publisher-auto-queue-enabled"' in page.text
        assert "실제 공개 발행은 비활성화 상태다" in page.text

        dashboard = client.get("/")
        assert dashboard.status_code == 200
        assert 'id="automation-status"' in dashboard.text
        assert "자동 승인" in dashboard.text
    finally:
        get_settings.cache_clear()


def test_system_status_includes_real_automation_switches(client, db_session_factory):
    with db_session_factory() as db:
        config = ensure_scheduler_config(db)
        config.publisher_auto_queue_enabled = True
        config.automation_paused = True
        db.commit()

    status = client.get("/api/v1/system/status").json()

    assert status["automatic_approval_enabled"] is False
    assert status["automatic_publisher_queue_enabled"] is True
    assert status["automatic_publication_enabled"] is False
    assert status["automation_paused"] is True


def test_generation_job_page_separates_scheduled_queue_from_manual_command(
    client, db_session_factory
):
    with db_session_factory() as db:
        scheduled_job = GenerationJob(
            status="AWAITING_HOST_CLI", prompt="scheduled", approved_for_queue=True
        )
        manual_job = GenerationJob(
            status="AWAITING_HOST_CLI", prompt="manual", approved_for_queue=False
        )
        db.add_all([scheduled_job, manual_job])
        db.commit()
        scheduled_id, manual_id = scheduled_job.id, manual_job.id

    scheduled_page = client.get(f"/generation-jobs/{scheduled_id}")
    manual_page = client.get(f"/generation-jobs/{manual_id}")

    assert scheduled_page.status_code == 200
    assert "예약 작업이 호스트 Codex Worker 대기열에 등록했다" in scheduled_page.text
    assert f"python scripts/run_codex_job.py {scheduled_id}" not in scheduled_page.text
    assert manual_page.status_code == 200
    assert f"python scripts/run_codex_job.py {manual_id}" in manual_page.text
