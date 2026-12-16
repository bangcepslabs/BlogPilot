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
    db.commit()
    db.refresh(heartbeat)
    return heartbeat


def worker_is_ready(db: Session, *, now: datetime | None = None) -> bool:
    heartbeat = db.get(WorkerHeartbeat, 1)
    if heartbeat is None or heartbeat.ai_paused:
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
    if not worker_is_ready(db, now=now):
        heartbeat = db.get(WorkerHeartbeat, 1)
        status_code = 423 if heartbeat and heartbeat.ai_paused else 503
        db.rollback()
        raise WorkerBlocked("Codex worker is unavailable or AI is paused", status_code)

    if db.scalar(select(GenerationJob.id).where(GenerationJob.status == "HOST_CLI_RUNNING")):
        db.rollback()
        raise WorkerBlocked("A generation job is already running", 409)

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
            raise LookupError("Generation job not found")
        if job.status != "AWAITING_HOST_CLI":
            db.rollback()
            raise WorkerBlocked("Generation job is no longer awaiting the host CLI", 409)
    if job is None:
        db.rollback()
        return None
    if approved_only and not job.approved_for_queue:
        db.rollback()
        raise WorkerBlocked("Generation job was not approved for automatic queue processing", 409)
    if job.source_item_id is None or source_has_codex_reservation(db, job.source_item_id):
        db.rollback()
        raise WorkerBlocked("This source already has a Codex request reservation", 409)

    usage_date = local_usage_date(now)
    db.execute(
        sqlite_insert(DailyAIUsage)
        .values(usage_date=usage_date, reserved_count=0, updated_at=now or datetime.now(UTC))
        .on_conflict_do_nothing(index_elements=["usage_date"])
    )
    budget = db.execute(
        update(DailyAIUsage)
        .where(
            DailyAIUsage.usage_date == usage_date,
            DailyAIUsage.reserved_count < MAX_DAILY_CODEX_REQUESTS,
        )
        .values(reserved_count=DailyAIUsage.reserved_count + 1, updated_at=now or datetime.now(UTC))
    )
    if budget.rowcount != 1:
        db.rollback()
        raise WorkerBlocked("Daily Codex request limit reached", 429)

    running_job = exists(
        select(GenerationJob.id).where(GenerationJob.status == "HOST_CLI_RUNNING")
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
        raise WorkerBlocked("Generation job could not be claimed", 409)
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
        raise WorkerBlocked("Only a queued generation request can be approved", 409)
    job.approved_for_queue = True
    job.approved_for_queue_at = datetime.now(UTC)


def claim_approved_codex_job(db: Session, *, now: datetime | None = None) -> GenerationJob | None:
    config = db.get(SchedulerConfig, 1)
    if config is None or not config.queue_worker_enabled:
        return None
    return claim_codex_job(db, now=now, approved_only=True)


def recover_interrupted_generation_jobs(db: Session) -> int:
    jobs = list(
        db.scalars(
            select(GenerationJob).where(GenerationJob.status == "HOST_CLI_RUNNING")
        )
    )
    for job in jobs:
        job.status = "FAILED_NO_RETRY"
        job.error_message = "Interrupted during restart; result is uncertain. No automatic retry was attempted."
        finish_codex_job(db, job, succeeded=False)
    if jobs:
        db.commit()
    return len(jobs)
