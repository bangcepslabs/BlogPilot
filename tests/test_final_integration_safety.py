from datetime import UTC, datetime

import pytest

from app.api.admin_routes import tistory_worker_claim_next
from app.models.records import GenerationJob, SourceItem
from app.services.auto_queue import process_approved_job_once
from app.services.research.automation import run_generation_once
from app.services.scheduler import ensure_scheduler_config, run_collection_once
from app.services.worker_safety import WorkerBlocked, claim_codex_job, set_worker_status


def test_global_pause_blocks_scheduled_request_registration(db_session_factory):
    now = datetime(2026, 12, 29, 0, 0, tzinfo=UTC)
    invoked = []
    with db_session_factory() as db:
        config = ensure_scheduler_config(db)
        config.ai_generation_enabled = True
        config.ai_generation_support_confirmed = True
        config.queue_worker_enabled = True
        config.automation_paused = True
        db.commit()

        result = run_generation_once(
            db,
            slot_key="generation:global-pause:2026-12-29:09:00",
            scheduled_for=now,
            now=now,
            request_fn=lambda *_args, **_kwargs: invoked.append(True),
        )

        assert result == {"status": "PAUSED"}
        assert invoked == []
        assert db.query(GenerationJob).count() == 0


def test_global_pause_blocks_scheduled_collection_without_calling_feed_provider(db_session_factory):
    now = datetime(2026, 12, 29, 0, 0, tzinfo=UTC)
    invoked = []
    with db_session_factory() as db:
        config = ensure_scheduler_config(db)
        config.automation_paused = True
        db.commit()

        result = run_collection_once(
            db,
            slot_key="collection:global-pause:2026-12-29:06:00",
            scheduled_for=now,
            collect_fn=lambda *_args: invoked.append(True),
        )

        assert result == {"status": "PAUSED"}
        assert invoked == []


def test_global_pause_blocks_direct_claim_and_provider_execution(db_session_factory):
    now = datetime.now(UTC)

    class NeverCallProvider:
        status = "mock"

        def generate(self, _prompt):
            pytest.fail("provider must not run while automation is paused")

    with db_session_factory() as db:
        config = ensure_scheduler_config(db)
        config.queue_worker_enabled = True
        config.automation_paused = True
        source = SourceItem(
            source_name="Official Fixture",
            title="Linux security release",
            url="https://example.org/security/release",
            category="security",
            published_at=now,
            collected_at=now,
        )
        db.add(source)
        db.flush()
        job = GenerationJob(
            status="AWAITING_HOST_CLI",
            source_item_id=source.id,
            prompt="fixture",
            approved_for_queue=True,
            created_at=now,
        )
        db.add(job)
        set_worker_status(db, available=True, chatgpt_authenticated=True, now=now)
        db.commit()

        with pytest.raises(WorkerBlocked) as blocked:
            claim_codex_job(db, job.id, now=now)
        assert blocked.value.status_code == 423

        assert process_approved_job_once(db, NeverCallProvider()) == {"status": "GLOBAL_PAUSED"}
        db.refresh(job)
        assert job.status == "AWAITING_HOST_CLI"


def test_global_pause_blocks_publisher_claim(db_session_factory):
    with db_session_factory() as db:
        config = ensure_scheduler_config(db)
        config.publisher_auto_queue_enabled = True
        config.automation_paused = True
        db.commit()

        assert tistory_worker_claim_next(db) == {"status": "paused"}
