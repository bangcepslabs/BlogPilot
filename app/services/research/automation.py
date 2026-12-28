"""Safe scheduled selection and queueing; this module never invokes an AI provider."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime, time, timedelta

import httpx
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.records import (
    DailyAIUsage,
    GenerationJob,
    ScheduledRun,
    SchedulerConfig,
    SourceItem,
    WorkerHeartbeat,
)
from app.services.research.generation import request_generation_job
from app.services.research.recommendations import recommendation_data
from app.services.worker_safety import (
    KST,
    MAX_DAILY_CODEX_REQUESTS,
    local_usage_date,
    worker_is_ready,
)

MINIMUM_RECOMMENDATION_SCORE = 65


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def select_recommended_source(
    db: Session,
    *,
    now: datetime | None = None,
    max_age: timedelta = timedelta(hours=72),
    minimum_score: int = MINIMUM_RECOMMENDATION_SCORE,
) -> tuple[SourceItem | None, dict | None]:
    """Return the highest scored recent source that has no known duplicate or prior job."""
    current = _utc(now or datetime.now(UTC))
    cutoff = current - max_age
    items = list(db.scalars(select(SourceItem).order_by(SourceItem.id)))
    previously_attempted = set(
        db.scalars(
            select(ScheduledRun.source_item_id).where(
                ScheduledRun.task_kind == "generation",
                ScheduledRun.source_item_id.is_not(None),
            )
        )
    )
    ranked: list[tuple[int, datetime, int, SourceItem, dict]] = []
    for item in items:
        published = _utc(item.published_at or item.collected_at)
        if published < cutoff or published > current + timedelta(minutes=5):
            continue
        if item.id in previously_attempted or db.scalar(
            select(GenerationJob.id).where(GenerationJob.source_item_id == item.id).limit(1)
        ):
            continue
        details = recommendation_data(db, item, now=current)
        if (
            details.get("duplicate_blocked")
            or details.get("potential_duplicate")
            or details["recommendation_score"] < minimum_score
        ):
            continue
        ranked.append((details["recommendation_score"], published, item.id, item, details))
    if not ranked:
        return None, None
    _, _, _, item, details = max(ranked, key=lambda value: (value[0], value[1], -value[2]))
    return item, details


def _record_terminal_run(
    db: Session, *, run: ScheduledRun, status: str, now: datetime, error: str = "", summary: dict | None = None
) -> dict:
    run.status = status
    run.error_message = error[:120]
    run.result_summary = json.dumps(summary or {}, ensure_ascii=False, separators=(",", ":"))
    run.finished_at = now
    db.commit()
    return {"status": status, **(summary or {}), **({"error": error[:120]} if error else {})}


def run_generation_once(
    db: Session,
    *,
    slot_key: str,
    scheduled_for: datetime,
    now: datetime | None = None,
    request_fn: Callable | None = None,
) -> dict:
    """Create at most one approved queue job for a configured slot, without running AI."""
    current = _utc(now or datetime.now(UTC))
    if db.get_bind().dialect.name == "sqlite":
        db.connection().exec_driver_sql("BEGIN IMMEDIATE")
    config = db.get(SchedulerConfig, 1)
    if config is None or not config.ai_generation_enabled or not config.ai_generation_support_confirmed:
        db.rollback()
        return {"status": "DISABLED"}
    if db.scalar(select(ScheduledRun.id).where(ScheduledRun.idempotency_key == slot_key)):
        db.rollback()
        return {"status": "DUPLICATE"}

    running = db.scalar(
        select(ScheduledRun.id).where(
            ScheduledRun.task_kind == "generation", ScheduledRun.status == "RUNNING"
        ).limit(1)
    )
    if running is not None:
        db.rollback()
        return {"status": "SKIPPED_BUSY"}

    run = ScheduledRun(
        idempotency_key=slot_key,
        task_kind="generation",
        scheduled_for=_utc(scheduled_for),
        started_at=current,
        status="RUNNING",
    )
    db.add(run)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        return {"status": "DUPLICATE"}

    heartbeat = db.get(WorkerHeartbeat, 1)
    if heartbeat is None or heartbeat.ai_paused or not heartbeat.chatgpt_authenticated:
        return _record_terminal_run(
            db, run=run, status="SKIPPED_AUTH_REQUIRED", now=current,
            error="Codex worker authentication is unavailable",
        )
    if not worker_is_ready(db, now=current):
        return _record_terminal_run(
            db, run=run, status="SKIPPED_WORKER_OFFLINE", now=current,
            error="Codex worker is offline or its heartbeat is stale",
        )
    if not config.queue_worker_enabled:
        return _record_terminal_run(
            db, run=run, status="SKIPPED_QUEUE_DISABLED", now=current,
            error="Approved Codex queue processing is disabled",
        )

    active = db.scalar(
        select(GenerationJob.id).where(
            or_(
                GenerationJob.status == "HOST_CLI_RUNNING",
                (GenerationJob.status == "AWAITING_HOST_CLI") & GenerationJob.approved_for_queue.is_(True),
            ),
        ).limit(1)
    )
    if active is not None:
        return _record_terminal_run(
            db, run=run, status="SKIPPED_BUSY", now=current,
            error="An approved generation job is already active or queued",
        )

    usage = db.get(DailyAIUsage, local_usage_date(current))
    local_day = current.astimezone(KST).date()
    start_day = datetime.combine(local_day, time.min, tzinfo=KST).astimezone(UTC)
    end_day = start_day + timedelta(days=1)
    heartbeat = db.get(WorkerHeartbeat, 1)
    if heartbeat and heartbeat.queue_state in {"LIMIT_REACHED", "PAUSED", "AUTH_REQUIRED"}:
        return _record_terminal_run(
            db, run=run, status=heartbeat.queue_state, now=current,
            error="Codex execution is stopped pending administrator action",
        )
    scheduled_used = db.scalar(
        select(func.count(ScheduledRun.id)).where(
            ScheduledRun.id != run.id,
            ScheduledRun.task_kind == "generation",
            ScheduledRun.source_item_id.is_not(None),
            ScheduledRun.scheduled_for >= start_day,
            ScheduledRun.scheduled_for < end_day,
        )
    ) or 0
    if scheduled_used >= 1:
        return _record_terminal_run(
            db, run=run, status="LIMIT_REACHED", now=current,
            error="Daily scheduled generation limit has been reached",
            summary={"used": scheduled_used, "limit": 1},
        )
    pending = db.scalar(
        select(func.count(GenerationJob.id)).where(
            GenerationJob.status == "AWAITING_HOST_CLI",
            GenerationJob.approved_for_queue.is_(True),
            GenerationJob.created_at >= start_day,
            GenerationJob.created_at < end_day,
        )
    ) or 0
    used = (usage.reserved_count if usage else 0) + pending
    if used >= MAX_DAILY_CODEX_REQUESTS:
        return _record_terminal_run(
            db, run=run, status="LIMIT_REACHED", now=current,
            error="Daily Codex request limit has been reached",
            summary={"used": used, "limit": MAX_DAILY_CODEX_REQUESTS},
        )

    item, details = select_recommended_source(db, now=current)
    if item is None:
        return _record_terminal_run(
            db, run=run, status="SKIPPED_NO_CANDIDATE", now=current,
            error="No recent non-duplicate source is eligible",
        )
    # Persist the source claim before any verification request. A crash or error
    # after this point must not cause a later scheduled slot to try it again.
    run.source_item_id = item.id
    db.commit()
    try:
        if request_fn is None:
            with httpx.Client(timeout=httpx.Timeout(12.0, connect=5.0), follow_redirects=False) as client:
                job = request_generation_job(db, item.id, client=client, now=current)
        else:
            job = request_fn(db, item.id, now=current)
        if job.status != "AWAITING_HOST_CLI":
            raise ValueError("Generation request did not create an awaiting queue job")
        job.approved_for_queue = True
        job.approved_for_queue_at = current
        return _record_terminal_run(
            db, run=run, status="SUCCEEDED", now=current,
            summary={"source_item_id": item.id, "job_id": job.id, "recommendation_score": details["recommendation_score"]},
        )
    except Exception as exc:  # noqa: BLE001 - queue preparation is terminal; never retry it
        db.rollback()
        run = db.scalar(select(ScheduledRun).where(ScheduledRun.idempotency_key == slot_key))
        if run is None:
            run = ScheduledRun(
                idempotency_key=slot_key,
                task_kind="generation",
                scheduled_for=_utc(scheduled_for),
                started_at=current,
                status="FAILED",
            )
            db.add(run)
            try:
                db.flush()
            except IntegrityError:
                db.rollback()
                return {"status": "DUPLICATE"}
        return _record_terminal_run(
            db, run=run, status="FAILED", now=current,
            error=f"Queue preparation failed: {type(exc).__name__}",
            summary={"source_item_id": item.id},
        )


def recover_interrupted_generation_runs(db: Session, *, now: datetime | None = None) -> int:
    """Persist interrupted scheduled slots as terminal failures; never replay them."""
    current = _utc(now or datetime.now(UTC))
    runs = list(
        db.scalars(
            select(ScheduledRun).where(
                ScheduledRun.task_kind == "generation", ScheduledRun.status == "RUNNING"
            )
        )
    )
    for run in runs:
        run.status = "FAILED"
        run.error_message = "Interrupted by application restart; no automatic retry"
        run.finished_at = current
        run.result_summary = json.dumps(
            {"source_item_id": run.source_item_id} if run.source_item_id else {},
            separators=(",", ":"),
        )
    if runs:
        db.commit()
    return len(runs)
