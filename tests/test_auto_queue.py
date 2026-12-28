import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Barrier

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.db.session import Base
from app.models.records import (
    AIRequestReservation,
    DailyAIUsage,
    GenerationJob,
    SchedulerConfig,
    SourceItem,
    WorkerHeartbeat,
)
from app.services.ai.providers import MockAIProvider
from app.services.operations import operations_snapshot
from app.services.worker_safety import WorkerBlocked, claim_codex_job, set_worker_status


class ValidMockProvider(MockAIProvider):
    def __init__(self):
        self.calls = 0

    def generate(self, prompt: str) -> str:
        self.calls += 1
        return json.dumps(
            {
                "title": "리눅스 서비스 운영 점검 방법을 정리한다",
                "seo_description": "systemd와 worker 운영에서 확인할 핵심 상태와 점검 절차를 정리한다.",
                "category": "개발",
                "tags": ["Linux", "systemd", "worker", "운영", "보안"],
                "body_markdown": "# 핵심 내용\n\n운영 상태를 확인하고 실패 원인을 기록한다.\n\n## 점검\n\n서비스와 작업 상태를 별도로 확인한다.\n\n| 상태 | 조치 |\n|---|---|\n| 중지 | 원인 확인 |\n\n```sh\nsystemctl status blogpilot-worker\n```\n\n추정 결과를 사실로 표시하지 않는다.",
                "official_sources": ["https://github.blog/"],
            }
        )


def _make_approved_job(db_session_factory):
    with db_session_factory() as db:
        config = db.get(SchedulerConfig, 1)
        if config is None:
            config = SchedulerConfig(id=1)
            db.add(config)
        config.queue_worker_enabled = True
        source = SourceItem(
            source_name="GitHub Blog",
            title="GitHub engineering update",
            url="https://github.blog/",
            summary="Official engineering update",
            category="개발",
        )
        db.add(source)
        db.flush()
        job = GenerationJob(
            status="AWAITING_HOST_CLI",
            source_item_id=source.id,
            prompt="Draft a Korean article from official evidence.",
        )
        db.add(job)
        db.flush()
        job.approved_for_queue = True
        job.approved_for_queue_at = datetime.now(UTC)
        set_worker_status(db, available=True, chatgpt_authenticated=True)
        return job.id


def test_auto_queue_disabled_by_default(client):
    response = client.get("/api/v1/system/status")
    assert response.status_code == 200
    payload = response.json()
    assert payload["queue_worker_enabled"] is False
    assert payload["ai_generation_schedule_enabled"] is False


def test_stale_worker_heartbeat_is_reported_offline_after_restart(client, db_session_factory):
    with db_session_factory() as db:
        set_worker_status(
            db,
            available=True,
            chatgpt_authenticated=True,
            now=datetime(2026, 1, 1, tzinfo=UTC),
        )
    payload = client.get("/api/v1/system/status").json()
    assert payload["worker_status"] == "offline"
    assert payload["worker_last_seen_at"] is not None


def test_admin_can_pause_and_resume_queue_worker(client):
    paused = client.get("/api/v1/admin/worker-control")
    assert paused.status_code == 200
    assert paused.json()["queue_worker_enabled"] is False

    resumed = client.put(
        "/api/v1/admin/worker-control",
        json={"queue_worker_enabled": True},
        headers={"X-CSRF-Token": "test-csrf"},
    )
    assert resumed.status_code == 200
    assert resumed.json()["queue_worker_enabled"] is True

    paused = client.put(
        "/api/v1/admin/worker-control",
        json={"queue_worker_enabled": False},
        headers={"X-CSRF-Token": "test-csrf"},
    )
    assert paused.status_code == 200
    assert paused.json()["queue_worker_enabled"] is False


def test_admin_acknowledgement_clears_persisted_limit_stop(client, db_session_factory):
    with db_session_factory() as db:
        db.add(WorkerHeartbeat(
            id=1, state="ONLINE", available=True, chatgpt_authenticated=True,
            ai_paused=False, queue_state="LIMIT_REACHED", checked_at=datetime.now(UTC),
        ))
        db.commit()
    response = client.post(
        "/api/v1/admin/worker-control/acknowledge-stop",
        headers={"X-CSRF-Token": "test-csrf"},
    )
    assert response.status_code == 200
    assert response.json()["queue_state"] == "IDLE"


def test_only_admin_approved_jobs_are_claimed_and_duplicate_claim_is_blocked(
    client, db_session_factory, monkeypatch
):
    from app.core.config import get_settings

    monkeypatch.setenv("WORKER_TOKEN", "w" * 48)
    get_settings.cache_clear()
    try:
        with db_session_factory() as db:
            config = db.get(SchedulerConfig, 1)
            if config is None:
                config = SchedulerConfig(id=1)
                db.add(config)
            config.queue_worker_enabled = True
            source = SourceItem(
                source_name="GitHub Blog",
                title="Official release",
                url="https://github.blog/",
                category="개발",
            )
            db.add(source)
            db.flush()
            job = GenerationJob(status="AWAITING_HOST_CLI", source_item_id=source.id, prompt="safe")
            db.add(job)
            db.flush()
            unapproved_id = job.id
            second_source = SourceItem(
                source_name="GitHub Blog",
                title="Another official release",
                url="https://github.blog/changelog/",
                category="개발",
            )
            db.add(second_source)
            db.flush()
            approved = GenerationJob(status="AWAITING_HOST_CLI", source_item_id=second_source.id, prompt="safe")
            db.add(approved)
            db.commit()
            approved_id = approved.id
            set_worker_status(db, available=True, chatgpt_authenticated=True)

        approved_request = client.post(
            f"/api/v1/admin/generation-jobs/{approved_id}/approve-for-queue"
        )
        assert approved_request.status_code == 200
        headers = {"Authorization": f"Bearer {'w' * 48}"}
        first_claim = client.post("/api/v1/worker/queue/claim-next", headers=headers)
        assert first_claim.status_code == 200
        assert first_claim.json()["job_id"] == approved_id
        assert client.post("/api/v1/worker/queue/claim-next", headers=headers).status_code == 409
        with db_session_factory() as db:
            unapproved = db.get(GenerationJob, unapproved_id)
            assert unapproved.status == "AWAITING_HOST_CLI"
    finally:
        get_settings.cache_clear()


def test_mock_provider_processes_approved_queue_once_and_persists_article(client, db_session_factory):
    from app.services.auto_queue import process_approved_job_once

    job_id = _make_approved_job(db_session_factory)
    provider = ValidMockProvider()
    with db_session_factory() as db:
        result = process_approved_job_once(db, provider)
    assert result["status"] == "REVIEW_PENDING"
    assert provider.calls == 1

    with db_session_factory() as db:
        job = db.get(GenerationJob, job_id)
        reservation = db.scalar(
            select(AIRequestReservation).where(AIRequestReservation.generation_job_id == job_id)
        )
        assert job.status == "REVIEW_PENDING"
        assert job.output
        assert reservation.status == "COMPLETED"
        snapshot = operations_snapshot(db, scheduler_running=False)
        assert snapshot["last_success_at"] is not None
        assert snapshot["generation_counts"]["succeeded"] == 1
    status = client.get("/api/v1/system/status").json()
    assert status["last_success_at"] is not None
    assert status["last_generation_success_at"] is not None
    assert status["generation_counts"]["succeeded"] == 1
    assert "prompt" not in str(status).lower()


def test_queue_requires_global_enable_and_does_not_retry_ambiguous_job(db_session_factory):
    from app.services.auto_queue import process_approved_job_once
    from app.services.worker_safety import (
        claim_approved_codex_job,
        recover_interrupted_generation_jobs,
    )

    job_id = _make_approved_job(db_session_factory)
    provider = ValidMockProvider()
    with db_session_factory() as db:
        config = db.get(SchedulerConfig, 1)
        config.queue_worker_enabled = False
        db.commit()
        assert process_approved_job_once(db, provider)["status"] == "PAUSED"
        assert provider.calls == 0

        config.queue_worker_enabled = True
        db.commit()
        from app.services.worker_safety import acknowledge_worker_stop
        acknowledge_worker_stop(db)
        running = claim_approved_codex_job(db)
        assert running is not None and running.id == job_id
        assert recover_interrupted_generation_jobs(db) == 1
        assert running.status == "FAILED_NO_RETRY"
        assert process_approved_job_once(db, provider)["status"] == "PAUSED"
        acknowledge_worker_stop(db)
        assert process_approved_job_once(db, provider)["status"] == "IDLE"
        assert provider.calls == 0


def test_queue_worker_failure_is_terminal_and_not_replayed(db_session_factory):
    from app.services.auto_queue import process_approved_job_once

    class FailedMockProvider(MockAIProvider):
        calls = 0

        def generate(self, prompt):
            self.calls += 1
            raise TimeoutError("mock timeout")

    job_id = _make_approved_job(db_session_factory)
    provider = FailedMockProvider()
    with db_session_factory() as db:
        first = process_approved_job_once(db, provider)
        second = process_approved_job_once(db, provider)
    assert first["status"] == "FAILED_NO_RETRY"
    assert second["status"] == "PAUSED"
    assert provider.calls == 1
    with db_session_factory() as db:
        job = db.get(GenerationJob, job_id)
        reservation = db.scalar(
            select(AIRequestReservation).where(AIRequestReservation.generation_job_id == job_id)
        )
        assert job.status == "FAILED_NO_RETRY"
        assert reservation.status == "FAILED_NO_RETRY"


def test_concurrent_sqlite_claims_allow_only_one_running_job(tmp_path):
    engine = create_engine(
        f"sqlite:///{(tmp_path / 'queue-race.sqlite3').as_posix()}",
        connect_args={"check_same_thread": False, "timeout": 10},
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    with factory() as db:
        config = SchedulerConfig(id=1, queue_worker_enabled=True)
        source = SourceItem(
            source_name="GitHub Blog", title="Race test", url="https://github.blog/race-test/"
        )
        db.add_all([config, source])
        db.flush()
        job = GenerationJob(status="AWAITING_HOST_CLI", source_item_id=source.id, prompt="test")
        db.add(job)
        db.commit()
        set_worker_status(db, available=True, chatgpt_authenticated=True)
        job_id = job.id

    barrier = Barrier(2)

    def claim_once():
        with factory() as db:
            barrier.wait(timeout=5)
            try:
                claimed = claim_codex_job(db, job_id)
                return ("claimed", claimed.id if claimed else None)
            except WorkerBlocked:
                return ("blocked", None)

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: claim_once(), range(2)))
    assert sorted(item[0] for item in results) == ["blocked", "claimed"]
    with factory() as db:
        assert db.scalar(select(GenerationJob.status).where(GenerationJob.id == job_id)) == "HOST_CLI_RUNNING"
        assert db.scalar(select(DailyAIUsage.reserved_count)) == 1
    engine.dispose()
