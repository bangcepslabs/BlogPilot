import asyncio
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from app.models.records import (
    AIRequestReservation,
    DailyAIUsage,
    FeedSource,
    GenerationJob,
    ScheduledRun,
    SourceItem,
)
from app.services.ai.providers import MockAIProvider
from app.services.scheduler import (
    CollectionScheduler,
    ensure_scheduler_config,
    next_collection_time,
    recover_interrupted_collection_runs,
    run_collection_once,
)
from app.services.worker_safety import (
    local_usage_date,
    recover_interrupted_generation_jobs,
)

KST = ZoneInfo("Asia/Seoul")


def test_next_collection_time_uses_kst_and_moves_to_next_day_at_slot():
    just_before_evening = datetime(2026, 12, 16, 17, 59, tzinfo=KST)
    at_evening = datetime(2026, 12, 16, 18, 0, tzinfo=KST)

    assert next_collection_time(["06:00", "18:00"], now=just_before_evening) == datetime(
        2026, 12, 16, 18, 0, tzinfo=KST
    )
    assert next_collection_time(["06:00", "18:00"], now=at_evening) == datetime(
        2026, 12, 17, 6, 0, tzinfo=KST
    )
    assert local_usage_date(datetime(2026, 12, 16, 15, 30, tzinfo=UTC)) == "2026-12-17"


def test_scheduler_registers_generation_jobs_only_after_both_gates(db_session_factory):
    async def scenario():
        scheduler = CollectionScheduler(db_session_factory)
        scheduler.start()
        try:
            assert not any(job.id.startswith("generation-") for job in scheduler.scheduler.get_jobs())
            with db_session_factory() as db:
                config = ensure_scheduler_config(db)
                config.ai_generation_enabled = True
                config.ai_generation_support_confirmed = False
                config.ai_generation_times = ["09:15"]
                db.commit()
            scheduler.refresh()
            assert not any(job.id.startswith("generation-") for job in scheduler.scheduler.get_jobs())

            with db_session_factory() as db:
                config = ensure_scheduler_config(db)
                config.ai_generation_support_confirmed = True
                db.commit()
            scheduler.refresh()
            generation_jobs = [job for job in scheduler.scheduler.get_jobs() if job.id.startswith("generation-")]
            assert [job.id for job in generation_jobs] == ["generation-0915"]
            assert generation_jobs[0].max_instances == 1
        finally:
            scheduler.shutdown()

    asyncio.run(scenario())


def test_admin_configures_collection_and_ai_schedule_with_explicit_support_confirmation(client):
    initial = client.get("/api/v1/admin/scheduler")
    assert initial.status_code == 200
    assert initial.json()["collection_times"] == ["06:00", "18:00"]
    assert initial.json()["collection_enabled"] is False
    assert initial.json()["ai_generation_enabled"] is False
    assert initial.json()["ai_generation_support_confirmed"] is False

    updated = client.put(
        "/api/v1/admin/scheduler",
        json={"collection_enabled": True, "collection_times": ["05:30", "17:45"]},
    )
    assert updated.status_code == 200
    assert updated.json()["collection_enabled"] is True
    assert updated.json()["collection_times"] == ["05:30", "17:45"]
    assert updated.json()["timezone"] == "Asia/Seoul"
    assert updated.json()["ai_generation_enabled"] is False

    rejected = client.put(
        "/api/v1/admin/scheduler",
        json={
            "collection_enabled": True,
            "collection_times": ["05:30", "17:45"],
            "ai_generation_enabled": True,
        },
    )
    assert rejected.status_code == 409
    assert client.get("/api/v1/admin/scheduler").json()["ai_generation_enabled"] is False

    enabled = client.put(
        "/api/v1/admin/scheduler",
        json={
            "collection_enabled": True,
            "collection_times": ["05:30", "17:45"],
            "ai_generation_enabled": True,
            "ai_generation_times": ["09:15"],
            "ai_generation_support_confirmed": True,
        },
    )
    assert enabled.status_code == 200
    assert enabled.json()["ai_generation_enabled"] is True
    assert enabled.json()["ai_generation_times"] == ["09:15"]
    assert enabled.json()["generation_schedule_state"] == "CONFIGURED_SCHEDULER_STOPPED"
    assert enabled.json()["next_generation_at"] is None


def test_operations_page_shows_collection_and_ai_schedules_separately(client):
    response = client.get("/operations")
    assert response.status_code == 200
    assert "수집 예약 활성화" in response.text
    assert "예약 생성 활성화" in response.text
    assert "계정의 무인 사용 지원 범위와 과금 조건을 확인했다" in response.text
    assert "id=\"ai-generation-enabled\" type=\"checkbox\"" in response.text
    assert "Codex worker 상태: 오프라인" in response.text
    assert "오늘 예약 요청: 0/2" in response.text


def test_admin_can_resolve_interrupted_ai_job_without_retry(client, db_session_factory):
    with db_session_factory() as db:
        job = GenerationJob(status="HOST_CLI_RUNNING", prompt="never expose this")
        db.add(job)
        db.commit()
        job_id = job.id

    page = client.get("/operations")
    assert f"작업 #{job_id}" in page.text
    resolved = client.post(f"/api/v1/admin/generation-jobs/{job_id}/resolve-uncertain")
    assert resolved.status_code == 200
    assert resolved.json()["status"] == "FAILED_NO_RETRY"
    assert client.post(f"/api/v1/admin/generation-jobs/{job_id}/resolve-uncertain").status_code == 409


@pytest.mark.parametrize("times", [["25:00"], ["06:00", "06:00"], [], ["6:00"]])
def test_collection_schedule_rejects_invalid_times(client, times):
    response = client.put(
        "/api/v1/admin/scheduler",
        json={"collection_enabled": True, "collection_times": times},
    )
    assert response.status_code == 422


def test_enabled_generation_schedule_requires_at_least_one_time(client):
    response = client.put(
        "/api/v1/admin/scheduler",
        json={
            "collection_enabled": False,
            "collection_times": ["06:00"],
            "ai_generation_enabled": True,
            "ai_generation_times": [],
            "ai_generation_support_confirmed": True,
        },
    )
    assert response.status_code == 422


def test_scheduled_collection_run_is_persisted_and_idempotent(db_session_factory):
    from app.services.scheduler import run_collection_once

    scheduled_for = datetime(2026, 12, 16, 6, 0, tzinfo=KST)
    calls = []

    def collect(db):
        calls.append("collected")
        db.add(
            SourceItem(
                source_name="OpenAI",
                title="Scheduled official source",
                url="https://openai.com/index/scheduled-source/",
                category="AI",
            )
        )
        return {"added": 2, "duplicates": 1, "skipped": 0, "failures": 0}

    def score(_db, _item, *, now):
        calls.append("scored")

    with db_session_factory() as db:
        first = run_collection_once(
            db,
            slot_key="collection:2026-12-16:06:00",
            scheduled_for=scheduled_for,
            collect_fn=collect,
            recommend_fn=score,
        )
        db.commit()
    with db_session_factory() as db:
        duplicate = run_collection_once(
            db,
            slot_key="collection:2026-12-16:06:00",
            scheduled_for=scheduled_for,
            collect_fn=collect,
            recommend_fn=score,
        )
        db.commit()
        rows = list(db.scalars(select(ScheduledRun)))

    assert first["status"] == "SUCCEEDED"
    assert duplicate["status"] == "DUPLICATE"
    assert calls == ["collected", "scored"]
    assert len(rows) == 1
    assert rows[0].result_summary == '{"added": 2, "duplicates": 1, "skipped": 0, "failures": 0, "recommendations_calculated": 1, "failure_categories": []}'


def test_mock_provider_is_not_called_by_automatic_collection(db_session_factory, monkeypatch):
    provider = MockAIProvider()
    calls = []
    monkeypatch.setattr(provider, "generate", lambda _prompt: calls.append("called"))

    def collect(db):
        db.add(
            SourceItem(
                source_name="OpenAI",
                title="Collection-only fixture",
                url="https://openai.com/index/collection-only/",
                category="AI",
            )
        )
        return {"added": 1, "duplicates": 0, "skipped": 0, "failures": 0}

    with db_session_factory() as db:
        config = ensure_scheduler_config(db)
        assert config.ai_generation_enabled is False
        result = run_collection_once(
            db,
            slot_key="collection:2026-12-16:18:00",
            scheduled_for=datetime(2026, 12, 16, 18, 0, tzinfo=KST),
            collect_fn=collect,
            recommend_fn=lambda *_args, **_kwargs: {"duplicate_blocked": False},
        )
        assert list(db.scalars(select(GenerationJob))) == []
        db.commit()

    assert result["status"] == "SUCCEEDED"
    assert calls == []


def test_partial_collection_records_safe_failure_categories(db_session_factory):
    with db_session_factory() as db:
        result = run_collection_once(
            db,
            slot_key="collection:2026-12-17:06:00",
            scheduled_for=datetime(2026, 12, 17, 6, 0, tzinfo=KST),
            collect_fn=lambda _db: {
                "added": 1,
                "duplicates": 0,
                "skipped": 0,
                "failures": 1,
                "failure_categories": ["OpenAI:HTTPStatusError"],
            },
            recommend_fn=lambda *_args, **_kwargs: {"duplicate_blocked": False},
        )
        db.commit()
        run = db.scalar(select(ScheduledRun))

    assert result["status"] == "PARTIAL"
    assert run.error_message == "Feed failures: OpenAI:HTTPStatusError"
    assert "authorization" not in run.error_message.lower()


def test_scheduler_registers_unique_kst_jobs_and_removes_them_when_disabled(db_session_factory):
    async def verify():
        scheduler = CollectionScheduler(session_factory=db_session_factory)
        scheduler.start()
        assert [job.id for job in scheduler.scheduler.get_jobs()] == ["publisher-recovery"]
        scheduler.refresh(enabled=True, collection_times=["06:00", "18:00"])
        jobs = [job for job in scheduler.scheduler.get_jobs() if job.id != "publisher-recovery"]
        assert len(jobs) == 2
        assert len({job.id for job in jobs}) == 2
        assert all(job.max_instances == 1 and job.coalesce for job in jobs)
        assert all(job.trigger.timezone.key == "Asia/Seoul" for job in jobs)
        scheduler.refresh(enabled=False, collection_times=["06:00", "18:00"])
        assert [job.id for job in scheduler.scheduler.get_jobs()] == ["publisher-recovery"]
        scheduler.shutdown()

    asyncio.run(verify())


def test_scheduler_restores_persisted_times_after_restart(db_session_factory):
    with db_session_factory() as db:
        config = ensure_scheduler_config(db)
        config.collection_enabled = True
        config.collection_times = ["05:45", "17:30"]
        db.commit()

    async def verify():
        first = CollectionScheduler(session_factory=db_session_factory)
        first.start()
        assert {job.id for job in first.scheduler.get_jobs()} == {
            "collection-0545", "collection-1730", "publisher-recovery"
        }
        first.shutdown()

        second = CollectionScheduler(session_factory=db_session_factory)
        second.start()
        assert {job.id for job in second.scheduler.get_jobs()} == {
            "collection-0545", "collection-1730", "publisher-recovery"
        }
        second.shutdown()

    asyncio.run(verify())


def _add_generation_jobs(db_session_factory, count=3):
    ids = []
    with db_session_factory() as db:
        for index in range(count):
            source = SourceItem(
                source_name="OpenAI",
                title=f"Official source {index}",
                url=f"https://openai.com/index/scheduler-test-{index}/",
                category="AI",
            )
            db.add(source)
            db.flush()
            job = GenerationJob(
                status="AWAITING_HOST_CLI", source_item_id=source.id, prompt="test-only"
            )
            db.add(job)
            db.flush()
            ids.append(job.id)
        db.commit()
    return ids


def _worker_status(client, authenticated=True):
    return client.post(
        "/api/v1/worker/status",
        json={"available": True, "chatgpt_authenticated": authenticated},
    )


def test_worker_auth_pause_daily_budget_and_single_concurrency(client, db_session_factory):
    job_ids = _add_generation_jobs(db_session_factory)
    assert _worker_status(client, authenticated=False).status_code == 200
    paused = client.post("/api/v1/worker/claim-next", json={})
    assert paused.status_code == 423

    assert _worker_status(client).status_code == 200
    first = client.post("/api/v1/worker/claim-next", json={})
    assert first.status_code == 200
    assert first.json()["job_id"] == job_ids[0]

    with db_session_factory() as db:
        assert db.scalar(select(DailyAIUsage.reserved_count)) == 1
        assert len(list(db.scalars(select(AIRequestReservation)))) == 1

    concurrent = client.post("/api/v1/worker/claim-next", json={})
    assert concurrent.status_code == 409
    failed = client.post(f"/api/v1/generation-jobs/{job_ids[0]}/fail", json={})
    assert failed.status_code == 200
    assert failed.json()["status"] == "FAILED_NO_RETRY"
    retry = client.post(f"/api/v1/generation-jobs/{job_ids[0]}/claim", json={})
    assert retry.status_code == 409
    with db_session_factory() as db:
        first_job = db.get(GenerationJob, job_ids[0])
        source_id = first_job.source_item_id
    duplicate_source_request = client.post(
        "/api/v1/generation-jobs", json={"source_item_id": source_id}
    )
    assert duplicate_source_request.status_code == 409

    second = client.post("/api/v1/worker/claim-next", json={})
    assert second.status_code == 200
    assert second.json()["job_id"] == job_ids[1]
    assert client.post(f"/api/v1/generation-jobs/{job_ids[1]}/fail", json={}).status_code == 200

    over_limit = client.post("/api/v1/worker/claim-next", json={})
    assert over_limit.status_code == 429
    status = client.get("/api/v1/system/status").json()
    assert status["today_generation_count"] == 2
    assert status["daily_generation_limit"] == 2
    assert status["worker_status"] == "paused"
    assert status["worker_queue_state"] == "LIMIT_REACHED"


def test_generation_request_four_in_terminal_state_is_not_registered_again(client, db_session_factory):
    job_ids = _add_generation_jobs(db_session_factory, count=4)
    with db_session_factory() as db:
        existing = db.get(GenerationJob, job_ids[3])
        existing.status = "FAILED_NO_RETRY"
        existing.error_message = "Previous request result is uncertain; no retry."
        db.commit()
        source_id = existing.source_item_id

    duplicate = client.post("/api/v1/generation-jobs", json={"source_item_id": source_id})

    assert job_ids[3] == 4
    assert duplicate.status_code == 409
    with db_session_factory() as db:
        assert len(list(db.scalars(select(GenerationJob.id)))) == 4


def test_restart_marks_ambiguous_generation_failed_without_retry(db_session_factory):
    job_ids = _add_generation_jobs(db_session_factory, count=1)
    with db_session_factory() as db:
        job = db.get(GenerationJob, job_ids[0])
        job.status = "HOST_CLI_RUNNING"
        db.add(
            DailyAIUsage(usage_date="2026-12-16", reserved_count=1)
        )
        db.add(
            AIRequestReservation(
                generation_job_id=job.id,
                source_item_id=job.source_item_id,
                usage_date="2026-12-16",
                status="RESERVED",
            )
        )
        db.commit()
    with db_session_factory() as db:
        assert recover_interrupted_generation_jobs(db) == 1
        db.commit()
        job = db.get(GenerationJob, job_ids[0])
        reservation = db.scalar(select(AIRequestReservation))

    assert job.status == "FAILED_NO_RETRY"
    assert "불확실" in job.error_message
    assert reservation.status == "FAILED_NO_RETRY"
    assert reservation.usage_date == "2026-12-16"


def test_restart_records_interrupted_collection_as_failure(db_session_factory):
    with db_session_factory() as db:
        db.add(
            ScheduledRun(
                idempotency_key="collection:2026-12-16:06:00",
                task_kind="collection",
                scheduled_for=datetime(2026, 12, 16, 6, 0, tzinfo=KST),
                status="RUNNING",
            )
        )
        db.commit()
    with db_session_factory() as db:
        assert recover_interrupted_collection_runs(db) == 1
        db.commit()
        run = db.scalar(select(ScheduledRun))
    assert run.status == "FAILED"
    assert run.error_message == "Interrupted during restart"


def test_public_status_reports_only_sanitized_operations_state(client, db_session_factory):
    _add_generation_jobs(db_session_factory, count=2)
    payload = client.get("/api/v1/system/status").json()
    assert payload["service"] == "ok"
    assert payload["database"] == "ok"
    assert payload["pending_jobs"] == 2
    assert payload["current_generation_status"] == "idle"
    assert payload["collection_times"] == ["06:00", "18:00"]
    assert payload["ai_generation_schedule_enabled"] is False
    for forbidden in (
        "worker_token",
        "authorization",
        "password",
        "secret",
        "error_message",
        "prompt",
        "DATABASE_URL",
    ):
        assert forbidden.lower() not in str(payload).lower()


def test_public_status_reports_kst_collection_and_failure_times(client, db_session_factory):
    with db_session_factory() as db:
        db.add(
            FeedSource(
                name="Status test",
                url="https://openai.com/feed.xml",
                category="AI",
                last_checked_at=datetime(2026, 12, 16, 9, 0, tzinfo=UTC),
            )
        )
        db.add_all(
            [
                ScheduledRun(
                    idempotency_key="collection:success",
                    task_kind="collection",
                    scheduled_for=datetime(2026, 12, 15, 21, 0, tzinfo=UTC),
                    started_at=datetime(2026, 12, 15, 21, 0, tzinfo=UTC),
                    finished_at=datetime(2026, 12, 15, 21, 1, tzinfo=UTC),
                    status="SUCCEEDED",
                ),
                ScheduledRun(
                    idempotency_key="collection:failure",
                    task_kind="collection",
                    scheduled_for=datetime(2026, 12, 16, 9, 0, tzinfo=UTC),
                    started_at=datetime(2026, 12, 16, 9, 0, tzinfo=UTC),
                    finished_at=datetime(2026, 12, 16, 9, 2, tzinfo=UTC),
                    status="PARTIAL",
                    error_message="OpenAI:HTTPStatusError",
                ),
            ]
        )
        db.commit()
    payload = client.get("/api/v1/system/status").json()
    assert payload["last_collection_at"].endswith("+09:00")
    assert payload["last_success_at"].endswith("+09:00")
    assert payload["last_failure_at"].endswith("+09:00")
    assert "OpenAI:HTTPStatusError" not in str(payload)
