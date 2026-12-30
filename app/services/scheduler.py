import json
import logging
from collections.abc import Callable
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.models.records import ScheduledRun, SchedulerConfig, SourceItem
from app.services.operational_events import record_event
from app.services.recovery import recover_interrupted_publication_jobs
from app.services.research.automation import (
    recover_interrupted_generation_runs,
    run_generation_once,
)
from app.services.research.feeds import MAX_FEEDS_PER_RUN, collect_feeds
from app.services.research.recommendations import recommendation_data
from app.services.worker_safety import recover_interrupted_generation_jobs

KST = ZoneInfo("Asia/Seoul")
DEFAULT_COLLECTION_TIMES = ["06:00", "18:00"]
logger = logging.getLogger(__name__)


def ensure_scheduler_config(db: Session) -> SchedulerConfig:
    config = db.get(SchedulerConfig, 1)
    if config is None:
        config = SchedulerConfig(
            id=1,
            collection_enabled=False,
            collection_times=DEFAULT_COLLECTION_TIMES.copy(),
            timezone="Asia/Seoul",
            ai_generation_enabled=False,
            automatic_approval_enabled=get_settings().auto_approval_enabled,
            automatic_approval_initialized=True,
        )
        db.add(config)
        db.flush()
    elif not config.automatic_approval_initialized:
        # One-time compatibility bridge: preserve the existing environment setting,
        # then let the database-backed administrator control own future changes.
        config.automatic_approval_enabled = get_settings().auto_approval_enabled
        config.automatic_approval_initialized = True
        db.flush()
    return config


def next_collection_time(
    collection_times: list[str], *, now: datetime | None = None, enabled: bool = True
) -> datetime | None:
    if not enabled or not collection_times:
        return None
    current = now or datetime.now(UTC)
    if current.tzinfo is None:
        current = current.replace(tzinfo=UTC)
    current = current.astimezone(KST)
    candidates = []
    for day_offset in (0, 1):
        day = current.date() + timedelta(days=day_offset)
        for value in collection_times:
            hour, minute = (int(part) for part in value.split(":"))
            candidate = datetime.combine(day, time(hour, minute), tzinfo=KST)
            if candidate > current:
                candidates.append(candidate)
    return min(candidates) if candidates else None


def run_collection_once(
    db: Session,
    *,
    slot_key: str,
    scheduled_for: datetime,
    collect_fn: Callable[[Session], dict] = collect_feeds,
    recommend_fn: Callable = recommendation_data,
) -> dict:
    config = db.get(SchedulerConfig, 1)
    if config is not None and config.automation_paused:
        return {"status": "PAUSED"}
    existing = db.scalar(
        select(ScheduledRun.id).where(ScheduledRun.idempotency_key == slot_key)
    )
    if existing is not None:
        return {"status": "DUPLICATE"}
    active = db.scalar(
        select(ScheduledRun.id).where(
            ScheduledRun.task_kind == "collection", ScheduledRun.status == "RUNNING"
        )
    )
    if active is not None:
        return {"status": "SKIPPED_BUSY"}

    now = datetime.now(UTC)
    scheduled_utc = (
        scheduled_for.astimezone(UTC)
        if scheduled_for.tzinfo is not None
        else scheduled_for.replace(tzinfo=UTC)
    )
    run = ScheduledRun(
        idempotency_key=slot_key,
        task_kind="collection",
        scheduled_for=scheduled_utc,
        started_at=now,
        status="RUNNING",
    )
    db.add(run)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        return {"status": "DUPLICATE"}

    max_source_id = db.scalar(select(func.max(SourceItem.id))) or 0
    try:
        result = collect_fn(db)
        new_items = db.scalars(select(SourceItem).where(SourceItem.id > max_source_id)).all()
        recommendation_count = 0
        for item in new_items:
            recommendation = recommend_fn(db, item, now=now)
            if not isinstance(recommendation, dict) or not recommendation.get("duplicate_blocked"):
                recommendation_count += 1
        summary = {
            key: int(result.get(key, 0))
            for key in ("added", "duplicates", "skipped", "failures")
        }
        summary["recommendations_calculated"] = recommendation_count
        source_results = result.get("source_results")
        if isinstance(source_results, list) and source_results:
            summary["source_results"] = [
                {
                    "name": str(row.get("name", ""))[:120],
                    "status": str(row.get("status", "UNKNOWN"))[:30],
                    "added": max(0, int(row.get("added", 0))),
                    "duplicates": max(0, int(row.get("duplicates", 0))),
                    "invalid_entries": max(0, int(row.get("invalid_entries", 0))),
                    "entries": max(0, int(row.get("entries", 0))),
                    "error": str(row.get("error", ""))[:160],
                }
                for row in source_results[:MAX_FEEDS_PER_RUN]
                if isinstance(row, dict)
            ]
        categories = result.get("failure_categories", [])
        summary["failure_categories"] = [str(value)[:100] for value in categories[:8]] if isinstance(categories, list) else []
        run.result_summary = json.dumps(summary, ensure_ascii=False)
        run.status = "PARTIAL" if summary["failures"] else "SUCCEEDED"
        run.error_message = (
            "Feed failures: " + ", ".join(summary["failure_categories"])
            if summary["failure_categories"]
            else "Feed collection reported one or more source failures" if summary["failures"] else ""
        )[:120]
        response = {"status": run.status, **summary}
    except Exception as exc:  # noqa: BLE001 - scheduler failures must be durably recorded without retry
        db.rollback()
        run = db.scalar(select(ScheduledRun).where(ScheduledRun.idempotency_key == slot_key))
        if run is None:
            run = ScheduledRun(
                idempotency_key=slot_key,
                task_kind="collection",
                scheduled_for=scheduled_utc,
                started_at=now,
            )
            db.add(run)
        run.status = "FAILED"
        run.error_message = type(exc).__name__[:120]
        run.result_summary = "{}"
        response = {"status": "FAILED", "error": run.error_message}
    run.finished_at = datetime.now(UTC)
    record_event(
        db,
        event_key=f"collection-run:{run.id}",
        kind="FEED_COLLECTION_FAILED" if run.status in {"FAILED", "PARTIAL"} else "FEED_COLLECTION_COMPLETED",
        severity="ERROR" if run.status in {"FAILED", "PARTIAL"} else "INFO",
        related_job_id=run.id,
        details=f"status={run.status}; added={summary.get('added', 0)}; failures={summary.get('failures', 0)}",
    )
    db.commit()
    return response


class CollectionScheduler:
    """One in-process APScheduler; durable configuration and run history live in SQLite."""

    def __init__(self, session_factory=SessionLocal):
        self.session_factory = session_factory
        self.scheduler = AsyncIOScheduler(timezone=KST, job_defaults={"coalesce": True})

    @property
    def running(self) -> bool:
        return self.scheduler.running

    def start(self) -> None:
        try:
            with self.session_factory() as db:
                recover_interrupted_generation_jobs(db)
                recover_interrupted_collection_runs(db)
                recover_interrupted_generation_runs(db)
                ensure_scheduler_config(db)
                db.commit()
        except SQLAlchemyError:
            logger.warning("Collection scheduler stayed idle because the database schema is unavailable")
            self.scheduler.start()
            return
        self.scheduler.start()
        self.scheduler.add_job(
            self._recover_interrupted_publications,
            trigger=IntervalTrigger(seconds=30, timezone=UTC),
            id="publisher-recovery",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
            next_run_time=datetime.now(UTC),
        )
        self.refresh()

    def _recover_interrupted_publications(self) -> None:
        try:
            with self.session_factory() as db:
                recovered = recover_interrupted_publication_jobs(db)
                if recovered:
                    db.commit()
        except SQLAlchemyError:
            logger.exception("Publisher recovery pass failed; no publication was replayed")

    def refresh(
        self,
        *,
        enabled: bool | None = None,
        collection_times: list[str] | None = None,
        ai_enabled: bool | None = None,
        ai_times: list[str] | None = None,
        ai_support_confirmed: bool | None = None,
    ) -> None:
        if any(value is None for value in (enabled, collection_times, ai_enabled, ai_times, ai_support_confirmed)):
            with self.session_factory() as db:
                config = ensure_scheduler_config(db)
                db.commit()
                enabled = config.collection_enabled if enabled is None else enabled
                collection_times = list(config.collection_times) if collection_times is None else collection_times
                ai_enabled = config.ai_generation_enabled if ai_enabled is None else ai_enabled
                ai_times = list(config.ai_generation_times) if ai_times is None else ai_times
                ai_support_confirmed = (
                    config.ai_generation_support_confirmed
                    if ai_support_confirmed is None
                    else ai_support_confirmed
                )
        if not self.scheduler.running:
            return
        for job in self.scheduler.get_jobs():
            if job.id.startswith(("collection-", "generation-", "publication-")):
                self.scheduler.remove_job(job.id)
        if enabled:
            for value in collection_times or []:
                hour, minute = (int(part) for part in value.split(":"))
                self.scheduler.add_job(
                    self._run_collection_slot,
                    trigger=CronTrigger(hour=hour, minute=minute, timezone=KST),
                    id=f"collection-{hour:02d}{minute:02d}",
                    kwargs={"slot": value},
                    replace_existing=True,
                    max_instances=1,
                    coalesce=True,
                    misfire_grace_time=3600,
                )
        if ai_enabled and ai_support_confirmed:
            for value in ai_times or []:
                hour, minute = (int(part) for part in value.split(":"))
                self.scheduler.add_job(
                    self._run_generation_slot,
                    trigger=CronTrigger(hour=hour, minute=minute, timezone=KST),
                    id=f"generation-{hour:02d}{minute:02d}",
                    kwargs={"slot": value},
                    replace_existing=True,
                    max_instances=1,
                    coalesce=True,
                    misfire_grace_time=60,
                )
        with self.session_factory() as db:
            config = ensure_scheduler_config(db)
            publish_enabled = (
                config.automatic_publication_enabled
                and config.publication_mode != "MANUAL"
                and get_settings().auto_publish
                and not config.automation_paused
            )
            publication_times = list(config.publication_times)
        if publish_enabled:
            for value in publication_times:
                hour, minute = (int(part) for part in value.split(":"))
                self.scheduler.add_job(
                    self._run_publication_slot,
                    trigger=CronTrigger(hour=hour, minute=minute, timezone=KST),
                    id=f"publication-{hour:02d}{minute:02d}",
                    kwargs={"slot": value},
                    replace_existing=True,
                    max_instances=1,
                    coalesce=True,
                    misfire_grace_time=60,
                )

    def _run_collection_slot(self, *, slot: str) -> dict:
        now = datetime.now(KST)
        hour, minute = (int(part) for part in slot.split(":"))
        scheduled_for = datetime.combine(now.date(), time(hour, minute), tzinfo=KST)
        slot_key = f"collection:{now.date().isoformat()}:{slot}"
        with self.session_factory() as db:
            config = ensure_scheduler_config(db)
            if not config.collection_enabled or slot not in config.collection_times:
                db.rollback()
                return {"status": "DISABLED"}
            db.commit()
            return run_collection_once(db, slot_key=slot_key, scheduled_for=scheduled_for)

    def _run_generation_slot(self, *, slot: str) -> dict:
        now = datetime.now(KST)
        hour, minute = (int(part) for part in slot.split(":"))
        scheduled_for = datetime.combine(now.date(), time(hour, minute), tzinfo=KST)
        slot_key = f"generation:{now.date().isoformat()}:{slot}"
        with self.session_factory() as db:
            config = ensure_scheduler_config(db)
            if (
                not config.ai_generation_enabled
                or not config.ai_generation_support_confirmed
                or slot not in config.ai_generation_times
            ):
                db.rollback()
                return {"status": "DISABLED"}
            db.commit()
            return run_generation_once(db, slot_key=slot_key, scheduled_for=scheduled_for)

    def _run_publication_slot(self, *, slot: str) -> dict:
        from app.services.publishing.automatic import queue_scheduled_publication_once

        now = datetime.now(KST)
        hour, minute = (int(part) for part in slot.split(":"))
        scheduled_for = datetime.combine(now.date(), time(hour, minute), tzinfo=KST)
        slot_key = f"publication:{now.date().isoformat()}:{slot}"
        with self.session_factory() as db:
            config = ensure_scheduler_config(db)
            if (
                not config.automatic_publication_enabled
                or config.publication_mode == "MANUAL"
                or not get_settings().auto_publish
                or config.automation_paused
                or slot not in config.publication_times
            ):
                db.rollback()
                return {"status": "DISABLED"}
            db.commit()
            return queue_scheduled_publication_once(
                db, slot_key=slot_key, scheduled_for=scheduled_for
            )

    def shutdown(self) -> None:
        if self.scheduler.running:
            self.scheduler.shutdown(wait=False)


def recover_interrupted_collection_runs(db: Session) -> int:
    runs = list(
        db.scalars(
            select(ScheduledRun).where(
                ScheduledRun.task_kind == "collection", ScheduledRun.status == "RUNNING"
            )
        )
    )
    for run in runs:
        run.status = "FAILED"
        run.error_message = "Interrupted during restart"
        run.finished_at = datetime.now(UTC)
    if runs:
        db.commit()
    return len(runs)
