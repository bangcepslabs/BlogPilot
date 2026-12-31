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
from app.services.operational_events import record_event
from app.services.research.generation import request_generation_job
from app.services.research.recommendations import recommendation_data
from app.services.worker_safety import (
    KST,
    MAX_DAILY_CODEX_REQUESTS,
    local_usage_date,
    worker_is_ready,
)

MINIMUM_RECOMMENDATION_SCORE = 65
PREFERRED_SOURCE_AGE = timedelta(hours=72)
MAX_SOURCE_AGE = timedelta(hours=168)


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def select_recommended_source(
    db: Session,
    *,
    now: datetime | None = None,
    max_age: timedelta = MAX_SOURCE_AGE,
    preferred_age: timedelta = PREFERRED_SOURCE_AGE,
    minimum_score: int = MINIMUM_RECOMMENDATION_SCORE,
) -> tuple[SourceItem | None, dict | None]:
    item, details, _diagnostics = select_recommended_source_with_diagnostics(
        db,
        now=now,
        max_age=max_age,
        preferred_age=preferred_age,
        minimum_score=minimum_score,
    )
    return item, details


def select_recommended_source_with_diagnostics(
    db: Session,
    *,
    now: datetime | None = None,
    max_age: timedelta = MAX_SOURCE_AGE,
    preferred_age: timedelta = PREFERRED_SOURCE_AGE,
    minimum_score: int = MINIMUM_RECOMMENDATION_SCORE,
) -> tuple[SourceItem | None, dict | None, dict]:
    """Prefer eligible sources published within 72 hours, then fall back through 168."""
    current = _utc(now or datetime.now(UTC))
    items = list(db.scalars(select(SourceItem).order_by(SourceItem.id)))
    previously_attempted = set(
        db.scalars(
            select(ScheduledRun.source_item_id).where(
                ScheduledRun.task_kind == "generation",
                ScheduledRun.source_item_id.is_not(None),
            )
        )
    )
    previously_requested = set(
        db.scalars(
            select(GenerationJob.source_item_id).where(GenerationJob.source_item_id.is_not(None))
        )
    )
    eligible: list[tuple[int, datetime, int, SourceItem, dict, timedelta]] = []
    missing_date = outside_age = prior_request = duplicate_suspected = below_score = 0
    low_relevance = promotional = 0
    for item in items:
        if item.published_at is None:
            missing_date += 1
            continue
        published = _utc(item.published_at)
        age = current - published
        if age > max_age or age < -timedelta(minutes=5):
            outside_age += 1
            continue
        if item.id in previously_attempted or item.id in previously_requested:
            prior_request += 1
            continue
        details = recommendation_data(db, item, now=current)
        if details.get("duplicate_blocked") or details.get("potential_duplicate"):
            duplicate_suspected += 1
            continue
        technical_relevance = details.get("technical_relevance", details["recommendation_score"])
        if technical_relevance < 10:
            low_relevance += 1
            continue
        if details.get("promotional_content"):
            promotional += 1
            continue
        if details["recommendation_score"] < minimum_score:
            below_score += 1
            continue
        age_hours = max(0, int(age.total_seconds() // 3600))
        details = {**details, "source_age_hours": age_hours}
        eligible.append((details["recommendation_score"], published, item.id, item, details, age))

    preferred = [candidate for candidate in eligible if candidate[5] <= preferred_age]
    fallback = [candidate for candidate in eligible if candidate[5] > preferred_age]
    pool = preferred or fallback
    selected_window = 72 if preferred else 168 if fallback else None
    diagnostics = {
        "search_target_count": len(items),
        "preferred_window_hours": int(preferred_age.total_seconds() // 3600),
        "fallback_window_hours": int(max_age.total_seconds() // 3600),
        "excluded_missing_publication_date_count": missing_date,
        "excluded_by_age_count": outside_age,
        "excluded_existing_request_count": prior_request,
        "excluded_duplicate_suspected_count": duplicate_suspected,
        "excluded_low_relevance_count": low_relevance,
        "excluded_promotional_content_count": promotional,
        "excluded_below_score_count": below_score,
        "eligible_72h_count": len(preferred),
        "eligible_168h_fallback_count": len(fallback),
        "final_eligible_count": len(eligible),
        "minimum_recommendation_score": minimum_score,
        "selected_window_hours": selected_window,
        "fallback_used": bool(fallback and not preferred),
    }
    if not items:
        diagnostics["reason_code"] = "NO_STORED_SOURCES"
        diagnostics["reason"] = "저장된 소재가 없다."
    elif pool:
        diagnostics["reason_code"] = "ELIGIBLE_SOURCE_SELECTED"
        diagnostics["reason"] = (
            f"추천 점수 {minimum_score}점 이상 소재 {len(eligible)}건 중 "
            f"최근 {selected_window}시간 후보를 우선 선택했다."
        )
    elif missing_date and missing_date == len(items):
        diagnostics["reason_code"] = "PUBLICATION_DATE_MISSING"
        diagnostics["reason"] = "게시일을 확인할 수 있는 소재가 없어 생성 대상을 고르지 않았다."
    elif outside_age and outside_age + missing_date == len(items):
        diagnostics["reason_code"] = "OUTSIDE_168_HOURS"
        diagnostics["reason"] = "게시일이 168시간 범위 밖이거나 게시일이 없어 후보가 없다."
    else:
        diagnostics["reason_code"] = "NO_ELIGIBLE_CANDIDATE"
        diagnostics["reason"] = (
            "적격 소재가 없다. 제외 현황: "
            f"기간 초과 {outside_age}건, 기존 생성 요청 {prior_request}건, "
            f"중복 의심 {duplicate_suspected}건, 기술 관련성 미달 {low_relevance}건, "
            f"광고성 {promotional}건, 추천 점수 미달 {below_score}건, "
            f"게시일 누락 {missing_date}건."
        )
    if not pool:
        return None, None, diagnostics
    _, _, _, item, details, _ = max(pool, key=lambda value: (value[0], value[1], -value[2]))
    return item, details, diagnostics


def _record_terminal_run(
    db: Session, *, run: ScheduledRun, status: str, now: datetime, error: str = "", summary: dict | None = None
) -> dict:
    run.status = status
    run.error_message = error[:120]
    run.result_summary = json.dumps(summary or {}, ensure_ascii=False, separators=(",", ":"))
    run.finished_at = now
    if status in {"SUCCEEDED", "FAILED", "LIMIT_REACHED", "SKIPPED_AUTH_REQUIRED", "SKIPPED_WORKER_OFFLINE"}:
        record_event(
            db,
            event_key=f"generation-run:{run.id}:{status}",
            kind="GENERATION_REQUEST_QUEUED" if status == "SUCCEEDED" else "GENERATION_STOPPED",
            severity="INFO" if status == "SUCCEEDED" else "ERROR",
            related_job_id=(summary or {}).get("job_id"),
            details=f"scheduled generation status={status}",
            now=now,
        )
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
    if config is None or config.automation_paused:
        db.rollback()
        return {"status": "PAUSED"}
    if not config.ai_generation_enabled or not config.ai_generation_support_confirmed:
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
                GenerationJob.status.in_(("HOST_CLI_RUNNING", "CORRECTION_RUNNING")),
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
            ScheduledRun.status == "SUCCEEDED",
        )
    ) or 0
    scheduled_limit = max(0, min(1, config.daily_scheduled_generation_limit))
    if scheduled_limit == 0:
        return _record_terminal_run(
            db, run=run, status="SKIPPED_SCHEDULED_LIMIT_DISABLED", now=current,
            error="Scheduled generation is disabled by its daily limit setting",
            summary={"used": scheduled_used, "limit": scheduled_limit},
        )
    if scheduled_used >= scheduled_limit:
        return _record_terminal_run(
            db, run=run, status="LIMIT_REACHED", now=current,
            error="Daily scheduled generation limit has been reached",
            summary={"used": scheduled_used, "limit": scheduled_limit},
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
    daily_limit = max(0, min(MAX_DAILY_CODEX_REQUESTS, config.daily_generation_limit))
    if used >= daily_limit:
        heartbeat.queue_state = "LIMIT_REACHED"
        heartbeat.checked_at = current
        heartbeat.state = "LIMIT_REACHED"
        return _record_terminal_run(
            db, run=run, status="LIMIT_REACHED", now=current,
            error="Daily Codex request limit has been reached",
            summary={"used": used, "limit": daily_limit},
        )

    item, details, diagnostics = select_recommended_source_with_diagnostics(
        db,
        now=current,
        max_age=timedelta(hours=max(72, min(720, config.source_max_age_hours))),
        minimum_score=max(0, min(100, config.minimum_recommendation_score)),
    )
    if item is None:
        return _record_terminal_run(
            db, run=run, status="SKIPPED_NO_CANDIDATE", now=current,
            error=diagnostics["reason"],
            summary={"selection_diagnostics": diagnostics},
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
            summary={
                "source_item_id": item.id,
                "job_id": job.id,
                "recommendation_score": details["recommendation_score"],
                "source_age_hours": details["source_age_hours"],
                "selection_window_hours": diagnostics["selected_window_hours"],
                "selection_diagnostics": diagnostics,
            },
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
