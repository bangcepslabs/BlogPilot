from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.article import Article
from app.models.records import AIRequestReservation, GenerationJob, PublicationLog
from app.services.publishing import PublicationStatus


def mark_interrupted_work(db: Session, *, now: datetime | None = None) -> dict[str, int]:
    """Resolve ambiguous in-flight work after restart without replaying external actions."""
    current = now or datetime.now(UTC)
    ai_jobs = list(db.scalars(select(GenerationJob).where(GenerationJob.status == "HOST_CLI_RUNNING")))
    for job in ai_jobs:
        job.status = "FAILED_NO_RETRY"
        job.error_message = "앱 재시작 시 실행 결과가 불명확해 자동 재시도하지 않는다. 관리자 확인이 필요하다."
        reservation = db.scalar(select(AIRequestReservation).where(
            AIRequestReservation.generation_job_id == job.id
        ))
        if reservation is not None and reservation.status == "RESERVED":
            reservation.status = "FAILED_NO_RETRY"
            reservation.finished_at = current
    publishing = list(db.scalars(select(Article).where(
        Article.publication_status == PublicationStatus.PUBLISHING.value,
        Article.deleted_at.is_(None),
    )))
    for article in publishing:
        article.publication_status = PublicationStatus.PUBLISH_UNCERTAIN.value
        db.add(PublicationLog(article_id=article.id, outcome=PublicationStatus.PUBLISH_UNCERTAIN.value,
                              details="앱 재시작 후 Publisher 결과가 불명확하다. 관리자 확인 전 재시도하지 않는다."))
    db.commit()
    return {"ai_jobs_marked_no_retry": len(ai_jobs), "publisher_jobs_marked_uncertain": len(publishing)}
