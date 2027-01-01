"""One-shot, budgeted correction of a failed generated draft.

The claim marker is stored in the existing validation JSON so this path does not
require a migration. Claiming is atomic and a claimed request is never retried.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.models.article import Article, ArticleStatus
from app.models.records import (
    DailyAIUsage,
    GenerationJob,
    SchedulerConfig,
    SourceItem,
    ValidationResult,
    WorkerHeartbeat,
)
from app.services.article_history import record_article_history
from app.services.research.auto_approval import apply_automatic_approval
from app.services.research.content_checks import check_draft
from app.services.research.generation import (
    MAX_RESULT_BYTES,
    _parse_result,
    evidence_first_instructions,
)
from app.services.worker_safety import MAX_DAILY_CODEX_REQUESTS, local_usage_date, worker_is_ready


def _latest_validation(db: Session, article_id: int) -> ValidationResult | None:
    return db.scalar(
        select(ValidationResult)
        .where(ValidationResult.article_id == article_id)
        .order_by(ValidationResult.id.desc())
        .limit(1)
    )


def _find_article(db: Session, job_id: int) -> tuple[Article | None, ValidationResult | None]:
    rows = list(db.scalars(select(ValidationResult).order_by(ValidationResult.id.desc())))
    for validation in rows:
        try:
            details = json.loads(validation.details or "{}")
        except (TypeError, ValueError):
            continue
        if details.get("generation_job_id") == job_id:
            return db.get(Article, validation.article_id), validation
    return None, None


def _failure_reasons(details: dict) -> list[str]:
    values: list[str] = []
    for key in ("fact_issues", "quality_issues", "citation_issues", "unconfirmed_identifiers"):
        field = details.get(key, [])
        if isinstance(field, list):
            values.extend(str(item)[:500] for item in field if item)
    approval = details.get("automatic_approval")
    if isinstance(approval, dict):
        for key, passed in approval.get("checks", {}).items():
            if passed is False:
                values.append(f"automatic_approval_check_failed:{key}")
        values.extend(
            f"unmapped_article_statement:{str(statement)[:350]}"
            for statement in approval.get("unmapped_article_statements", [])[:20]
        )
    return list(dict.fromkeys(values))[:40]


def claim_single_correction(db: Session, job_id: int, *, now: datetime | None = None) -> dict | None:
    """Atomically reserve one correction request; return None when ineligible."""
    current = now or datetime.now(UTC)
    if current.tzinfo is None:
        current = current.replace(tzinfo=UTC)
    if db.get_bind().dialect.name == "sqlite":
        db.connection().exec_driver_sql("BEGIN IMMEDIATE")
    job = db.get(GenerationJob, job_id)
    article, validation = _find_article(db, job_id)
    config = db.get(SchedulerConfig, 1)
    heartbeat = db.get(WorkerHeartbeat, 1)
    if (
        job is None or article is None or validation is None
        or job.status != "REVIEW_PENDING"
        or article.status != ArticleStatus.REVIEW_PENDING
        or article.deleted_at is not None
        or config is None or config.automation_paused or not config.queue_worker_enabled
        or heartbeat is None or not worker_is_ready(db, now=current)
    ):
        db.rollback()
        return None
    active_job = db.scalar(
        select(GenerationJob.id).where(
            GenerationJob.id != job_id,
            GenerationJob.status.in_(("HOST_CLI_RUNNING", "CORRECTION_RUNNING")),
        ).limit(1)
    )
    if active_job is not None:
        db.rollback()
        return None
    try:
        details = json.loads(validation.details or "{}")
    except (TypeError, ValueError):
        db.rollback()
        return None
    prior_correction = details.get("automatic_correction")
    if isinstance(prior_correction, dict) and prior_correction.get("status") != "RELEASED_PRE_REQUEST":
        db.rollback()
        return None
    reasons = _failure_reasons(details)
    if not reasons:
        db.rollback()
        return None
    evidence_snapshot = {}
    try:
        evidence_snapshot = json.loads(job.evidence_snapshot or "{}")
    except (TypeError, ValueError):
        pass
    evidence = str(evidence_snapshot.get("page_excerpt", ""))
    if len(evidence.strip()) < 80:
        db.rollback()
        return None
    source = db.get(SourceItem, job.source_item_id) if job.source_item_id else None
    if source is None:
        db.rollback()
        return None
    try:
        old_output = json.loads(job.output or "{}")
    except (TypeError, ValueError):
        old_output = {}
    current_draft = {
        "title": article.title,
        "seo_description": article.meta_description,
        "category": article.category,
        "tags": article.tags,
        "body_markdown": article.body,
        "official_sources": [source.url],
    }
    # The old model-supplied claim list can be very verbose and is precisely
    # what failed. Give the correction call the complete manuscript and ask it
    # to rebuild claims, instead of duplicating the whole first response.
    if not current_draft["body_markdown"] and isinstance(old_output, dict):
        current_draft = {key: old_output.get(key) for key in current_draft}
    prompt = (
        "Correct the existing Korean technical article using only the supplied official page excerpt. "
        + evidence_first_instructions()
        + " "
        "This is the only permitted correction attempt. Address every listed failure without weakening "
        "any factual or quality criterion. Remove unsupported claims, stale feed-age claims, and values "
        "that do not exactly match the source. Preserve only facts whose source sentence supports the "
        "same subject, date, value, unit, polarity, scope, and condition. Return the entire corrected "
        "article in the original required JSON schema and include a fact_claims entry for every factual "
        "sentence and data row. Never invent evidence or claim human fact-checking. If a claim cannot be "
        "supported, omit it or state uncertainty.\n\n"
        "Return only a JSON object with title, seo_description, category, tags (5-10 unique strings), "
        "body_markdown, official_sources (exact URL), and fact_claims (array of {claim, body_sentence, "
        "claim_translation, source_sentence, source_quote}). Do not add schema keys.\n\n"
        f"FAILURE REASONS:\n{json.dumps(reasons, ensure_ascii=False)}\n\n"
        f"OFFICIAL EVIDENCE:\n{json.dumps({'official_url': source.url, 'page_title': evidence_snapshot.get('page_title'), 'page_excerpt': evidence[:9_000], 'published_at': evidence_snapshot.get('published_at')}, ensure_ascii=False)}\n\n"
        f"CURRENT DRAFT JSON:\n{json.dumps(current_draft, ensure_ascii=False)}"
    )
    if len(prompt) > 20_000:
        db.rollback()
        return None
    usage_date = local_usage_date(current)
    db.execute(
        sqlite_insert(DailyAIUsage)
        .values(usage_date=usage_date, reserved_count=0, updated_at=current)
        .on_conflict_do_nothing(index_elements=["usage_date"])
    )
    limit = max(0, min(MAX_DAILY_CODEX_REQUESTS, config.daily_generation_limit))
    reserved = db.execute(
        update(DailyAIUsage)
        .where(DailyAIUsage.usage_date == usage_date, DailyAIUsage.reserved_count < limit)
        .values(reserved_count=DailyAIUsage.reserved_count + 1, updated_at=current)
    )
    if reserved.rowcount != 1:
        heartbeat.queue_state = "LIMIT_REACHED"
        heartbeat.state = "LIMIT_REACHED"
        heartbeat.checked_at = current
        db.commit()
        return None
    details["automatic_correction"] = {
        "attempt": 1,
        "status": "CLAIMED",
        "claimed_at": current.isoformat(),
        "failure_reasons": reasons,
        "input_sha256": hashlib.sha256((article.title + "\n" + article.body).encode()).hexdigest(),
        "usage_date": usage_date,
    }
    validation.details = json.dumps(details, ensure_ascii=False)
    job.status = "CORRECTION_RUNNING"
    db.commit()
    return {"job_id": job.id, "prompt": prompt, "attempt": 1}


def fail_single_correction(db: Session, job_id: int, *, reason: str = "provider_failed") -> bool:
    job = db.get(GenerationJob, job_id)
    article, validation = _find_article(db, job_id)
    if job is None or article is None or validation is None or job.status != "CORRECTION_RUNNING":
        return False
    details = json.loads(validation.details or "{}")
    marker = details.get("automatic_correction")
    if not isinstance(marker, dict) or marker.get("status") != "CLAIMED":
        return False
    marker["status"] = "FAILED_REVIEW_PENDING"
    marker["failure"] = reason[:160]
    marker["finished_at"] = datetime.now(UTC).isoformat()
    validation.details = json.dumps(details, ensure_ascii=False)
    job.status = "REVIEW_PENDING"
    job.error_message = "The single automatic correction attempt failed; review is required."
    db.commit()
    return True


def complete_single_correction(db: Session, job_id: int, raw_output: str) -> tuple[GenerationJob, Article, bool]:
    job = db.get(GenerationJob, job_id)
    article, prior_validation = _find_article(db, job_id)
    if job is None or article is None or prior_validation is None or job.status != "CORRECTION_RUNNING":
        raise ValueError("No claimed automatic correction exists")
    old_details = json.loads(prior_validation.details or "{}")
    marker = old_details.get("automatic_correction")
    if not isinstance(marker, dict) or marker.get("status") != "CLAIMED":
        raise ValueError("Automatic correction was already consumed")
    snapshot = json.loads(job.evidence_snapshot or "{}")
    source = db.get(SourceItem, job.source_item_id) if job.source_item_id else None
    if source is None:
        fail_single_correction(db, job_id, reason="source_missing")
        raise ValueError("Official source is unavailable")
    try:
        draft = _parse_result(raw_output)
        excerpt = str(snapshot.get("page_excerpt", ""))
        errors = []
        if draft.official_sources != [source.url]:
            errors.append("Official source URL must exactly match the selected source")
        check = check_draft(db, draft, source, excerpt, exclude_article_id=article.id)
        errors.extend(check["fact_issues"])
        errors.extend(check["quality_issues"])
    except Exception as exc:
        fail_single_correction(db, job_id, reason=type(exc).__name__)
        raise ValueError("Corrected output failed schema or evidence checks") from exc

    record_article_history(db, article, "AUTO_CORRECTION_PREVIOUS_REVISION")
    article.title = draft.title
    article.body = draft.body_markdown
    article.meta_description = draft.seo_description
    article.category = draft.category
    article.tags = draft.tags
    article.status = ArticleStatus.REVIEW_PENDING
    article.approved_at = None
    article.fact_checked_at = None
    article.validation_status = "NEEDS_REVIEW" if errors else "AUTOMATED_CHECKS_PASSED"
    record_article_history(db, article, "AUTO_CORRECTION_APPLIED")
    corrected_details = {
        **check,
        "fact_claims": [claim.model_dump() for claim in draft.fact_claims],
        "generation_job_id": job.id,
        "source_url": source.url,
        "source_excerpt": excerpt[:8000],
        "citation_issues": errors,
        "correction_parent_validation_id": prior_validation.id,
        "automatic_correction": {**marker, "status": "COMPLETED_RECHECKED", "finished_at": datetime.now(UTC).isoformat()},
    }
    validation = ValidationResult(
        article_id=article.id,
        result=article.validation_status,
        details=json.dumps(corrected_details, ensure_ascii=False),
    )
    db.add(validation)
    job.output = raw_output[:MAX_RESULT_BYTES]
    job.status = "REVIEW_PENDING"
    job.error_message = "\n".join(errors)
    approved = apply_automatic_approval(db, article)
    if approved:
        job.status = "SUCCEEDED"
        config = db.get(SchedulerConfig, 1)
        if config is not None and not config.automation_paused:
            from app.services.publishing import (
                prepare_manual_publication,
                queue_direct_editor_entry,
            )
            from app.services.publishing.automatic import automatic_publication_available

            try:
                if automatic_publication_available(config):
                    prepare_manual_publication(db, article)
                    details = json.loads(validation.details)
                    details["publisher_queue"] = {
                        "status": "WAITING_FOR_PUBLICATION_SCHEDULE",
                        "mode": config.publication_mode,
                    }
                    validation.details = json.dumps(details, ensure_ascii=False)
                elif config.publisher_auto_queue_enabled:
                    prepare_manual_publication(db, article)
                    queue_direct_editor_entry(db, article)
                    details = json.loads(validation.details)
                    details["publisher_queue"] = {"status": "QUEUED_FOR_ATTENDED_EDITOR_INPUT"}
                    validation.details = json.dumps(details, ensure_ascii=False)
            except ValueError as exc:
                details = json.loads(validation.details)
                details["publisher_queue"] = {"status": "BLOCKED", "reason": str(exc)[:300]}
                validation.details = json.dumps(details, ensure_ascii=False)
    db.commit()
    db.refresh(article)
    db.refresh(job)
    return job, article, approved
