import json
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import exists, select, update
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.models.records import (
    AIRequestReservation,
    DailyAIUsage,
    GenerationJob,
    SchedulerConfig,
    ValidationResult,
    WorkerHeartbeat,
)

KST = ZoneInfo("Asia/Seoul")
MAX_DAILY_CODEX_REQUESTS = 2
WORKER_STATUS_MAX_AGE_SECONDS = 300


class WorkerBlocked(RuntimeError):
    def __init__(self, message: str, status_code: int):
        super().__init__(message)
        self.status_code = status_code


def local_usage_date(now: datetime | None = None) -> str:
    moment = now or datetime.now(UTC)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.astimezone(KST).date().isoformat()


def set_worker_status(
    db: Session,
    *,
    available: bool,
    chatgpt_authenticated: bool,
    error_code: str = "none",
    queue_state: str | None = None,
    now: datetime | None = None,
) -> WorkerHeartbeat:
    checked_at = now or datetime.now(UTC)
    heartbeat = db.get(WorkerHeartbeat, 1)
    previous_queue_state = heartbeat.queue_state if heartbeat is not None else "STOPPED"
    previous_auth_paused = heartbeat.ai_paused if heartbeat is not None else False
    if heartbeat is None:
        heartbeat = WorkerHeartbeat(id=1)
        db.add(heartbeat)
    auth_failed = error_code == "authentication" or (available and not chatgpt_authenticated)
    heartbeat.available = available
    heartbeat.chatgpt_authenticated = chatgpt_authenticated
    heartbeat.ai_paused = auth_failed
    heartbeat.state = "AUTH_REQUIRED" if auth_failed else "CLI_UNAVAILABLE" if not available else "ONLINE"
    if queue_state is not None:
        heartbeat.queue_state = queue_state
    elif auth_failed:
        heartbeat.queue_state = "AUTH_REQUIRED"
    elif not available:
        heartbeat.queue_state = "STOPPED"
    elif heartbeat.queue_state in {"STOPPED", "AUTH_REQUIRED"}:
        heartbeat.queue_state = "IDLE"
    heartbeat.checked_at = checked_at
    now_auth_required = heartbeat.queue_state == "AUTH_REQUIRED" or heartbeat.ai_paused
    if now_auth_required and (previous_queue_state != "AUTH_REQUIRED" or not previous_auth_paused):
        from app.services.operational_events import record_event

        record_event(
            db,
            event_key=f"codex-auth-required:{local_usage_date(checked_at)}",
            kind="CODEX_AUTH_REQUIRED",
            severity="ERROR",
            details="Codex worker requires attended authentication",
            now=checked_at,
        )
    elif not now_auth_required and (previous_queue_state == "AUTH_REQUIRED" or previous_auth_paused):
        from app.services.operational_events import record_event

        record_event(
            db,
            event_key=f"codex-auth-recovered:{local_usage_date(checked_at)}",
            kind="CODEX_AUTH_RECOVERED",
            severity="INFO",
            details="Codex worker authentication is available again",
            now=checked_at,
        )
    db.commit()
    db.refresh(heartbeat)
    return heartbeat


def worker_is_ready(db: Session, *, now: datetime | None = None) -> bool:
    heartbeat = db.get(WorkerHeartbeat, 1)
    if heartbeat is None or heartbeat.ai_paused:
        return False
    if heartbeat.queue_state in {"PAUSED", "AUTH_REQUIRED", "LIMIT_REACHED"}:
        return False
    if not heartbeat.available or not heartbeat.chatgpt_authenticated or heartbeat.checked_at is None:
        return False
    current = now or datetime.now(UTC)
    checked_at = heartbeat.checked_at
    if checked_at.tzinfo is None:
        checked_at = checked_at.replace(tzinfo=UTC)
    return (current - checked_at).total_seconds() <= WORKER_STATUS_MAX_AGE_SECONDS


def source_has_codex_reservation(db: Session, source_item_id: int) -> bool:
    return db.scalar(
        select(AIRequestReservation.id).where(
            AIRequestReservation.source_item_id == source_item_id
        )
    ) is not None


def claim_codex_job(
    db: Session,
    job_id: int | None = None,
    *,
    now: datetime | None = None,
    approved_only: bool = False,
) -> GenerationJob | None:
    if db.get_bind().dialect.name == "sqlite":
        # Acquire the SQLite write lock before checking the running-job invariant.
        db.connection().exec_driver_sql("BEGIN IMMEDIATE")
    config = db.get(SchedulerConfig, 1)
    if approved_only and (config is None or not config.queue_worker_enabled):
        db.rollback()
        return None
    if config is not None and config.automation_paused:
        db.rollback()
        raise WorkerBlocked("자동화가 관리자에 의해 일시 중지되었습니다.", 423)
    if not worker_is_ready(db, now=now):
        heartbeat = db.get(WorkerHeartbeat, 1)
        status_code = 429 if heartbeat and heartbeat.queue_state == "LIMIT_REACHED" else (
            423 if heartbeat and (heartbeat.ai_paused or heartbeat.queue_state == "PAUSED") else 503
        )
        db.rollback()
        raise WorkerBlocked("Codex worker가 연결되지 않았거나 AI 처리가 중지됐다.", status_code)

    if db.scalar(select(GenerationJob.id).where(
        GenerationJob.status.in_(("HOST_CLI_RUNNING", "CORRECTION_RUNNING"))
    )):
        db.rollback()
        raise WorkerBlocked("이미 다른 생성 요청이 실행 중이다.", 409)

    if job_id is None:
        query = select(GenerationJob).where(GenerationJob.status == "AWAITING_HOST_CLI")
        if approved_only:
            query = query.where(GenerationJob.approved_for_queue.is_(True))
        job = db.scalar(
            query
            .order_by(GenerationJob.created_at, GenerationJob.id)
            .limit(1)
        )
    else:
        job = db.get(GenerationJob, job_id)
        if job is None:
            db.rollback()
            raise LookupError("생성 요청을 찾을 수 없다.")
        if job.status != "AWAITING_HOST_CLI":
            db.rollback()
            raise WorkerBlocked("생성 요청이 호스트 Codex 실행 대기 상태가 아니다.", 409)
    if job is None:
        db.rollback()
        return None
    if approved_only and not job.approved_for_queue:
        db.rollback()
        raise WorkerBlocked("생성 요청을 대기열 처리하도록 승인하지 않았다.", 409)
    if job.source_item_id is None or source_has_codex_reservation(db, job.source_item_id):
        db.rollback()
        raise WorkerBlocked("이 소재에 Codex 요청을 이미 등록했다.", 409)

    usage_date = local_usage_date(now)
    db.execute(
        sqlite_insert(DailyAIUsage)
        .values(usage_date=usage_date, reserved_count=0, updated_at=now or datetime.now(UTC))
        .on_conflict_do_nothing(index_elements=["usage_date"])
    )
    config = db.get(SchedulerConfig, 1)
    configured_limit = config.daily_generation_limit if config is not None else MAX_DAILY_CODEX_REQUESTS
    daily_limit = max(0, min(MAX_DAILY_CODEX_REQUESTS, configured_limit))
    budget = db.execute(
        update(DailyAIUsage)
        .where(
            DailyAIUsage.usage_date == usage_date,
            DailyAIUsage.reserved_count < daily_limit,
        )
        .values(reserved_count=DailyAIUsage.reserved_count + 1, updated_at=now or datetime.now(UTC))
    )
    if budget.rowcount != 1:
        heartbeat = db.get(WorkerHeartbeat, 1)
        if heartbeat is None:
            heartbeat = WorkerHeartbeat(id=1)
            db.add(heartbeat)
        heartbeat.queue_state = "LIMIT_REACHED"
        heartbeat.checked_at = now or datetime.now(UTC)
        heartbeat.state = "LIMIT_REACHED"
        from app.services.operational_events import record_event

        usage_day = local_usage_date(now)
        record_event(
            db,
            event_key=f"codex-limit-reached:{usage_day}",
            kind="CODEX_USAGE_LIMIT_REACHED",
            severity="ERROR",
            details=f"Daily request limit {daily_limit} reached",
            now=now,
        )
        db.commit()
        raise WorkerBlocked("Codex daily request limit reached", 429)
    running_job = exists(
        select(GenerationJob.id).where(
            GenerationJob.status.in_(("HOST_CLI_RUNNING", "CORRECTION_RUNNING"))
        )
    )
    claimed = db.execute(
        update(GenerationJob)
        .where(
            GenerationJob.id == job.id,
            GenerationJob.status == "AWAITING_HOST_CLI",
            ~running_job,
        )
        .values(status="HOST_CLI_RUNNING")
    )
    if claimed.rowcount != 1:
        db.rollback()
        raise WorkerBlocked("생성 요청을 작업 대기열에서 가져오지 못했다.", 409)
    db.add(
        AIRequestReservation(
            generation_job_id=job.id,
            source_item_id=job.source_item_id,
            usage_date=usage_date,
            status="RESERVED",
            reserved_at=now or datetime.now(UTC),
        )
    )
    heartbeat = db.get(WorkerHeartbeat, 1)
    if heartbeat is not None:
        heartbeat.queue_state = "WORKING"
    db.commit()
    db.refresh(job)
    return job


def finish_codex_job(db: Session, job: GenerationJob, *, succeeded: bool) -> None:
    reservation = db.scalar(
        select(AIRequestReservation).where(
            AIRequestReservation.generation_job_id == job.id
        )
    )
    if reservation is not None:
        reservation.status = "COMPLETED" if succeeded else "FAILED_NO_RETRY"
        reservation.finished_at = datetime.now(UTC)
    heartbeat = db.get(WorkerHeartbeat, 1)
    if heartbeat is not None and heartbeat.queue_state == "WORKING":
        heartbeat.queue_state = "IDLE"


def approve_generation_job_for_queue(db: Session, job: GenerationJob) -> None:
    if job.status != "AWAITING_HOST_CLI":
        raise WorkerBlocked("대기 중인 생성 요청만 승인할 수 있다.", 409)
    job.approved_for_queue = True
    job.approved_for_queue_at = datetime.now(UTC)


def claim_approved_codex_job(db: Session, *, now: datetime | None = None) -> GenerationJob | None:
    return claim_codex_job(db, now=now, approved_only=True)


def acknowledge_worker_stop(db: Session, *, now: datetime | None = None) -> WorkerHeartbeat:
    """Clear a durable limit/unknown-error stop only after an attended admin acknowledgement."""
    heartbeat = db.get(WorkerHeartbeat, 1)
    if heartbeat is None:
        raise WorkerBlocked("Codex Worker 상태가 아직 등록되지 않았습니다.", 409)
    if heartbeat.queue_state not in {"LIMIT_REACHED", "PAUSED"}:
        raise WorkerBlocked("관리자 확인이 필요한 중지 상태가 아닙니다.", 409)
    if not heartbeat.available or not heartbeat.chatgpt_authenticated or heartbeat.ai_paused:
        raise WorkerBlocked("Worker 연결과 ChatGPT 인증을 먼저 확인해야 합니다.", 409)
    heartbeat.queue_state = "IDLE"
    heartbeat.checked_at = now or datetime.now(UTC)
    db.commit()
    db.refresh(heartbeat)
    return heartbeat


def recover_interrupted_generation_jobs(db: Session) -> int:
    jobs = list(
        db.scalars(
            select(GenerationJob).where(
                GenerationJob.status.in_(("HOST_CLI_RUNNING", "CORRECTION_RUNNING"))
            )
        )
    )
    for job in jobs:
        was_correction = job.status == "CORRECTION_RUNNING"
        job.status = "FAILED_NO_RETRY"
        job.error_message = "재시작 중 요청이 중단됐다. 결과가 불확실해 자동 재시도하지 않았다."
        finish_codex_job(db, job, succeeded=False)
        if was_correction:
            validations = list(db.scalars(select(ValidationResult).order_by(ValidationResult.id.desc())))
            for validation in validations:
                try:
                    details = json.loads(validation.details or "{}")
                except (TypeError, ValueError):
                    continue
                marker = details.get("automatic_correction")
                if details.get("generation_job_id") == job.id and isinstance(marker, dict):
                    if marker.get("status") == "CLAIMED":
                        marker["status"] = "INTERRUPTED_NO_RETRY"
                        validation.details = json.dumps(details, ensure_ascii=False)
                    break
    if jobs:
        # The provider may have completed remotely before the local process died.
        # Do not permit a different request until an administrator reviews the stop.
        heartbeat = db.get(WorkerHeartbeat, 1)
        if heartbeat is not None:
            heartbeat.queue_state = "PAUSED"
        db.commit()
    return len(jobs)
