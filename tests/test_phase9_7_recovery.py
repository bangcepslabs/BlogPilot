from datetime import UTC, datetime

from sqlalchemy import select

from app.models.article import Article
from app.models.records import GenerationJob, PublicationLog
from app.services.recovery import mark_interrupted_work


def test_restart_marks_running_external_work_terminal_without_retry(db_session_factory):
    with db_session_factory() as db:
        job = GenerationJob(status="HOST_CLI_RUNNING", prompt="fixture")
        article = Article(title="In-flight editor", publication_status="PUBLISHING")
        db.add_all([job, article])
        db.commit()
        result = mark_interrupted_work(db, now=datetime(2026, 12, 21, tzinfo=UTC))
        assert result == {"ai_jobs_marked_no_retry": 1, "publisher_jobs_marked_uncertain": 1}
        assert db.get(GenerationJob, job.id).status == "FAILED_NO_RETRY"
        assert db.get(Article, article.id).publication_status == "PUBLISH_UNCERTAIN"
        assert db.scalar(select(PublicationLog).where(PublicationLog.article_id == article.id)) is not None
        assert mark_interrupted_work(db)["ai_jobs_marked_no_retry"] == 0
