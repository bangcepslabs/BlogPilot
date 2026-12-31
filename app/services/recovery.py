import json
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.article import Article
from app.models.records import (
    AIRequestReservation,
    GenerationJob,
    PublicationLog,
    ScheduledRun,
    TistoryPublisherHeartbeat,
)
from app.services.publishing import ATTENDED_CLAIMED_MARKER, PublicationStatus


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
    publishing = recover_interrupted_publication_jobs(db, now=current)
    db.commit()
    return {"ai_jobs_marked_no_retry": len(ai_jobs), "publisher_jobs_marked_uncertain": publishing}


def recover_interrupted_publication_jobs(
    db: Session,
    *,
    now: datetime | None = None,
    heartbeat_timeout_seconds: int = 180,
) -> int:
    """Mark claimed work without a fresh RUNNING heartbeat uncertain.

    Articles are moved to PUBLISHING when they are queued, before a Publisher
    claims the queue row. Queued markers are recoverable work and must survive
    an app restart or a Publisher that has not connected yet. Only the atomic
    claim markers can have reached the browser and therefore become uncertain.
    """
    current = now or datetime.now(UTC)
    heartbeat = db.get(TistoryPublisherHeartbeat, 1)
    if heartbeat is not None and heartbeat.state == "RUNNING" and heartbeat.checked_at is not None:
        checked_at = heartbeat.checked_at
        if checked_at.tzinfo is None:
            checked_at = checked_at.replace(tzinfo=UTC)
        if 0 <= (current - checked_at).total_seconds() <= heartbeat_timeout_seconds:
            return 0

    active_claim = (
        (PublicationLog.details == ATTENDED_CLAIMED_MARKER)
        | PublicationLog.details.like("AUTO_PUBLICATION_CLAIMED:%")
        | PublicationLog.details.like("AUTO_PUBLICATION_SUBMIT_INTENT:%")
    )
    publishing_ids = list(db.scalars(
        select(PublicationLog.article_id)
        .where(
            PublicationLog.outcome == PublicationStatus.PUBLISHING.value,
            active_claim,
        )
        .distinct()
    ))
    publishing = list(db.scalars(
        select(Article).where(
            Article.id.in_(publishing_ids),
            Article.publication_status == PublicationStatus.PUBLISHING.value,
            Article.deleted_at.is_(None),
        )
    ))
    for article in publishing:
        article.publication_status = PublicationStatus.PUBLISH_UNCERTAIN.value
        detail = "Publisher heartbeat expired while a claim was active; result is uncertain and must not be replayed."
        active_log = db.scalar(
            select(PublicationLog)
            .where(
                PublicationLog.article_id == article.id,
                PublicationLog.outcome == PublicationStatus.PUBLISHING.value,
            )
            .order_by(PublicationLog.id.desc())
            .limit(1)
        )
        if active_log is None:
            db.add(PublicationLog(
                article_id=article.id,
                outcome=PublicationStatus.PUBLISH_UNCERTAIN.value,
                details=detail,
            ))
        else:
            active_log.outcome = PublicationStatus.PUBLISH_UNCERTAIN.value
            active_log.details = f"{active_log.details}; {detail}"[:1000]

        for run in db.scalars(
            select(ScheduledRun).where(
                ScheduledRun.task_kind == "publication",
                ScheduledRun.status.in_(["QUEUED", "RUNNING"]),
            )
        ):
            try:
                result = json.loads(run.result_summary or "{}")
            except (TypeError, ValueError):
                continue
            if result.get("article_id") == article.id:
                run.status = "PUBLISH_UNCERTAIN"
                run.error_message = detail[:120]
                run.finished_at = current
    if publishing:
        db.flush()
    return len(publishing)
