"""Durable, opt-in scheduling for one-way Publisher queue handoff."""

from __future__ import annotations

import json
from datetime import UTC, datetime, time, timedelta

from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.article import Article, ArticleStatus
from app.models.records import ScheduledRun, SchedulerConfig
from app.services.operational_events import record_event
from app.services.publishing import (
    AUTOMATIC_QUEUE_PREFIX,
    PublicationBlocked,
    PublicationMode,
    PublicationStatus,
    _append_log,
    has_automatic_approval,
    prepare_manual_publication,
    published_title_duplicates,
)
from app.services.scheduler import KST


def automatic_publication_available(config: SchedulerConfig) -> bool:
    """Require the persisted administrator switch and the host master gate."""
    return bool(
        config.automatic_publication_enabled
        and config.publication_mode in {mode.value for mode in PublicationMode if mode != PublicationMode.MANUAL}
        and get_settings().auto_publish
    )


def _daily_automatic_slots(db: Session, now: datetime) -> int:
    local = now.astimezone(KST)
    start = datetime.combine(local.date(), time.min, tzinfo=KST).astimezone(UTC)
    end = start + timedelta(days=1)
    return db.scalar(
        select(func.count(ScheduledRun.id)).where(
            ScheduledRun.task_kind == "publication",
            ScheduledRun.scheduled_for >= start,
            ScheduledRun.scheduled_for < end,
            ScheduledRun.status.in_(
                ["QUEUED", "SUCCEEDED", "FAILED_NO_RETRY", "PUBLISH_UNCERTAIN"]
            ),
        )
    ) or 0


def queue_scheduled_publication_once(
    db: Session,
    *,
    slot_key: str,
    scheduled_for: datetime,
    now: datetime | None = None,
) -> dict:
    """Queue one eligible article exactly once; never interacts with the browser.

    A durable scheduled-run row and the article's PUBLISHING claim are committed
    together. Startup recovery moves an interrupted claim to PUBLISH_UNCERTAIN.
    """
    current = now or datetime.now(UTC)
    config = db.scalar(
        select(SchedulerConfig).where(SchedulerConfig.id == 1).with_for_update()
    )
    if config is None or config.automation_paused:
        return {"status": "PAUSED" if config else "DISABLED"}
    # SQLite has no row-level SELECT FOR UPDATE; this no-op write serializes
    # independent scheduler calls on its singleton control row.
    db.execute(
        update(SchedulerConfig)
        .where(SchedulerConfig.id == config.id)
        .values(automation_paused=SchedulerConfig.automation_paused)
    )
    db.refresh(config)
    if config.automation_paused:
        db.rollback()
        return {"status": "PAUSED"}
    if not automatic_publication_available(config):
        return {"status": "DISABLED"}
    if slot_key in set(db.scalars(select(ScheduledRun.idempotency_key).where(
        ScheduledRun.idempotency_key == slot_key
    ))):
        return {"status": "DUPLICATE"}
    if db.scalar(select(ScheduledRun.id).where(
        ScheduledRun.task_kind == "publication", ScheduledRun.status == "RUNNING"
    )):
        return {"status": "SKIPPED_BUSY"}
    if db.scalar(select(Article.id).where(
        Article.publication_status == PublicationStatus.PUBLISHING.value,
        Article.deleted_at.is_(None),
    )):
        return {"status": "SKIPPED_BUSY"}

    scheduled_utc = scheduled_for.astimezone(UTC) if scheduled_for.tzinfo else scheduled_for.replace(tzinfo=UTC)
    run = ScheduledRun(
        idempotency_key=slot_key,
        task_kind="publication",
        scheduled_for=scheduled_utc,
        started_at=current,
        status="RUNNING",
    )
    db.add(run)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        return {"status": "DUPLICATE"}

    if _daily_automatic_slots(db, current) >= max(0, min(3, config.daily_publication_limit)):
        run.status = "LIMIT_REACHED"
        run.error_message = "Daily automatic publication limit reached"
        run.result_summary = json.dumps({"mode": config.publication_mode})
        run.finished_at = current
        db.commit()
        return {"status": "LIMIT_REACHED"}

    candidates = list(db.scalars(
        select(Article)
        .where(
            Article.status == ArticleStatus.APPROVED,
            or_(
                Article.publication_status.in_(
                    [PublicationStatus.NOT_PUBLISHED.value, PublicationStatus.PUBLISH_PENDING.value]
                ),
                (Article.publication_status == PublicationStatus.DRAFT_SAVED.value)
                & Article.publisher_draft_id.is_not(None),
            ),
            Article.deleted_at.is_(None),
            Article.validation_status.notin_(["NEEDS_REVIEW", "SOURCE_UNAVAILABLE", "VALIDATION_FAILED"]),
        )
        .order_by(Article.approved_at.asc(), Article.created_at.asc(), Article.id.asc())
        .limit(50)
    ))
    article = next(
        (
            candidate
            for candidate in candidates
            if candidate.fact_checked_at is not None or has_automatic_approval(db, candidate)
        ),
        None,
    )
    if article is None:
        run.status = "NO_CANDIDATE"
        run.error_message = "No approved, validated, unpublished article was eligible"
        run.result_summary = json.dumps({"mode": config.publication_mode})
        run.finished_at = current
        db.commit()
        return {"status": "NO_CANDIDATE"}
    if published_title_duplicates(db, article):
        run.status = "NO_CANDIDATE"
        run.error_message = "A published or imported article has the same normalized title"
        run.result_summary = json.dumps({"mode": config.publication_mode})
        run.finished_at = current
        record_event(
            db,
            event_key=f"automatic-publication-duplicate:{run.id}",
            kind="DUPLICATE_PUBLICATION_BLOCKED",
            severity="WARNING",
            related_job_id=article.id,
            details="Automatic publication was not queued because an existing title matched.",
            now=current,
        )
        db.commit()
        return {"status": "DUPLICATE_BLOCKED"}

    try:
        if article.publication_status == PublicationStatus.NOT_PUBLISHED.value:
            prepare_manual_publication(db, article)
    except PublicationBlocked as exc:
        run.status = "NO_CANDIDATE"
        run.error_message = str(exc)[:120]
        run.finished_at = current
        db.commit()
        return {"status": "NO_CANDIDATE", "reason": run.error_message}

    article.publication_status = PublicationStatus.PUBLISHING.value
    marker = f"{AUTOMATIC_QUEUE_PREFIX}{config.publication_mode}"
    _append_log(db, article, PublicationStatus.PUBLISHING, marker)
    run.status = "QUEUED"
    run.result_summary = json.dumps(
        {"article_id": article.id, "mode": config.publication_mode}, ensure_ascii=False
    )
    run.finished_at = current
    record_event(
        db,
        event_key=f"automatic-publication-queued:{run.id}",
        kind="AUTOMATIC_PUBLICATION_QUEUED",
        severity="INFO",
        related_job_id=article.id,
        details=f"mode={config.publication_mode}; scheduled slot queued once",
        now=current,
    )
    db.commit()
    return {"status": "QUEUED", "article_id": article.id, "mode": config.publication_mode}
