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
