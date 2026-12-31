import json
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.models.records import (
    AIRequestReservation,
    DailyAIUsage,
    GenerationJob,
    ScheduledRun,
    SourceItem,
)
from app.services.ai.providers import MockAIProvider
from app.services.auto_queue import process_approved_job_once
from app.services.research.automation import (
    recover_interrupted_generation_runs,
    run_generation_once,
    select_recommended_source,
)
from app.services.scheduler import ensure_scheduler_config
from app.services.worker_safety import local_usage_date, set_worker_status


class IntegrationMockProvider(MockAIProvider):
    def __init__(self, source_url: str):
        self.source_url = source_url
        self.calls = 0

    def generate(self, prompt: str) -> str:
        self.calls += 1
        return json.dumps({
            "title": "Linux Server Security Updates: Safe Validation Steps",
            "seo_description": "A practical guide to checking official Linux server security updates and applying them safely.",
            "category": "Server operations",
            "tags": ["Linux", "Security", "Server", "Updates", "Validation"],
            "body_markdown": (
                "## Key points\n\nCheck the official release notes before changing a production server. "
                "Record the current package versions and define a rollback path.\n\n"
                "| Check | Purpose |\n|---|---|\n| Source | Confirm the official notice |\n\n"
                "```sh\napt list --upgradable\n```\n\n"
                "Apply changes in a test environment first and compare the result with the official guidance."
            ),
            "official_sources": [self.source_url],
        })


def _source(db, *, title: str, url: str, published_at: datetime):
    item = SourceItem(
        source_name="GitHub Blog", title=title, url=url, summary="security release for software developers",
        category="security", published_at=published_at,
    )
    db.add(item)
    db.flush()
    return item


def _enabled_config(db):
    config = ensure_scheduler_config(db)
    config.ai_generation_enabled = True
    config.ai_generation_support_confirmed = True
    config.queue_worker_enabled = True
    return config


def test_recommendation_selection_skips_duplicates_and_sources_older_than_72_hours(db_session_factory):
    now = datetime(2026, 12, 21, 1, 0, tzinfo=UTC)
    with db_session_factory() as db:
        unique = _source(db, title="Kubernetes releases new node security guidance", url="https://github.blog/security/kubernetes/", published_at=now - timedelta(hours=2))
        duplicate = _source(db, title="Python runtime security release", url="https://github.blog/security/python/", published_at=now - timedelta(hours=1))
        _source(db, title="Python runtime security release", url="https://github.blog/security/python-copy/", published_at=now - timedelta(minutes=20))
        _source(db, title="Old database maintenance notice", url="https://github.blog/security/old/", published_at=now - timedelta(days=4))
        db.commit()

        selected, details = select_recommended_source(db, now=now)

        assert selected.id == unique.id
        assert details["recommendation_score"] > 0
        assert details["duplicate_blocked"] is False
        assert db.get(SourceItem, duplicate.id) is not None


def test_lower_score_floor_does_not_admit_low_relevance_source(db_session_factory):
    now = datetime(2026, 12, 21, 1, 0, tzinfo=UTC)
    with db_session_factory() as db:
        item = SourceItem(
            source_name="Unlisted Source",
            title="General service notice",
            url="https://example.org/service/notice",
            summary="A general notice with no software or operations details.",
            category="general",
            published_at=now,
        )
        db.add(item)
        db.commit()

        selected, details = select_recommended_source(db, now=now)
        assert selected is None and details is None

        selected, details = select_recommended_source(db, now=now, minimum_score=55)
        assert selected is None and details is None


def test_generation_is_disabled_by_default_and_does_not_record_or_enqueue(db_session_factory):
    now = datetime(2026, 12, 21, 1, 0, tzinfo=UTC)
    called = []
    with db_session_factory() as db:
        config = ensure_scheduler_config(db)
        _source(db, title="Linux server release notes", url="https://github.blog/server/release/", published_at=now)
        db.commit()
        result = run_generation_once(db, slot_key="generation:2026-12-21:09:00", scheduled_for=now, now=now, request_fn=lambda *_args, **_kwargs: called.append(True))
        assert result["status"] == "DISABLED"
        assert config.ai_generation_enabled is False
        assert called == []
        assert db.scalar(select(ScheduledRun)) is None


def test_enabled_schedule_with_no_candidate_does_not_register_a_generation_request(db_session_factory):
    now = datetime(2026, 12, 28, 1, 0, tzinfo=UTC)
    called = []
    with db_session_factory() as db:
        config = _enabled_config(db)
        set_worker_status(db, available=True, chatgpt_authenticated=True, now=now)
        db.commit()
        result = run_generation_once(
            db,
            slot_key="generation:no-candidate:2026-12-28:09:00",
            scheduled_for=now,
            now=now,
            request_fn=lambda *_args, **_kwargs: called.append(True),
        )

        assert result["status"] == "SKIPPED_NO_CANDIDATE"
        assert called == []
        assert db.scalar(select(GenerationJob)) is None
        run = db.scalar(select(ScheduledRun))
        assert run.status == "SKIPPED_NO_CANDIDATE"
        assert config.ai_generation_enabled is True


def test_mock_scheduled_pipeline_enqueues_once_and_processes_one_job(db_session_factory):
    now = datetime.now(UTC)
    source_url = "https://github.blog/security/release/"
    with db_session_factory() as db:
        _enabled_config(db)
        source = _source(db, title="Linux server security release notes", url=source_url, published_at=now - timedelta(hours=1))
        set_worker_status(db, available=True, chatgpt_authenticated=True, now=now)
        db.commit()

        def request_mock(session, source_id, *, now):
            item = session.get(SourceItem, source_id)
            job = GenerationJob(status="AWAITING_HOST_CLI", source_item_id=item.id, prompt=f"Summarize official source {item.url}", evidence_snapshot=json.dumps({"official_url": item.url}), created_at=now)
            session.add(job)
            session.flush()
            return job

        scheduled = run_generation_once(db, slot_key="generation:2026-12-21:09:00", scheduled_for=now, now=now, request_fn=request_mock)
        assert scheduled["status"] == "SUCCEEDED"
        job_id = scheduled["job_id"]
        job = db.get(GenerationJob, job_id)
        assert job.source_item_id == source.id
        assert job.approved_for_queue is True
        blocked = run_generation_once(
            db,
            slot_key="generation:second-slot",
            scheduled_for=now,
            now=now,
            request_fn=request_mock,
        )
        assert blocked["status"] == "SKIPPED_BUSY"
        provider = IntegrationMockProvider(source_url)
        result = process_approved_job_once(db, provider)
        assert result["status"] == "REVIEW_PENDING"
        assert provider.calls == 1
        assert process_approved_job_once(db, provider)["status"] == "IDLE"
        assert provider.calls == 1
        reservation = db.scalar(select(AIRequestReservation).where(AIRequestReservation.generation_job_id == job_id))
        assert reservation.status == "COMPLETED"


def test_auth_expiry_and_daily_limit_are_recorded_without_queueing(db_session_factory):
    now = datetime(2026, 12, 21, 1, 0, tzinfo=UTC)
    calls = []
    with db_session_factory() as db:
        _enabled_config(db)
        _source(db, title="Python server security update", url="https://github.blog/python/security/", published_at=now)
        set_worker_status(db, available=True, chatgpt_authenticated=False, error_code="authentication", now=now)
        db.commit()
        request = lambda *_args, **_kwargs: calls.append(True)
        auth = run_generation_once(db, slot_key="generation:2026-12-21:09:00", scheduled_for=now, now=now, request_fn=request)
        assert auth["status"] == "SKIPPED_AUTH_REQUIRED"
        assert calls == []

        set_worker_status(db, available=True, chatgpt_authenticated=True, now=now)
        db.add(DailyAIUsage(usage_date=local_usage_date(now), reserved_count=2))
        db.commit()
        limited = run_generation_once(db, slot_key="generation:2026-12-21:15:00", scheduled_for=now, now=now, request_fn=request)
        assert limited["status"] == "LIMIT_REACHED"
        assert calls == []
        runs = list(db.scalars(select(ScheduledRun).order_by(ScheduledRun.id)))
        assert [run.status for run in runs] == ["SKIPPED_AUTH_REQUIRED", "LIMIT_REACHED"]
        assert all(run.error_message for run in runs)


def test_generation_slot_is_idempotent_and_does_not_retry_failed_run(db_session_factory):
    now = datetime(2026, 12, 21, 1, 0, tzinfo=UTC)
    called = []
    with db_session_factory() as db:
        _enabled_config(db)
        first_source = _source(
            db, title="Ubuntu server security change notice",
            url="https://github.blog/ubuntu/security/", published_at=now,
        )
        set_worker_status(db, available=True, chatgpt_authenticated=True, now=now)
        db.commit()

        def request_mock(session, source_id, *, now):
            called.append(source_id)
            raise TimeoutError("test timeout")

        first = run_generation_once(db, slot_key="generation:2026-12-21:09:00", scheduled_for=now, now=now, request_fn=request_mock)
        second = run_generation_once(db, slot_key="generation:2026-12-21:09:00", scheduled_for=now, now=now, request_fn=request_mock)
        second_source = _source(
            db, title="Linux server update validation guide",
            url="https://github.blog/linux/updates/", published_at=now - timedelta(hours=1),
        )
        db.commit()
        later = run_generation_once(db, slot_key="generation:2026-12-21:15:00", scheduled_for=now, now=now, request_fn=request_mock)
        assert first["status"] == "FAILED"
        assert second["status"] == "DUPLICATE"
        assert later["status"] == "FAILED"
        assert called == [first_source.id, second_source.id]
        run = db.scalar(select(ScheduledRun).where(ScheduledRun.idempotency_key == "generation:2026-12-21:09:00"))
        assert run.error_message == "Queue preparation failed: TimeoutError"
        assert run.source_item_id is not None
        assert run.source_item_id == first_source.id


def test_interrupted_generation_slot_is_terminal_after_restart(db_session_factory):
    now = datetime.now(UTC)
    with db_session_factory() as db:
        source = _source(db, title="Ubuntu server security restart guidance", url="https://github.blog/ubuntu/restart/", published_at=now)
        run = ScheduledRun(
            idempotency_key="generation:interrupted-slot",
            task_kind="generation",
            source_item_id=source.id,
            scheduled_for=now,
            status="RUNNING",
        )
        db.add(run)
        db.commit()

        assert recover_interrupted_generation_runs(db, now=now) == 1
        assert run.status == "FAILED"
        assert "no automatic retry" in run.error_message
        assert recover_interrupted_generation_runs(db, now=now) == 0


def test_scheduled_daily_cap_uses_kst_date_boundary(db_session_factory):
    from datetime import timedelta

    now = datetime(2026, 12, 27, 15, 0, tzinfo=UTC)  # 2026-12-28 00:00 KST
    with db_session_factory() as db:
        config = _enabled_config(db)
        config.queue_worker_enabled = True
        previous_day_source = _source(
            db, title="Previous day source for KST boundary", url="https://github.blog/previous-day/",
            published_at=now - timedelta(hours=1),
        )
        current_day_source = _source(
            db, title="Current day source for KST boundary", url="https://github.blog/current-day/",
            published_at=now - timedelta(minutes=30),
        )
        set_worker_status(db, available=True, chatgpt_authenticated=True, now=now)
        db.add(ScheduledRun(
            idempotency_key="generation:previous-kst-day",
            task_kind="generation", source_item_id=previous_day_source.id,
            scheduled_for=now - timedelta(seconds=1), started_at=now - timedelta(seconds=1),
            finished_at=now - timedelta(seconds=1), status="FAILED",
        ))
        db.commit()

        def request(session, source_id, *, now):
            job = GenerationJob(
                status="AWAITING_HOST_CLI", source_item_id=source_id,
                prompt="fixture", created_at=now,
            )
            session.add(job)
            session.flush()
            return job

        result = run_generation_once(
            db, slot_key="generation:current-kst-day", scheduled_for=now, now=now,
            request_fn=request,
        )
        assert result["status"] == "SUCCEEDED"
        assert result["source_item_id"] == current_day_source.id
        job = db.scalar(select(GenerationJob).where(GenerationJob.source_item_id == current_day_source.id))
        job.status = "SUCCEEDED"
        db.commit()
        capped = run_generation_once(
            db, slot_key="generation:second-current-kst-day", scheduled_for=now, now=now,
            request_fn=request,
        )
        assert capped["status"] == "LIMIT_REACHED"
