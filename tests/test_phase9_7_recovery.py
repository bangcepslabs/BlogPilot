from datetime import UTC, datetime

from app.models.article import Article
from app.models.records import (
    GenerationJob,
    PublicationLog,
    ScheduledRun,
    TistoryPublisherHeartbeat,
)
from app.services.recovery import mark_interrupted_work


def test_restart_marks_running_external_work_terminal_without_retry(db_session_factory):
    now = datetime(2026, 12, 21, tzinfo=UTC)
    with db_session_factory() as db:
        job = GenerationJob(status="HOST_CLI_RUNNING", prompt="fixture")
        article = Article(title="In-flight editor", publication_status="PUBLISHING")
        db.add_all([job, article])
        db.flush()
        run = ScheduledRun(
            idempotency_key="publication:2026-12-21:10:00",
            task_kind="publication",
            scheduled_for=now,
            status="QUEUED",
            result_summary=f'{{"article_id": {article.id}}}',
        )
        claimed = PublicationLog(
            article_id=article.id,
            outcome="PUBLISHING",
            details="AUTO_PUBLICATION_CLAIMED:AUTO_PUBLIC",
        )
        db.add_all([run, claimed])
        db.commit()
        result = mark_interrupted_work(db, now=now)
        assert result == {"ai_jobs_marked_no_retry": 1, "publisher_jobs_marked_uncertain": 1}
        assert db.get(GenerationJob, job.id).status == "FAILED_NO_RETRY"
        assert db.get(Article, article.id).publication_status == "PUBLISH_UNCERTAIN"
        db.refresh(run)
        db.refresh(claimed)
        assert run.status == "PUBLISH_UNCERTAIN"
        assert run.finished_at is not None
        assert claimed.outcome == "PUBLISH_UNCERTAIN"
        assert mark_interrupted_work(db)["ai_jobs_marked_no_retry"] == 0
        assert mark_interrupted_work(db)["publisher_jobs_marked_uncertain"] == 0


def test_restart_preserves_publication_owned_by_a_live_worker(db_session_factory):
    now = datetime(2026, 12, 21, 12, tzinfo=UTC)
    with db_session_factory() as db:
        article = Article(title="Still running in Publisher", publication_status="PUBLISHING")
        db.add_all([
            article,
            TistoryPublisherHeartbeat(id=1, state="RUNNING", checked_at=now, paused=False),
        ])
        db.flush()
        log = PublicationLog(
            article_id=article.id,
            outcome="PUBLISHING",
            details="AUTO_PUBLICATION_SUBMIT_INTENT:AUTO_PUBLIC",
        )
        db.add(log)
        db.commit()

        result = mark_interrupted_work(db, now=now)

        assert result["publisher_jobs_marked_uncertain"] == 0
        assert db.get(Article, article.id).publication_status == "PUBLISHING"
        db.refresh(log)
        assert log.outcome == "PUBLISHING"


def test_restart_preserves_queued_publications_not_yet_claimed_by_a_worker(db_session_factory):
    now = datetime(2026, 12, 31, 12, tzinfo=UTC)
    with db_session_factory() as db:
        automatic = Article(title="Queued automatic publication", publication_status="PUBLISHING")
        attended = Article(title="Queued attended editor entry", publication_status="PUBLISHING")
        db.add_all([automatic, attended])
        db.flush()
        automatic_run = ScheduledRun(
            idempotency_key="publication:2026-12-31:automatic",
            task_kind="publication",
            scheduled_for=now,
            status="QUEUED",
            result_summary=f'{{"article_id": {automatic.id}}}',
        )
        automatic_log = PublicationLog(
            article_id=automatic.id,
            outcome="PUBLISHING",
            details="AUTO_PUBLICATION_QUEUED:AUTO_PUBLIC",
        )
        attended_log = PublicationLog(
            article_id=attended.id,
            outcome="PUBLISHING",
            details="PLAYWRIGHT_QUEUED: attended official-editor input only; no save or publish",
        )
        db.add_all([automatic_run, automatic_log, attended_log])
        db.commit()

        result = mark_interrupted_work(db, now=now)

        assert result["publisher_jobs_marked_uncertain"] == 0
        assert db.get(Article, automatic.id).publication_status == "PUBLISHING"
        assert db.get(Article, attended.id).publication_status == "PUBLISHING"
        db.refresh(automatic_run)
        db.refresh(automatic_log)
        db.refresh(attended_log)
        assert automatic_run.status == "QUEUED"
        assert automatic_log.outcome == "PUBLISHING"
        assert attended_log.outcome == "PUBLISHING"


def test_scheduled_publication_queue_survives_recovery_before_publisher_claim(
    db_session_factory, monkeypatch
):
    from app.core.config import get_settings
    from app.models.article import ArticleStatus
    from app.models.records import SchedulerConfig
    from app.services.publishing.automatic import queue_scheduled_publication_once

    monkeypatch.setenv("AUTO_PUBLISH", "true")
    get_settings.cache_clear()
    now = datetime(2026, 12, 31, 12, tzinfo=UTC)
    try:
        with db_session_factory() as db:
            db.add(SchedulerConfig(
                id=1,
                automatic_publication_enabled=True,
                publication_mode="AUTO_PUBLIC",
                daily_publication_limit=1,
            ))
            article = Article(
                title="Fresh queued test article",
                body="A test article that has not reached a browser.",
                status=ArticleStatus.APPROVED,
                validation_status="PASSED",
                fact_checked_at=now,
            )
            db.add(article)
            db.commit()
            article_id = article.id

            queued = queue_scheduled_publication_once(
                db,
                slot_key="publication:2026-12-31:12:00",
                scheduled_for=now,
                now=now,
            )
            recovered = mark_interrupted_work(db, now=now)

            assert queued == {
                "status": "QUEUED",
                "article_id": article_id,
                "mode": "AUTO_PUBLIC",
            }
            assert recovered["publisher_jobs_marked_uncertain"] == 0
            assert db.get(Article, article_id).publication_status == "PUBLISHING"
            run = db.query(ScheduledRun).filter_by(
                idempotency_key="publication:2026-12-31:12:00"
            ).one()
            assert run.status == "QUEUED"
            assert run.finished_at.replace(tzinfo=UTC) == now
    finally:
        get_settings.cache_clear()
