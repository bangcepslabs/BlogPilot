"""Process a single explicitly approved queue item; production polling stays host-side."""

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.records import GenerationJob, SchedulerConfig, WorkerHeartbeat
from app.services.ai.providers import CodexExecutionError
from app.services.research.generation import complete_generation_job
from app.services.worker_safety import (
    WorkerBlocked,
    claim_approved_codex_job,
    finish_codex_job,
    set_worker_status,
)


def process_approved_job_once(db: Session, provider) -> dict:
    config = db.get(SchedulerConfig, 1)
    if config is None or not config.queue_worker_enabled:
        heartbeat = db.get(WorkerHeartbeat, 1)
        if heartbeat is not None:
            heartbeat.queue_state = "PAUSED"
            db.commit()
        return {"status": "PAUSED"}
    if config.automation_paused:
        # Global pause is a reversible control, not a durable worker failure.
        # Do not overwrite AUTH_REQUIRED/LIMIT_REACHED/PAUSED safety states.
        return {"status": "GLOBAL_PAUSED"}
    if getattr(provider, "status", "") == "mock" and get_settings().app_env != "test":
        raise RuntimeError("Mock provider is restricted to tests")

    try:
        job = claim_approved_codex_job(db)
    except WorkerBlocked as exc:
        if exc.status_code == 409:
            return {"status": "BUSY"}
        if exc.status_code == 429:
            heartbeat = db.get(WorkerHeartbeat, 1)
            if heartbeat is not None:
                heartbeat.queue_state = "LIMIT_REACHED"
                db.commit()
            return {"status": "LIMIT_REACHED"}
        heartbeat = db.get(WorkerHeartbeat, 1)
        if heartbeat is not None and heartbeat.queue_state in {"LIMIT_REACHED", "PAUSED"}:
            return {"status": heartbeat.queue_state}
        return {"status": "BLOCKED"}
    if job is None:
        heartbeat = db.get(WorkerHeartbeat, 1)
        if heartbeat is not None:
            heartbeat.queue_state = "IDLE"
            db.commit()
        return {"status": "IDLE"}

    try:
        output = provider.generate(job.prompt)
        job, article = complete_generation_job(db, job.id, output)
        succeeded = job.status in {"REVIEW_PENDING", "SUCCEEDED"} and article is not None
        finish_codex_job(db, job, succeeded=succeeded)
        if not succeeded and job.status != "REVIEW_REQUIRED":
            job.status = "FAILED_NO_RETRY"
        db.commit()
        return {
            "status": job.status,
            "job_id": job.id,
            "article_id": article.id if article is not None else None,
        }
    except Exception as exc:  # noqa: BLE001 - a claimed request is terminal and never auto-retried
        db.rollback()
        job = db.get(GenerationJob, job.id)
        if job is not None and job.status == "HOST_CLI_RUNNING":
            job.status = "FAILED_NO_RETRY"
            job.error_message = "Queue worker failed; no automatic retry was attempted."
            finish_codex_job(db, job, succeeded=False)
        if isinstance(exc, CodexExecutionError) and exc.authentication_error:
            heartbeat = db.get(WorkerHeartbeat, 1)
            if heartbeat is not None:
                set_worker_status(
                    db,
                    available=True,
                    chatgpt_authenticated=False,
                    error_code="authentication",
                    queue_state="AUTH_REQUIRED",
                )
        elif isinstance(exc, CodexExecutionError) and exc.failure_kind == "usage_limit":
            heartbeat = db.get(WorkerHeartbeat, 1)
            if heartbeat is not None and get_settings().stop_on_rate_limit:
                heartbeat.queue_state = "LIMIT_REACHED"
        elif isinstance(exc, CodexExecutionError) and exc.failure_kind == "network":
            heartbeat = db.get(WorkerHeartbeat, 1)
            if heartbeat is not None:
                heartbeat.queue_state = "PAUSED"
        else:
            # Unknown CLI/provider failures may hide a quota response. Fail closed
            # and require an explicit admin acknowledgement before another request.
            heartbeat = db.get(WorkerHeartbeat, 1)
            if heartbeat is not None:
                heartbeat.queue_state = "PAUSED"
        db.commit()
        return {"status": "FAILED_NO_RETRY", "job_id": job.id if job is not None else None}
