from __future__ import annotations

import html
import json
from datetime import UTC, datetime
from typing import Annotated
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import httpx
from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_db
from app.models.article import Article, ArticleStatus
from app.models.records import (
    ArticleRevision,
    ArticleSource,
    DailyAIUsage,
    FeedSource,
    GenerationJob,
    OperationalEvent,
    PublicationLog,
    ScheduledRun,
    SchedulerConfig,
    TistoryPublisherHeartbeat,
    ValidationResult,
    WorkerHeartbeat,
)
from app.schemas.admin import ArticlePreviewRequest, ArticleUpdate
from app.schemas.operations import (
    PipelineControlUpdate,
    ReleaseApprovalRequest,
    SchedulerUpdate,
    WorkerControlUpdate,
    WorkerStatusUpdate,
)
from app.security import (
    clear_login_failures,
    login_allowed,
    record_login_failure,
    verify_password,
)
from app.services.article_history import record_article_history
from app.services.discord_notifications import webhook_configured
from app.services.markdown_export import markdown_to_safe_html
from app.services.operational_events import record_event
from app.services.publishing import (
    ATTENDED_CLAIMED_MARKER,
    ATTENDED_QUEUE_MARKER,
    AUTOMATIC_QUEUE_PREFIX,
    ManualPublisher,
    PublicationBlocked,
    PublicationStatus,
    mark_fact_checked,
    mark_publication_uncertain,
    prepare_manual_publication,
    published_title_duplicates,
    queue_direct_editor_entry,
    record_publication_result,
    safe_citations_html,
)
from app.services.publishing.verification import verify_publication
from app.services.release_updates import ReleaseCheckError, check_latest_release
from app.services.research.auto_approval import apply_automatic_approval, has_automatic_approval
from app.services.research.revalidation import manuscript_hash, revalidate_edited_article
from app.services.scheduler import ensure_scheduler_config, next_collection_time
from app.services.worker_safety import (
    WORKER_STATUS_MAX_AGE_SECONDS,
    WorkerBlocked,
    approve_generation_job_for_queue,
    claim_approved_codex_job,
    claim_codex_job,
    finish_codex_job,
    local_usage_date,
    set_worker_status,
)
from app.version import APP_VERSION

router = APIRouter()


def _history(db: Session, article: Article, action: str) -> None:
    record_article_history(db, article, action)


def _publication_submit_in_flight(db: Session) -> bool:
    return db.scalar(select(PublicationLog.id).where(
        PublicationLog.outcome == PublicationStatus.PUBLISHING.value,
        PublicationLog.details.like("AUTO_PUBLICATION_SUBMIT_INTENT:%"),
    ).limit(1)) is not None


def _get_article(db: Session, article_id: int, *, include_deleted: bool = False) -> Article:
    article = db.get(Article, article_id)
    if article is None or (article.deleted_at and not include_deleted):
        raise HTTPException(status_code=404, detail="게시글을 찾을 수 없다.")
    return article


def _auto_queue_approved_article(db: Session, article: Article) -> bool:
    config = ensure_scheduler_config(db)
    if config.automation_paused or not config.publisher_auto_queue_enabled:
        return False
    if article.status != ArticleStatus.APPROVED or (
        article.fact_checked_at is None and not has_automatic_approval(db, article)
    ):
        return False
    if article.validation_status in {"NEEDS_REVIEW", "SOURCE_UNAVAILABLE", "VALIDATION_FAILED"}:
        return False
    if article.deleted_at is not None or article.publication_status != PublicationStatus.NOT_PUBLISHED.value:
        return False
    queue_direct_editor_entry(db, article)
    return True


def _scheduler_data(request: Request, db: Session) -> dict:
    config = ensure_scheduler_config(db)
    scheduler = getattr(request.app.state, "collection_scheduler", None)
    runs = list(
        db.scalars(
            select(ScheduledRun)
            .where(ScheduledRun.task_kind.in_(["collection", "generation"]))
            .order_by(ScheduledRun.started_at.desc())
            .limit(10)
        )
    )
    collection_history = list(
        db.scalars(
            select(ScheduledRun)
            .where(ScheduledRun.task_kind == "collection")
            .order_by(ScheduledRun.started_at.desc())
            .limit(100)
        )
    )
    latest_feed_results: dict[str, dict] = {}
    for collection_run in collection_history:
        try:
            summary = json.loads(collection_run.result_summary or "{}")
        except (TypeError, ValueError):
            summary = {}
        rows = summary.get("source_results", []) if isinstance(summary, dict) else []
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            name = str(row.get("name", ""))
            if name and name not in latest_feed_results:
                latest_feed_results[name] = {
                    **row,
                    "run_status": collection_run.status,
                    "finished_at": collection_run.finished_at,
                }
    current_job = db.scalar(
        select(GenerationJob)
        .where(GenerationJob.status == "HOST_CLI_RUNNING")
        .order_by(GenerationJob.created_at)
        .limit(1)
    )
    now = datetime.now(UTC)
    heartbeat = db.get(WorkerHeartbeat, 1)
    worker_status = "OFFLINE"
    if heartbeat and heartbeat.checked_at:
        checked_at = heartbeat.checked_at.replace(tzinfo=UTC) if heartbeat.checked_at.tzinfo is None else heartbeat.checked_at
        if (now - checked_at).total_seconds() <= WORKER_STATUS_MAX_AGE_SECONDS:
            if heartbeat.ai_paused or heartbeat.queue_state == "AUTH_REQUIRED":
                worker_status = "AUTH_REQUIRED"
            elif heartbeat.queue_state == "LIMIT_REACHED":
                worker_status = "LIMIT_REACHED"
            elif heartbeat.queue_state == "PAUSED":
                worker_status = "PAUSED"
            else:
                worker_status = heartbeat.state
    usage = db.get(DailyAIUsage, local_usage_date(now))
    def kst_iso(value: datetime | None) -> str | None:
        if value is None:
            return None
        moment = value.replace(tzinfo=UTC) if value.tzinfo is None else value
        return moment.astimezone(ZoneInfo("Asia/Seoul")).isoformat()

    publisher_heartbeat = db.get(TistoryPublisherHeartbeat, 1)
    publisher_status = "OFFLINE"
    publisher_last_seen_at = None
    if publisher_heartbeat is not None:
        publisher_last_seen_at = kst_iso(publisher_heartbeat.checked_at)
        checked = publisher_heartbeat.checked_at
        checked = checked.replace(tzinfo=UTC) if checked.tzinfo is None else checked
        if (now - checked).total_seconds() <= 180:
            publisher_status = "PAUSED" if publisher_heartbeat.paused else publisher_heartbeat.state
    last_backup_success = db.scalar(
        select(OperationalEvent)
        .where(OperationalEvent.kind == "BACKUP_SUCCEEDED")
        .order_by(OperationalEvent.occurred_at.desc())
        .limit(1)
    )
    last_backup_failure = db.scalar(
        select(OperationalEvent)
        .where(OperationalEvent.kind == "BACKUP_FAILED")
        .order_by(OperationalEvent.occurred_at.desc())
        .limit(1)
    )
    recent_generation_jobs = list(
        db.scalars(
            select(GenerationJob)
            .order_by(GenerationJob.created_at.desc())
            .limit(15)
        )
    )
    scheduler_running = bool(scheduler and scheduler.running)
    from app.services.publishing.automatic import automatic_publication_available

    automatic_publication_enabled = automatic_publication_available(config)
    next_run = next_collection_time(
        list(config.collection_times),
        now=now,
        enabled=scheduler_running and config.collection_enabled,
    )
    next_generation_run = next_collection_time(
        list(config.ai_generation_times), now=now,
        enabled=(
            scheduler_running
            and config.ai_generation_enabled
            and config.ai_generation_support_confirmed
        ),
    )
    next_publication_run = next_collection_time(
        list(config.publication_times),
        now=now,
        enabled=scheduler_running and automatic_publication_enabled,
    )
    recent_runs = []
    for run in runs:
        try:
            summary = json.loads(run.result_summary or "{}")
        except (TypeError, ValueError):
            summary = {}
        if not isinstance(summary, dict):
            summary = {}
        recent_runs.append({
            "status": run.status,
            "task_kind": run.task_kind,
            "scheduled_for": kst_iso(run.scheduled_for),
            "finished_at": kst_iso(run.finished_at),
            "result_summary": run.result_summary,
            "source_results": summary.get("source_results", []),
            "selection_diagnostics": summary.get("selection_diagnostics"),
            "error": run.error_message,
        })
    feed_collection_status = []
    for feed in db.scalars(select(FeedSource).order_by(FeedSource.name)):
        latest = latest_feed_results.get(feed.name, {})
        feed_collection_status.append({
            "name": feed.name,
            "url": feed.url,
            "category": feed.category,
            "enabled": feed.enabled,
            "last_checked_at": kst_iso(feed.last_checked_at),
            "last_error": feed.last_error,
            "latest_status": latest.get("status", "NO_HISTORY"),
            "latest_added": int(latest.get("added", 0)),
            "latest_duplicates": int(latest.get("duplicates", 0)),
            "latest_invalid_entries": int(latest.get("invalid_entries", 0)),
            "latest_error": latest.get("error", ""),
            "latest_run_finished_at": kst_iso(latest.get("finished_at")),
        })

    return {
        "collection_enabled": config.collection_enabled,
        "collection_times": list(config.collection_times),
        "timezone": "Asia/Seoul",
        "app_version": APP_VERSION,
        "scheduler_running": scheduler_running,
        "scheduler_state": "RUNNING" if scheduler_running else "STOPPED",
        "next_collection_at": next_run.isoformat() if next_run else None,
        "collection_schedule_state": (
            "SCHEDULED" if scheduler_running and config.collection_enabled
            else "CONFIGURED_SCHEDULER_STOPPED" if config.collection_enabled
            else "DISABLED"
        ),
        "ai_generation_enabled": config.ai_generation_enabled and config.ai_generation_support_confirmed,
        "ai_generation_times": list(config.ai_generation_times),
        "ai_generation_support_confirmed": config.ai_generation_support_confirmed,
        "next_generation_at": next_generation_run.isoformat() if next_generation_run else None,
        "automatic_publication_configured": config.automatic_publication_enabled,
        "automatic_publication_enabled": automatic_publication_enabled,
        "publication_mode": config.publication_mode,
        "publication_times": list(config.publication_times),
        "publication_schedule_state": (
            "SCHEDULED" if scheduler_running and automatic_publication_enabled
            else "CONFIGURED_SCHEDULER_STOPPED" if automatic_publication_enabled
            else "HOST_GATE_DISABLED" if config.automatic_publication_enabled and config.publication_mode != "MANUAL"
            else "DISABLED"
        ),
        "next_publication_at": next_publication_run.isoformat() if next_publication_run else None,
        "generation_schedule_state": (
            "SCHEDULED" if (
                scheduler_running
                and config.ai_generation_enabled
                and config.ai_generation_support_confirmed
            )
            else "CONFIGURED_SCHEDULER_STOPPED" if (
                config.ai_generation_enabled and config.ai_generation_support_confirmed
            )
            else "DISABLED"
        ),
        "ai_generation_reason": (
            "예약 생성은 명시 설정과 별도 대기열 활성화가 모두 필요하다"
            if config.ai_generation_support_confirmed
            else "계정의 무인 사용 범위와 과금 조건 확인 전에는 예약 생성이 비활성화된다"
        ),
        "current_job": (
            {"id": current_job.id, "status": current_job.status} if current_job else None
        ),
        "queue_worker_enabled": config.queue_worker_enabled,
        "worker_queue_state": heartbeat.queue_state if heartbeat else "OFFLINE",
        "publisher_auto_queue_enabled": config.publisher_auto_queue_enabled,
        "automatic_approval_enabled": config.automatic_approval_enabled,
        "discord_notifications_enabled": config.discord_notifications_enabled,
        "discord_webhook_configured": webhook_configured(get_settings().discord_webhook_url),
        "minimum_recommendation_score": config.minimum_recommendation_score,
        "source_max_age_hours": config.source_max_age_hours,
        "automation_paused": config.automation_paused,
        "worker_status": worker_status,
        "worker_last_seen_at": kst_iso(heartbeat.checked_at) if heartbeat else None,
        "publisher_status": publisher_status,
        "publisher_last_seen_at": publisher_last_seen_at,
        "publisher_pending_jobs": db.scalar(
            select(func.count(Article.id)).where(
                Article.publication_status == PublicationStatus.PUBLISHING.value,
                Article.deleted_at.is_(None),
            )
        ) or 0,
        "publisher_uncertain_jobs": db.scalar(
            select(func.count(Article.id)).where(
                Article.publication_status == PublicationStatus.PUBLISH_UNCERTAIN.value,
                Article.deleted_at.is_(None),
            )
        ) or 0,
        "backup_last_success_at": kst_iso(last_backup_success.occurred_at) if last_backup_success else None,
        "backup_last_failure_at": kst_iso(last_backup_failure.occurred_at) if last_backup_failure else None,
        "today_generation_count": usage.reserved_count if usage else 0,
        "daily_generation_limit": min(2, config.daily_generation_limit),
        "daily_scheduled_generation_limit": min(1, config.daily_scheduled_generation_limit),
        "daily_publication_limit": min(3, config.daily_publication_limit),
        "queued_generation_jobs": [
            {
                "id": job.id,
                "status": job.status,
                "approved_for_queue": job.approved_for_queue,
                "created_at": kst_iso(job.created_at),
            }
            for job in recent_generation_jobs
        ],
        "recent_runs": recent_runs,
        "feed_collection_status": feed_collection_status,
    }


def _safe_citations_html(citations: list[str], *, existing_html: str = "") -> str:
    return safe_citations_html(citations, existing_html=existing_html)


def _article_html(title: str, description: str, body: str, citations: list[str]) -> str:
    head = f"<h1>{html.escape(title)}</h1>\n<p>{html.escape(description)}</p>\n"
    safe = (
        "<!doctype html><html lang=\"ko\"><head><meta charset=\"utf-8\"><title>"
        + html.escape(title)
        + "</title><meta name=\"description\" content=\""
        + html.escape(description, quote=True)
        + "\"></head><body>"
        + head + body + _safe_citations_html(citations, existing_html=body) + "</body></html>"
    )
    return safe


def _preview_html(markdown: str, citations: list[str]) -> str:
    body = markdown_to_safe_html(markdown)
    return body + _safe_citations_html(citations, existing_html=body)


@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    configured = bool(get_settings().admin_password_hash and len(get_settings().app_session_secret) >= 32)
    return request.app.state.templates.TemplateResponse(
        request=request,
        name="login.html",
        context={"csrf_token": request.state.csrf_token, "configured": configured},
    )


@router.post("/login")
def login_submit(
    request: Request,
    password: Annotated[str, Form(max_length=256)],
):
    cfg = get_settings()
    if not cfg.admin_password_hash or len(cfg.app_session_secret) < 32:
        raise HTTPException(status_code=503, detail="관리자 인증 정보를 설정해야 한다.")
    remote = request.client.host if request.client else "unknown"
    if not login_allowed(remote):
        raise HTTPException(status_code=429, detail="로그인 실패 횟수 제한에 도달했다. 잠시 후 다시 시도한다.")
    if not verify_password(password, cfg.admin_password_hash):
        record_login_failure(remote)
        return RedirectResponse("/login?error=invalid", status_code=303)
    clear_login_failures(remote)
    request.state.session = {"admin": True, "csrf": request.state.csrf_token}
    response = RedirectResponse("/", status_code=303)
    return response


@router.post("/logout")
def logout(request: Request):
    request.state.session = {"csrf": request.state.csrf_token}
    response = RedirectResponse("/login", status_code=303)
    response.delete_cookie("blogpilot_session", path="/")
    return response


@router.get("/articles", response_class=HTMLResponse)
def article_admin_list(
    request: Request,
    q: str = "",
    status: str = "",
    trash: bool = False,
    db: Session = Depends(get_db),  # noqa: B008
):
    query = select(Article)
    query = query.where(Article.deleted_at.is_not(None) if trash else Article.deleted_at.is_(None))
    if status in {item.value for item in ArticleStatus}:
        query = query.where(Article.status == ArticleStatus(status))
    if q.strip():
        query = query.where(or_(Article.title.ilike(f"%{q.strip()}%"), Article.body.ilike(f"%{q.strip()}%")))
    articles = list(db.scalars(query.order_by(Article.updated_at.desc()).limit(200)))
    return request.app.state.templates.TemplateResponse(
        request=request, name="articles.html",
        context={"articles": articles, "q": q, "status_filter": status, "trash": trash,
                 "csrf_token": request.state.csrf_token},
    )


@router.get("/articles/{article_id}/edit", response_class=HTMLResponse)
def article_edit_page(request: Request, article_id: int, db: Session = Depends(get_db)):  # noqa: B008
    article = _get_article(db, article_id)
    sources = list(db.scalars(select(ArticleSource).where(ArticleSource.article_id == article.id)))
    history = list(db.scalars(select(ArticleRevision).where(ArticleRevision.article_id == article.id).order_by(ArticleRevision.created_at.desc()).limit(20)))
    publication_history = list(db.scalars(
        select(PublicationLog).where(PublicationLog.article_id == article.id)
        .order_by(PublicationLog.created_at.desc(), PublicationLog.id.desc()).limit(20)
    ))
    validation_rows = list(db.scalars(
        select(ValidationResult).where(ValidationResult.article_id == article.id)
        .order_by(ValidationResult.id.desc()).limit(5)
    ))
    validation_reports = []
    for row in validation_rows:
        try:
            report = json.loads(row.details)
        except (ValueError, TypeError):
            report = {"legacy_details": row.details}
        if not isinstance(report, dict):
            report = {"legacy_details": row.details}
        validation_reports.append({"result": row.result, "report": report,
                                   "matches_current": report.get("manuscript_sha256") ==
                                   manuscript_hash(article, [source.citation for source in sources])})
    return request.app.state.templates.TemplateResponse(
        request=request, name="article_edit.html",
        context={"article": article, "sources": sources, "history": history,
                 "validation_reports": validation_reports,
                 "publication_history": publication_history,
                 "csrf_token": request.state.csrf_token,
                 "preview_html": _preview_html(article.body, [source.citation for source in sources])},
    )


@router.post("/articles/{article_id}/edit")
def article_save_form(
    article_id: int,
    title: Annotated[str, Form()], body: Annotated[str, Form()],
    meta_description: Annotated[str, Form()], category: Annotated[str, Form()],
    tags: Annotated[str, Form()], sources: Annotated[str, Form()] = "",
    db: Session = Depends(get_db),  # noqa: B008
):
    article = _get_article(db, article_id)
    tag_values = list(dict.fromkeys(tag.strip() for tag in tags.split(",") if tag.strip()))
    source_values = [line.strip() for line in sources.splitlines() if line.strip()]
    if (
        not 1 <= len(title.strip()) <= 250
        or not 30 <= len(meta_description.strip()) <= 320
        or len(body) > 30000
        or len(category) > 100
        or not 5 <= len(tag_values) <= 10
        or len(source_values) > 10
        or len(sources) > 30000
        or any(len(source) > 4000 for source in source_values)
    ):
        raise HTTPException(status_code=422, detail="게시글 입력값이 허용 길이를 초과했다.")
    old_status = article.status
    article.title, article.body = title.strip(), body
    article.meta_description, article.category, article.tags = meta_description.strip(), category.strip(), tag_values
    for existing in list(db.scalars(select(ArticleSource).where(ArticleSource.article_id == article.id))):
        db.delete(existing)
    for citation in source_values:
        db.add(ArticleSource(article_id=article.id, citation=citation[:4000]))
    if old_status == ArticleStatus.APPROVED:
        article.status = ArticleStatus.REVIEW_PENDING
        article.approved_at = None
    article.fact_checked_at = None
    db.flush()
    revalidate_edited_article(db, article)
    mark_publication_uncertain(
        db, article, "준비 후 원고가 수정됐다. 티스토리 편집기와 게시글 목록에서 결과를 확인한다."
    )
    article.updated_at = datetime.now(UTC)
    _history(db, article, "EDITED")
    db.commit()
    return RedirectResponse(f"/articles/{article_id}/edit?saved=1", status_code=303)


@router.post("/articles/{article_id}/approve")
def approve_article(article_id: int, db: Session = Depends(get_db)):  # noqa: B008
    article = _get_article(db, article_id)
    article.status = ArticleStatus.APPROVED
    article.approved_at = datetime.now(UTC)
    _history(db, article, "APPROVED")
    _auto_queue_approved_article(db, article)
    db.commit()
    return RedirectResponse(f"/articles/{article_id}/edit?approved=1", status_code=303)


@router.post("/articles/{article_id}/revalidate")
def revalidate_article_route(article_id: int, db: Session = Depends(get_db)):  # noqa: B008
    article = _get_article(db, article_id)
    was_automatically_approved = has_automatic_approval(db, article)
    revalidate_edited_article(db, article)
    if (
        was_automatically_approved
        and article.fact_checked_at is None
        and article.validation_status != "AUTOMATED_CHECKS_PASSED"
    ):
        article.status = ArticleStatus.REVIEW_PENDING
        article.approved_at = None
        _history(db, article, "AUTO_APPROVAL_REVOKED_AFTER_REVALIDATION")

    if article.status == ArticleStatus.REVIEW_PENDING:
        apply_automatic_approval(db, article)

    if (
        article.status == ArticleStatus.APPROVED
        and article.publication_status == PublicationStatus.NOT_PUBLISHED.value
        and (article.fact_checked_at is not None or has_automatic_approval(db, article))
    ):
        config = ensure_scheduler_config(db)
        if config.publisher_auto_queue_enabled and not config.automation_paused:
            try:
                prepare_manual_publication(db, article)
                queue_direct_editor_entry(db, article)
                queue_result = {"status": "QUEUED_FOR_ATTENDED_EDITOR_INPUT"}
            except ValueError as exc:
                queue_result = {
                    "status": "BLOCKED",
                    "reason": str(exc)[:500],
                }
        else:
            queue_result = {
                "status": "DISABLED",
                "reason": "Publisher 자동 대기열이 꺼져 있거나 전체 자동화가 중지되어 있다.",
            }
        validation = db.scalar(
            select(ValidationResult)
            .where(ValidationResult.article_id == article.id)
            .order_by(ValidationResult.id.desc())
            .limit(1)
        )
        if validation is not None:
            validation_details = json.loads(validation.details)
            validation_details.setdefault("revalidation", {})["publisher_queue"] = queue_result
            validation.details = json.dumps(validation_details, ensure_ascii=False)
    db.commit()
    return RedirectResponse(
        f"/articles/{article_id}/edit?revalidated=1", status_code=303
    )


@router.post("/articles/{article_id}/reject")
def reject_article(article_id: int, db: Session = Depends(get_db)):  # noqa: B008
    article = _get_article(db, article_id)
    article.status = ArticleStatus.REJECTED
    article.approved_at = None
    article.fact_checked_at = None
    mark_publication_uncertain(
        db, article, "게시글이 반려됐다. 이미 티스토리 편집기에 복사했는지와 발행 결과를 확인한다."
    )
    _history(db, article, "REJECTED")
    db.commit()
    return RedirectResponse(f"/articles/{article_id}/edit?rejected=1", status_code=303)


@router.post("/articles/{article_id}/delete")
def trash_article(article_id: int, db: Session = Depends(get_db)):  # noqa: B008
    article = _get_article(db, article_id)
    if article.publication_status in {
        PublicationStatus.PUBLISH_PENDING.value,
        PublicationStatus.PUBLISHING.value,
        PublicationStatus.PUBLISH_UNCERTAIN.value,
    }:
        raise HTTPException(status_code=409, detail="티스토리 처리 결과를 확인한 뒤 휴지통으로 이동한다.")
    article.deleted_at = datetime.now(UTC)
    _history(db, article, "TRASHED")
    db.commit()
    return RedirectResponse("/articles?deleted=1", status_code=303)


@router.post("/articles/{article_id}/restore")
def restore_article(article_id: int, db: Session = Depends(get_db)):  # noqa: B008
    article = _get_article(db, article_id, include_deleted=True)
    if article.deleted_at is None:
        raise HTTPException(status_code=409, detail="게시글이 휴지통에 없다.")
    article.deleted_at = None
    _history(db, article, "RESTORED")
    db.commit()
    return RedirectResponse(f"/articles/{article_id}/edit?restored=1", status_code=303)


@router.post("/articles/{article_id}/fact-check")
def confirm_article_fact_check(
    article_id: int,
    confirmed: Annotated[str, Form()],
    db: Session = Depends(get_db),  # noqa: B008
):
    article = _get_article(db, article_id)
    if confirmed != "true":
        raise HTTPException(status_code=422, detail="원문 대조 확인을 명시적으로 요청해야 한다.")
    try:
        mark_fact_checked(db, article)
    except PublicationBlocked as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    _history(db, article, "FACT_CHECKED")
    _auto_queue_approved_article(db, article)
    db.commit()
    return RedirectResponse(f"/articles/{article_id}/edit?fact_checked=1", status_code=303)


@router.post("/articles/{article_id}/tistory/prepare")
def prepare_tistory_article(
    article_id: int,
    retry_confirmed: Annotated[str, Form()] = "",
    db: Session = Depends(get_db),  # noqa: B008
):
    article = _get_article(db, article_id)
    try:
        prepare_manual_publication(
            db, article, retry_failed=(retry_confirmed == "true")
        )
    except PublicationBlocked as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    _history(db, article, "TISTORY_PREPARED")
    db.commit()
    return RedirectResponse(f"/articles/{article_id}/tistory", status_code=303)


@router.post("/articles/{article_id}/tistory/direct")
def queue_tistory_editor_entry(
    article_id: int,
    db: Session = Depends(get_db),  # noqa: B008
):
    article = _get_article(db, article_id)
    try:
        queue_direct_editor_entry(db, article)
    except PublicationBlocked as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    _history(db, article, "TISTORY_DIRECT_QUEUED")
    db.commit()
    return RedirectResponse(f"/articles/{article_id}/tistory", status_code=303)


@router.get("/articles/{article_id}/tistory", response_class=HTMLResponse)
def tistory_publisher_page(
    request: Request,
    article_id: int,
    db: Session = Depends(get_db),  # noqa: B008
):
    article = _get_article(db, article_id)
    status = PublicationStatus(article.publication_status or PublicationStatus.NOT_PUBLISHED.value)
    if status != PublicationStatus.PUBLISH_UNCERTAIN and (
        article.status != ArticleStatus.APPROVED or article.fact_checked_at is None
    ):
        raise HTTPException(status_code=409, detail="관리자 승인과 원문 대조 확인이 필요하다.")
    if status == PublicationStatus.PUBLISHED:
        raise HTTPException(status_code=409, detail="이 게시글은 이미 티스토리 공개 완료로 확인됐다.")
    citations = list(db.scalars(
        select(ArticleSource.citation).where(ArticleSource.article_id == article.id)
    ))
    body_html = (
        ManualPublisher().prepare(article, citations).body_html
        if status == PublicationStatus.PUBLISH_PENDING
        else ""
    )
    publication_history = list(db.scalars(
        select(PublicationLog).where(PublicationLog.article_id == article.id)
        .order_by(PublicationLog.created_at.desc(), PublicationLog.id.desc()).limit(20)
    ))
    publisher_heartbeat = db.get(TistoryPublisherHeartbeat, 1)
    publisher_state = "OFFLINE"
    if publisher_heartbeat is not None:
        checked_at = publisher_heartbeat.checked_at
        checked_at = checked_at.replace(tzinfo=UTC) if checked_at.tzinfo is None else checked_at
        if (datetime.now(UTC) - checked_at).total_seconds() <= 180:
            publisher_state = publisher_heartbeat.state
    return request.app.state.templates.TemplateResponse(
        request=request,
        name="tistory_publisher.html",
        context={
            "article": article,
            "body_html": body_html,
            "status": status,
            "publication_history": publication_history,
            "publisher_state": publisher_state,
            "publisher_checked_at": publisher_heartbeat.checked_at if publisher_heartbeat else None,
            "publisher_headless": publisher_heartbeat.headless if publisher_heartbeat else False,
            "title_duplicates": published_title_duplicates(db, article),
            "csrf_token": request.state.csrf_token,
        },
    )


@router.get("/api/v1/admin/tistory/status")
def tistory_admin_status(db: Session = Depends(get_db)):  # noqa: B008
    config = ensure_scheduler_config(db)
    from app.services.publishing.automatic import automatic_publication_available

    auto_enabled = automatic_publication_available(config)
    heartbeat = db.get(TistoryPublisherHeartbeat, 1)
    state = "OFFLINE"
    if heartbeat is not None:
        checked = heartbeat.checked_at.replace(tzinfo=UTC) if heartbeat.checked_at.tzinfo is None else heartbeat.checked_at
        if (datetime.now(UTC) - checked).total_seconds() <= 180:
            state = heartbeat.state
    last_success = db.scalar(
        select(PublicationLog.created_at)
        .where(PublicationLog.outcome.in_([
            PublicationStatus.PUBLISHED.value,
            PublicationStatus.PRIVATE_REGISTERED.value,
            PublicationStatus.DRAFT_SAVED.value,
        ]))
        .order_by(PublicationLog.created_at.desc())
        .limit(1)
    )
    last_failure = db.scalar(
        select(PublicationLog.created_at)
        .where(PublicationLog.outcome.in_([
            PublicationStatus.PUBLISH_FAILED.value, PublicationStatus.PUBLISH_UNCERTAIN.value
        ]))
        .order_by(PublicationLog.created_at.desc())
        .limit(1)
    )
    return {
        "worker_state": state,
        "last_success_at": last_success.isoformat() if last_success else None,
        "last_failure_at": last_failure.isoformat() if last_failure else None,
        "worker_last_seen_at": heartbeat.checked_at.isoformat() if heartbeat else None,
        "headless": heartbeat.headless if heartbeat else False,
        "paused": heartbeat.paused if heartbeat else False,
        "automatic_publication": auto_enabled,
        "automatic_publication_configured": config.automatic_publication_enabled,
        "automatic_publication_mode": config.publication_mode,
        "automatic_publication_host_gate": get_settings().auto_publish,
    }


@router.post("/admin/tistory/control")
def tistory_admin_control(
    action: Annotated[str, Form()],
    db: Session = Depends(get_db),  # noqa: B008
):
    if action not in {"PAUSE", "RESUME"}:
        raise HTTPException(status_code=422, detail="지원하지 않는 Publisher 제어 요청이다.")
    heartbeat = db.get(TistoryPublisherHeartbeat, 1)
    if heartbeat is None:
        heartbeat = TistoryPublisherHeartbeat(id=1)
        db.add(heartbeat)
    heartbeat.paused = action == "PAUSE"
    heartbeat.state = "PAUSED" if heartbeat.paused else "IDLE"
    heartbeat.checked_at = datetime.now(UTC)
    db.commit()
    return RedirectResponse("/articles", status_code=303)


@router.post("/api/v1/worker/tistory/heartbeat")
def tistory_worker_heartbeat(data: dict, db: Session = Depends(get_db)):  # noqa: B008
    state = data.get("state")
    if state not in {"ONLINE", "IDLE", "RUNNING", "PAUSED", "AUTH_REQUIRED", "OFFLINE", "READY", "LOGIN_REQUIRED", "WORKING", "ERROR"}:
        raise HTTPException(status_code=422, detail="지원하지 않는 Publisher 작업 상태다.")
    heartbeat = db.get(TistoryPublisherHeartbeat, 1)
    previous_state = heartbeat.state if heartbeat is not None else "OFFLINE"
    if heartbeat is None:
        heartbeat = TistoryPublisherHeartbeat(id=1)
        db.add(heartbeat)
    if not heartbeat.paused or state in {"AUTH_REQUIRED", "OFFLINE", "ERROR"}:
        heartbeat.state = state
    heartbeat.headless = bool(data.get("headless", False))
    heartbeat.checked_at = datetime.now(UTC)
    if state in {"AUTH_REQUIRED", "LOGIN_REQUIRED"} and previous_state not in {
        "AUTH_REQUIRED", "LOGIN_REQUIRED"
    }:
        record_event(
            db,
            event_key=f"tistory-auth-required:{local_usage_date(heartbeat.checked_at)}",
            kind="TISTORY_AUTH_REQUIRED",
            severity="ERROR",
            details="Tistory Publisher requires attended authentication",
            now=heartbeat.checked_at,
        )
    elif state in {"READY", "ONLINE", "IDLE"} and previous_state in {
        "AUTH_REQUIRED", "LOGIN_REQUIRED"
    }:
        record_event(
            db,
            event_key=f"tistory-auth-recovered:{local_usage_date(heartbeat.checked_at)}",
            kind="TISTORY_AUTH_RECOVERED",
            severity="INFO",
            details="Tistory Publisher authentication is available again",
            now=heartbeat.checked_at,
        )
    db.commit()
    return {"status": "recorded", "state": state}


@router.get("/api/v1/worker/tistory/control")
def tistory_worker_control_state(db: Session = Depends(get_db)):  # noqa: B008
    heartbeat = db.get(TistoryPublisherHeartbeat, 1)
    return {"paused": bool(heartbeat and heartbeat.paused), "state": heartbeat.state if heartbeat else "OFFLINE"}


@router.get("/api/v1/worker/tistory/queue")
def tistory_worker_queue_status(db: Session = Depends(get_db)):  # noqa: B008
    article_id = None
    for log in db.scalars(
        select(PublicationLog)
        .where(
            PublicationLog.outcome == PublicationStatus.PUBLISHING.value,
            or_(PublicationLog.details == ATTENDED_QUEUE_MARKER,
                PublicationLog.details.like(f"{AUTOMATIC_QUEUE_PREFIX}%")),
        )
        .order_by(PublicationLog.created_at, PublicationLog.id)
        .limit(10)
    ):
        article = db.get(Article, log.article_id)
        if (
            article is not None
            and article.deleted_at is None
            and article.status == ArticleStatus.APPROVED
            and article.publication_status == PublicationStatus.PUBLISHING.value
            and (article.fact_checked_at is not None or has_automatic_approval(db, article))
        ):
            article_id = article.id
            break
    return {"pending": article_id is not None}


@router.post("/api/v1/worker/tistory/claim-next")
def tistory_worker_claim_next(db: Session = Depends(get_db)):  # noqa: B008
    """Atomically hand one queued, approved article to the isolated host worker."""
    config = ensure_scheduler_config(db)
    db.execute(
        update(SchedulerConfig)
        .where(SchedulerConfig.id == config.id)
        .values(automation_paused=SchedulerConfig.automation_paused)
    )
    db.refresh(config)
    if config.automation_paused:
        return {"status": "paused"}
    heartbeat = db.get(TistoryPublisherHeartbeat, 1)
    if heartbeat is not None and heartbeat.paused:
        return {"status": "idle"}
    # The no-op update above serializes claims on SQLite; the config-row update
    # serializes them on databases with row locks as well.
    already_claimed = db.scalar(select(PublicationLog.id).where(
        PublicationLog.outcome == PublicationStatus.PUBLISHING.value,
        or_(
            PublicationLog.details == ATTENDED_CLAIMED_MARKER,
            PublicationLog.details.like("AUTO_PUBLICATION_CLAIMED:%"),
            PublicationLog.details.like("AUTO_PUBLICATION_SUBMIT_INTENT:%"),
        ),
    ).limit(1))
    if already_claimed is not None:
        db.commit()
        return {"status": "idle"}
    for log in db.scalars(
        select(PublicationLog)
        .where(PublicationLog.outcome == PublicationStatus.PUBLISHING.value,
               or_(PublicationLog.details == ATTENDED_QUEUE_MARKER,
                   PublicationLog.details.like(f"{AUTOMATIC_QUEUE_PREFIX}%")))
        .order_by(PublicationLog.created_at, PublicationLog.id)
        .limit(10)
    ):
        article = db.get(Article, log.article_id)
        if (
            article is None
            or article.deleted_at is not None
            or article.status != ArticleStatus.APPROVED
            or (article.fact_checked_at is None and not has_automatic_approval(db, article))
            or article.publication_status != PublicationStatus.PUBLISHING.value
        ):
            continue
        automatic_mode = (
            log.details[len(AUTOMATIC_QUEUE_PREFIX):]
            if log.details.startswith(AUTOMATIC_QUEUE_PREFIX)
            else "MANUAL"
        )
        if automatic_mode != "MANUAL":
            from app.services.publishing.automatic import (
                _daily_automatic_slots,
                automatic_publication_available,
            )

            reason = ""
            if not automatic_publication_available(config):
                reason = "automatic publication is disabled"
            elif automatic_mode != config.publication_mode:
                reason = "publication mode changed after queueing"
            elif article.validation_status in {"NEEDS_REVIEW", "SOURCE_UNAVAILABLE", "VALIDATION_FAILED"}:
                reason = "article validation is no longer eligible"
            elif article.fact_checked_at is None and not has_automatic_approval(db, article):
                reason = "article approval is no longer eligible"
            elif published_title_duplicates(db, article):
                reason = "a matching published article now exists"

            queued_run = None
            for candidate_run in db.scalars(select(ScheduledRun).where(
                ScheduledRun.task_kind == "publication",
                ScheduledRun.status == "QUEUED",
            ).order_by(ScheduledRun.id.desc()).limit(50)):
                try:
                    run_result = json.loads(candidate_run.result_summary or "{}")
                except (TypeError, ValueError):
                    continue
                if run_result.get("article_id") == article.id:
                    queued_run = candidate_run
                    break
            if not reason and queued_run is None:
                reason = "the scheduled publication run is missing"
            if not reason and _daily_automatic_slots(db, datetime.now(UTC)) > max(
                0, min(3, config.daily_publication_limit)
            ):
                reason = "the daily publication limit was reduced after queueing"
            if reason:
                article.publication_status = PublicationStatus.PUBLISH_PENDING.value
                log.details = f"AUTO_PUBLICATION_CANCELLED:{reason}"[:500]
                if queued_run is not None:
                    queued_run.status = "CANCELLED"
                    queued_run.error_message = reason[:120]
                    queued_run.finished_at = datetime.now(UTC)
                record_event(
                    db,
                    event_key=f"automatic-publication-cancelled:{log.id}",
                    kind="AUTOMATIC_PUBLICATION_CANCELLED",
                    severity="WARNING",
                    related_job_id=article.id,
                    details=reason,
                )
                db.commit()
                continue
        claimed_details = (
            f"AUTO_PUBLICATION_CLAIMED:{automatic_mode}"
            if automatic_mode != "MANUAL"
            else ATTENDED_CLAIMED_MARKER
        )
        claimed = db.execute(
            update(PublicationLog)
            .where(PublicationLog.id == log.id, PublicationLog.details == log.details)
            .values(details=claimed_details)
        )
        if claimed.rowcount != 1:
            continue
        citations = list(db.scalars(
            select(ArticleSource.citation).where(ArticleSource.article_id == article.id)
        ))
        payload = ManualPublisher().prepare(article, citations)
        db.commit()
        return {
            "status": "PUBLISHING",
            "article_id": article.id,
            "title": payload.title,
            "body_html": payload.body_html,
            "category": payload.category,
            "tags": list(payload.tags),
            "publication_mode": automatic_mode,
            "publisher_draft_id": article.publisher_draft_id or "",
        }
    db.commit()
    return {"status": "idle"}


@router.post("/api/v1/worker/tistory/{article_id}/authorize")
def tistory_worker_authorize_publication(
    article_id: int,
    data: dict,
    db: Session = Depends(get_db),  # noqa: B008
):
    """Recheck live server controls before editor entry and the irreversible UI action."""
    config = ensure_scheduler_config(db)
    db.execute(
        update(SchedulerConfig)
        .where(SchedulerConfig.id == config.id)
        .values(automation_paused=SchedulerConfig.automation_paused)
    )
    db.refresh(config)
    article = db.get(Article, article_id)
    if article is None or article.publication_status != PublicationStatus.PUBLISHING.value:
        raise HTTPException(status_code=409, detail="No active Tistory publication job exists.")
    claimed_log = db.scalar(select(PublicationLog).where(
        PublicationLog.article_id == article_id,
        PublicationLog.outcome == PublicationStatus.PUBLISHING.value,
        or_(
            PublicationLog.details == ATTENDED_CLAIMED_MARKER,
            PublicationLog.details.like("AUTO_PUBLICATION_CLAIMED:%"),
            PublicationLog.details.like("AUTO_PUBLICATION_SUBMIT_INTENT:%"),
        ),
    ).order_by(PublicationLog.id.desc()).limit(1))
    if claimed_log is None:
        raise HTTPException(status_code=409, detail="This worker did not claim the article.")

    automatic_mode = "MANUAL"
    if claimed_log.details.startswith("AUTO_PUBLICATION_CLAIMED:") or claimed_log.details.startswith("AUTO_PUBLICATION_SUBMIT_INTENT:"):
        automatic_mode = claimed_log.details.partition(":")[2]
    requested_mode = str(data.get("mode", ""))
    stage = str(data.get("stage", ""))
    if requested_mode != automatic_mode or stage not in {"EDITOR", "FINAL_ACTION"}:
        raise HTTPException(status_code=409, detail="The requested publication mode or stage does not match the claim.")

    if config.automation_paused:
        return {"authorized": False, "reason": "automation is paused"}
    heartbeat = db.get(TistoryPublisherHeartbeat, 1)
    if heartbeat is not None and heartbeat.paused:
        return {"authorized": False, "reason": "publisher is paused"}
    if (
        article.deleted_at is not None
        or article.status != ArticleStatus.APPROVED
        or article.validation_status in {"NEEDS_REVIEW", "SOURCE_UNAVAILABLE", "VALIDATION_FAILED"}
        or (article.fact_checked_at is None and not has_automatic_approval(db, article))
    ):
        return {"authorized": False, "reason": "article approval or validation is no longer eligible"}

    if automatic_mode != "MANUAL":
        from app.services.publishing.automatic import (
            _daily_automatic_slots,
            automatic_publication_available,
        )

        if not automatic_publication_available(config) or automatic_mode != config.publication_mode:
            return {"authorized": False, "reason": "automatic publication settings changed"}
        if published_title_duplicates(db, article):
            return {"authorized": False, "reason": "a matching published article exists"}
        if _daily_automatic_slots(db, datetime.now(UTC)) > max(
            0, min(3, config.daily_publication_limit)
        ):
            return {"authorized": False, "reason": "daily publication limit reached"}

    if stage == "FINAL_ACTION" and automatic_mode != "MANUAL":
        if not claimed_log.details.startswith("AUTO_PUBLICATION_SUBMIT_INTENT:"):
            claimed = db.execute(
                update(PublicationLog)
                .where(
                    PublicationLog.id == claimed_log.id,
                    PublicationLog.details == claimed_log.details,
                )
                .values(details=f"AUTO_PUBLICATION_SUBMIT_INTENT:{automatic_mode}")
            )
            if claimed.rowcount != 1:
                db.rollback()
                return {"authorized": False, "reason": "claim changed before final action"}
            db.commit()
        return {"authorized": True, "final_action_may_proceed": True}
    return {"authorized": True}


@router.post("/api/v1/worker/tistory/{article_id}/complete")
def tistory_worker_complete(
    article_id: int,
    data: dict,
    db: Session = Depends(get_db),  # noqa: B008
):
    article = db.get(Article, article_id)
    if article is None or article.publication_status != PublicationStatus.PUBLISHING.value:
        raise HTTPException(status_code=409, detail="No active Tistory publication job exists.")
    claimed_log = db.scalar(select(PublicationLog).where(
        PublicationLog.article_id == article_id,
        PublicationLog.outcome == PublicationStatus.PUBLISHING.value,
        or_(
            PublicationLog.details == ATTENDED_CLAIMED_MARKER,
            PublicationLog.details.like("AUTO_PUBLICATION_CLAIMED:%"),
            PublicationLog.details.like("AUTO_PUBLICATION_SUBMIT_INTENT:%"),
        ),
    ).order_by(PublicationLog.id.desc()).limit(1))
    if claimed_log is None:
        raise HTTPException(status_code=409, detail="This worker did not claim the article.")

    outcome = str(data.get("outcome", ""))
    details = str(data.get("details", ""))[:1000]
    automatic_mode = (
        claimed_log.details.partition(":")[2]
        if claimed_log.details.startswith((
            "AUTO_PUBLICATION_CLAIMED:",
            "AUTO_PUBLICATION_SUBMIT_INTENT:",
        ))
        else "MANUAL"
    )
    if automatic_mode == "MANUAL" and outcome == "EDITOR_READY":
        article.publication_status = PublicationStatus.PUBLISH_PENDING.value
        db.add(PublicationLog(
            article_id=article.id,
            outcome=PublicationStatus.PUBLISH_PENDING.value,
            details="Official editor input complete. No save or publish was submitted.",
        ))
        _history(db, article, "TISTORY_EDITOR_READY")
    elif automatic_mode != "MANUAL":
        allowed = {
            "DRAFT_SAVED", "PRIVATE_REGISTERED", "PUBLISHED",
            "PUBLISH_FAILED", "PUBLISH_UNCERTAIN",
        }
        if outcome not in allowed:
            raise HTTPException(status_code=422, detail="Unsupported automatic publication result.")
        publication_url = str(data.get("publication_url", ""))[:2000]
        published_title = str(data.get("published_title", ""))[:500]
        tistory_post_id = str(data.get("tistory_post_id", ""))[:30]
        if tistory_post_id and (
            not tistory_post_id.isascii() or not tistory_post_id.isdigit()
        ):
            raise HTTPException(status_code=422, detail="Invalid Tistory post ID.")
        if tistory_post_id:
            details = f"{details} TISTORY_POST_ID:{tistory_post_id}".strip()[:1000]
        draft_id = str(data.get("draft_id", ""))[:64]
        if outcome == "DRAFT_SAVED":
            article.publisher_draft_id = (
                draft_id if draft_id.isascii() and draft_id.isdigit() and len(draft_id) <= 30 else None
            )
        else:
            article.publisher_draft_id = None
        if outcome == "PUBLISHED":
            try:
                verified = verify_publication(publication_url, article.title)
            except (ValueError, httpx.HTTPError) as exc:
                outcome = "PUBLISH_UNCERTAIN"
                details = f"Public result could not be verified: {type(exc).__name__}"
            else:
                publication_url = verified.url
                published_title = verified.title
        expected_mode = {
            "PUBLISHED": "AUTO_PUBLIC",
            "PRIVATE_REGISTERED": "AUTO_PRIVATE",
            "DRAFT_SAVED": "AUTO_DRAFT",
        }.get(outcome)
        if expected_mode is not None and automatic_mode != expected_mode:
            raise HTTPException(status_code=409, detail="Publication result did not match the claimed mode.")
        try:
            record_publication_result(
                db,
                article,
                outcome=outcome,
                publication_url=publication_url,
                published_title=published_title,
                details=details,
            )
        except PublicationBlocked as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        _history(db, article, f"TISTORY_{outcome}")
        queued_runs = list(db.scalars(select(ScheduledRun).where(
            ScheduledRun.task_kind == "publication",
            ScheduledRun.status == "QUEUED",
        ).order_by(ScheduledRun.id.desc()).limit(50)))
        for run in queued_runs:
            try:
                run_result = json.loads(run.result_summary or "{}")
            except (TypeError, ValueError):
                continue
            if run_result.get("article_id") != article.id:
                continue
            run.status = (
                "SUCCEEDED" if outcome in {"PUBLISHED", "PRIVATE_REGISTERED", "DRAFT_SAVED"}
                else "PUBLISH_UNCERTAIN" if outcome == "PUBLISH_UNCERTAIN"
                else "FAILED_NO_RETRY"
            )
            run.error_message = "" if run.status == "SUCCEEDED" else details[:120]
            run.finished_at = datetime.now(UTC)
            break
    elif outcome in {"PUBLISH_FAILED", "PUBLISH_UNCERTAIN"} and details:
        article.publication_status = outcome
        db.add(PublicationLog(article_id=article.id, outcome=outcome, details=details))
        _history(db, article, f"TISTORY_{outcome}")
    else:
        raise HTTPException(status_code=422, detail="Unsupported Tistory worker result.")

    claimed_log.details = f"WORKER_REPORTED:{outcome}"
    record_event(
        db,
        event_key=f"publisher-result:{article_id}:{outcome}",
        kind="PUBLISHER_PUBLICATION_RESULT" if automatic_mode != "MANUAL" else "PUBLISHER_EDITOR_RESULT",
        severity="INFO" if outcome in {"EDITOR_READY", "PUBLISHED", "PRIVATE_REGISTERED", "DRAFT_SAVED"} else "ERROR",
        related_job_id=article_id,
        details=f"mode={automatic_mode}; outcome={outcome}",
        notify=automatic_mode != "MANUAL",
    )
    db.commit()
    return {"status": article.publication_status}


@router.post("/articles/{article_id}/tistory/result")
def save_tistory_result(
    article_id: int,
    outcome: Annotated[str, Form()],
    publication_url: Annotated[str, Form(max_length=2000)] = "",
    details: Annotated[str, Form(max_length=1000)] = "",
    tistory_post_id: Annotated[str, Form(max_length=30)] = "",
    db: Session = Depends(get_db),  # noqa: B008
):
    article = _get_article(db, article_id)
    published_title = ""
    try:
        tistory_post_id = tistory_post_id.strip()
        if tistory_post_id and (
            not tistory_post_id.isascii() or not tistory_post_id.isdigit()
        ):
            raise PublicationBlocked("티스토리 관리 글 ID는 숫자만 입력한다.")
        if not tistory_post_id and outcome == PublicationStatus.PRIVATE_REGISTERED.value:
            tail = urlsplit(publication_url).path.rstrip("/").rsplit("/", 1)[-1]
            if tail.isascii() and tail.isdigit() and len(tail) <= 30:
                tistory_post_id = tail
        if tistory_post_id:
            details = f"{details} TISTORY_POST_ID:{tistory_post_id}".strip()[:1000]
        if outcome in {
            PublicationStatus.PUBLISHED.value,
            PublicationStatus.PRIVATE_REGISTERED.value,
        }:
            claimed_mode = ""
            if article.publication_status == PublicationStatus.PUBLISH_UNCERTAIN.value:
                claimed_log = db.scalar(
                    select(PublicationLog)
                    .where(
                        PublicationLog.article_id == article_id,
                        PublicationLog.outcome == PublicationStatus.PUBLISHING.value,
                        or_(
                            PublicationLog.details.like("AUTO_PUBLICATION_CLAIMED:%"),
                            PublicationLog.details.like("AUTO_PUBLICATION_SUBMIT_INTENT:%"),
                        ),
                    )
                    .order_by(PublicationLog.id.desc())
                    .limit(1)
                )
                claimed_mode = claimed_log.details.partition(":")[2] if claimed_log else ""
                if not claimed_mode:
                    publication_runs = list(
                        db.scalars(
                            select(ScheduledRun)
                            .where(ScheduledRun.task_kind == "publication")
                            .order_by(ScheduledRun.id.desc())
                            .limit(100)
                        )
                    )
                    for run in publication_runs:
                        try:
                            run_result = json.loads(run.result_summary or "{}")
                        except (TypeError, ValueError):
                            continue
                        if run_result.get("article_id") == article_id:
                            claimed_mode = str(run_result.get("mode", ""))
                            break
            expected_mode = {
                PublicationStatus.PUBLISHED.value: "AUTO_PUBLIC",
                PublicationStatus.PRIVATE_REGISTERED.value: "AUTO_PRIVATE",
            }[outcome]
            if claimed_mode and claimed_mode != expected_mode:
                raise PublicationBlocked("관리 글 목록의 공개 범위가 기존 발행 작업 모드와 다르다.")
        if outcome == PublicationStatus.PUBLISHED.value:
            verified = verify_publication(publication_url, article.title)
            publication_url, published_title = verified.url, verified.title
        elif outcome == PublicationStatus.PRIVATE_REGISTERED.value:
            # This is an administrator's explicit confirmation from the Tistory
            # management list; a private URL cannot be verified anonymously.
            published_title = article.title
        record_publication_result(
            db, article, outcome=outcome, publication_url=publication_url,
            published_title=published_title, details=details
        )
    except (PublicationBlocked, ValueError, httpx.HTTPError) as exc:
        db.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    db.execute(
        update(PublicationLog)
        .where(
            PublicationLog.article_id == article_id,
            PublicationLog.details == "PLAYWRIGHT_CLAIMED: no save or publish",
        )
        .values(details="PLAYWRIGHT_RESOLVED_BY_ADMIN")
    )
    _history(db, article, f"TISTORY_{outcome}")
    if outcome in {
        PublicationStatus.PUBLISHED.value,
        PublicationStatus.PRIVATE_REGISTERED.value,
        PublicationStatus.PUBLISH_FAILED.value,
    }:
        runs = list(
            db.scalars(
                select(ScheduledRun)
                .where(ScheduledRun.task_kind == "publication")
                .order_by(ScheduledRun.id.desc())
                .limit(100)
            )
        )
        for run in runs:
            try:
                summary = json.loads(run.result_summary or "{}")
            except (TypeError, ValueError):
                continue
            if summary.get("article_id") != article_id or run.status != "PUBLISH_UNCERTAIN":
                continue
            run.status = "SUCCEEDED" if outcome in {
                PublicationStatus.PUBLISHED.value,
                PublicationStatus.PRIVATE_REGISTERED.value,
            } else "FAILED_NO_RETRY"
            run.error_message = "" if run.status == "SUCCEEDED" else details[:120]
            run.finished_at = datetime.now(UTC)
            summary["confirmed_outcome"] = outcome
            summary["publication_url"] = publication_url if run.status == "SUCCEEDED" else ""
            summary["confirmation_source"] = "ADMIN_TISTORY_MANAGEMENT_LIST"
            run.result_summary = json.dumps(summary, ensure_ascii=False)
            break
    db.flush()
    publication_log = db.scalar(
        select(PublicationLog)
        .where(PublicationLog.article_id == article.id, PublicationLog.outcome == outcome)
        .order_by(PublicationLog.id.desc())
        .limit(1)
    )
    record_event(
        db,
        event_key=f"publication-result:{publication_log.id if publication_log else article.id}:{outcome}",
        kind=f"PUBLICATION_{outcome}",
        severity="INFO" if outcome in {
            PublicationStatus.PUBLISHED.value,
            PublicationStatus.PRIVATE_REGISTERED.value,
        } else "ERROR",
        related_job_id=article.id,
        details=f"publication outcome={outcome}",
    )
    db.commit()
    return RedirectResponse(f"/articles/{article_id}/edit?publication_updated=1", status_code=303)


@router.get("/articles/{article_id}/export.md")
def export_markdown(article_id: int, db: Session = Depends(get_db)):  # noqa: B008
    article = _get_article(db, article_id)
    return Response(article.body, media_type="text/markdown; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="article-{article_id}.md"'})


@router.get("/articles/{article_id}/export.html")
def export_html(article_id: int, db: Session = Depends(get_db)):  # noqa: B008
    article = _get_article(db, article_id)
    sources = list(db.scalars(select(ArticleSource).where(ArticleSource.article_id == article.id)))
    safe = _article_html(
        article.title, article.meta_description, markdown_to_safe_html(article.body),
        [source.citation for source in sources],
    )
    return Response(safe, media_type="text/html; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="article-{article_id}.html"'})


@router.get("/api/v1/admin/articles")
def admin_articles_api(q: str = "", status: str = "", db: Session = Depends(get_db)):  # noqa: B008
    query = select(Article).where(Article.deleted_at.is_(None))
    if status in {item.value for item in ArticleStatus}: query = query.where(Article.status == ArticleStatus(status))
    if q.strip(): query = query.where(Article.title.ilike(f"%{q.strip()}%"))
    return [{"id": a.id, "title": a.title, "status": a.status.value,
             "publication_status": a.publication_status, "updated_at": a.updated_at.isoformat()} for a in db.scalars(query.limit(200))]


@router.put("/api/v1/admin/articles/{article_id}")
def update_article_api(article_id: int, data: ArticleUpdate, db: Session = Depends(get_db)):  # noqa: B008
    article = _get_article(db, article_id)
    old_status = article.status
    for key, value in data.model_dump(exclude_unset=True).items():
        if key == "official_sources": continue
        setattr(article, "body" if key == "body_markdown" else "meta_description" if key == "seo_description" else key, value)
    if data.official_sources is not None:
        for old in list(db.scalars(select(ArticleSource).where(ArticleSource.article_id == article.id))): db.delete(old)
        db.add_all(ArticleSource(article_id=article.id, citation=source) for source in data.official_sources)
    if old_status == ArticleStatus.APPROVED:
        article.status, article.approved_at = ArticleStatus.REVIEW_PENDING, None
    article.fact_checked_at = None
    db.flush()
    revalidate_edited_article(db, article)
    mark_publication_uncertain(
        db, article, "준비 후 원고가 수정됐다. 티스토리 편집기와 게시글 목록에서 결과를 확인한다."
    )
    _history(db, article, "EDITED")
    db.commit()
    return {"id": article.id, "status": article.status.value, "publication_status": article.publication_status}


@router.get("/api/v1/admin/articles/{article_id}/preview")
def preview_article_api(article_id: int, db: Session = Depends(get_db)):  # noqa: B008
    article = _get_article(db, article_id)
    return {"html": markdown_to_safe_html(article.body)}


@router.post("/api/v1/admin/articles/{article_id}/preview")
def preview_unsaved_article_api(
    article_id: int, data: ArticlePreviewRequest, db: Annotated[Session, Depends(get_db)]
):
    _get_article(db, article_id)
    return {"html": _preview_html(data.body_markdown, data.official_sources)}


@router.post("/api/v1/admin/articles/{article_id}/export-preview")
def export_unsaved_article_api(
    article_id: int, data: ArticlePreviewRequest, db: Annotated[Session, Depends(get_db)]
):
    _get_article(db, article_id)
    body = markdown_to_safe_html(data.body_markdown)
    return {
        "html": _article_html(
            data.title, data.seo_description, body, data.official_sources,
        )
    }


@router.post("/api/v1/admin/articles/{article_id}/approve")
def approve_article_api(article_id: int, db: Session = Depends(get_db)):  # noqa: B008
    article = _get_article(db, article_id)
    article.status, article.approved_at = ArticleStatus.APPROVED, datetime.now(UTC)
    _history(db, article, "APPROVED")
    db.commit()
    return {"id": article.id, "status": article.status.value, "publication_status": article.publication_status}


@router.post("/api/v1/admin/articles/{article_id}/reject")
def reject_article_api(article_id: int, db: Session = Depends(get_db)):  # noqa: B008
    article = _get_article(db, article_id)
    article.status, article.approved_at = ArticleStatus.REJECTED, None
    article.fact_checked_at = None
    mark_publication_uncertain(
        db, article, "게시글이 반려됐다. 이미 티스토리 편집기에 복사했는지와 발행 결과를 확인한다."
    )
    _history(db, article, "REJECTED")
    db.commit()
    return {"id": article.id, "status": article.status.value}


@router.post("/api/v1/admin/articles/{article_id}/delete")
def trash_article_api(article_id: int, db: Session = Depends(get_db)):  # noqa: B008
    article = _get_article(db, article_id)
    if article.publication_status in {
        PublicationStatus.PUBLISH_PENDING.value,
        PublicationStatus.PUBLISHING.value,
        PublicationStatus.PUBLISH_UNCERTAIN.value,
    }:
        raise HTTPException(status_code=409, detail="티스토리 처리 결과를 확인한 뒤 휴지통으로 이동한다.")
    article.deleted_at = datetime.now(UTC)
    _history(db, article, "TRASHED")
    db.commit()
    return {"id": article.id, "deleted": True}


@router.post("/api/v1/admin/articles/{article_id}/restore")
def restore_article_api(article_id: int, db: Session = Depends(get_db)):  # noqa: B008
    article = _get_article(db, article_id, include_deleted=True)
    if article.deleted_at is None:
        raise HTTPException(status_code=409, detail="게시글이 휴지통에 없다.")
    article.deleted_at = None
    _history(db, article, "RESTORED")
    db.commit()
    return {"id": article.id, "deleted": False}


@router.get("/operations", response_class=HTMLResponse)
def operations_page(request: Request, db: Annotated[Session, Depends(get_db)]):
    data = _scheduler_data(request, db)
    db.commit()
    return request.app.state.templates.TemplateResponse(
        request=request,
        name="operations.html",
        context={"schedule": data, "csrf_token": request.state.csrf_token},
    )


@router.get("/api/v1/admin/releases/latest")
def latest_github_release(db: Annotated[Session, Depends(get_db)]):
    try:
        release = check_latest_release(current_version=APP_VERSION)
    except ReleaseCheckError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    now = datetime.now(UTC)
    record_event(
        db,
        event_key=f"github-release-check:{release['tag']}:{release['sha']}:{int(now.timestamp())}",
        kind="GITHUB_RELEASE_CHECKED",
        severity="INFO" if release["checks"] == "SUCCESS" else "WARNING",
        details=json.dumps({
            "tag": release["tag"], "sha": release["sha"], "checks": release["checks"],
            "update_available": release["update_available"],
        }, separators=(",", ":")),
        now=now,
    )
    db.commit()
    return release


@router.post("/api/v1/admin/releases/approve")
def approve_github_release(
    data: ReleaseApprovalRequest,
    db: Annotated[Session, Depends(get_db)],
):
    try:
        latest = check_latest_release(current_version=APP_VERSION)
    except ReleaseCheckError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    if not latest["can_deploy"] or latest["tag"] != data.tag or latest["sha"] != data.sha:
        raise HTTPException(status_code=409, detail="최신 정식 릴리스와 모든 GitHub 검사가 성공한 SHA만 승인할 수 있다.")
    now = datetime.now(UTC)
    details = json.dumps({"tag": data.tag, "sha": data.sha, "checks": "SUCCESS"}, separators=(",", ":"))
    record_event(
        db,
        event_key=f"release-approved:{data.tag}:{data.sha}:{now.isoformat(timespec='microseconds')}",
        kind="DEPLOY_APPROVED",
        severity="INFO",
        details=details,
        now=now,
    )
    db.commit()
    return {"approved": True, "tag": data.tag, "sha": data.sha, "execution": "operator_cli_required"}


@router.get("/api/v1/admin/scheduler")
def scheduler_settings(request: Request, db: Annotated[Session, Depends(get_db)]):
    result = _scheduler_data(request, db)
    db.commit()
    return result


@router.get("/api/v1/admin/pipeline")
def pipeline_status(db: Session = Depends(get_db)):  # noqa: B008
    config = ensure_scheduler_config(db)
    from app.services.publishing.automatic import automatic_publication_available

    automatic_publication_enabled = automatic_publication_available(config)
    articles = list(db.scalars(select(Article).where(Article.deleted_at.is_(None)).order_by(Article.updated_at.desc()).limit(100)))
    stages = []
    for article in articles:
        stage = article.publication_status or "NOT_PUBLISHED"
        if article.publication_status == PublicationStatus.PUBLISH_UNCERTAIN.value:
            stage = "STOPPED_UNCERTAIN"
        elif article.publication_status == PublicationStatus.PUBLISH_FAILED.value:
            stage = "FAILED"
        elif article.publication_status == PublicationStatus.PUBLISHED.value:
            stage = "PUBLISHED"
        elif article.publication_status == PublicationStatus.PUBLISH_PENDING.value:
            stage = "PUBLISH_CONFIRMATION_WAIT"
        elif article.status == ArticleStatus.REVIEW_PENDING:
            stage = "REVIEW_PENDING"
        elif article.status == ArticleStatus.APPROVED and not article.fact_checked_at:
            stage = "AUTO_APPROVED_AUTOMATED" if has_automatic_approval(db, article) else "FACT_CHECK_REQUIRED"
        elif article.publication_status == PublicationStatus.PUBLISHING.value:
            stage = "EDITOR_INPUT_RUNNING"
        elif article.publication_status == PublicationStatus.PUBLISH_UNCERTAIN.value:
            stage = "STOPPED_UNCERTAIN"
        stages.append({"article_id": article.id, "title": article.title, "stage": stage,
                       "updated_at": article.updated_at.isoformat(),
                       "validation_status": article.validation_status})
    return {"automatic_publisher_queue": config.publisher_auto_queue_enabled,
            "automation_paused": config.automation_paused, "articles": stages,
            "automatic_approval_enabled": config.automatic_approval_enabled,
            "discord_notifications_enabled": config.discord_notifications_enabled,
            "discord_webhook_configured": webhook_configured(get_settings().discord_webhook_url),
            "automatic_publication_enabled": automatic_publication_enabled,
            "automatic_publication_configured": config.automatic_publication_enabled,
            "automatic_publication_host_gate": get_settings().auto_publish,
            "publication_mode": config.publication_mode,
            "publication_times": list(config.publication_times),
            "daily_generation_limit": min(2, config.daily_generation_limit),
            "daily_scheduled_generation_limit": min(1, config.daily_scheduled_generation_limit),
            "daily_automatic_publication_limit": min(3, config.daily_publication_limit)}


@router.put("/api/v1/admin/pipeline/control")
def update_pipeline_control(data: PipelineControlUpdate, db: Session = Depends(get_db)):  # noqa: B008
    config = ensure_scheduler_config(db)
    db.execute(
        update(SchedulerConfig)
        .where(SchedulerConfig.id == config.id)
        .values(automation_paused=SchedulerConfig.automation_paused)
    )
    db.refresh(config)
    values = data.model_dump(exclude_unset=True)
    publication_controls = {
        "automation_paused": config.automation_paused,
        "automatic_approval_enabled": config.automatic_approval_enabled,
        "publisher_auto_queue_enabled": config.publisher_auto_queue_enabled,
    }
    if (
        any(field in values and values[field] != current for field, current in publication_controls.items())
        and _publication_submit_in_flight(db)
    ):
        raise HTTPException(
            status_code=409,
            detail="A final Tistory action may already be in flight. Record or reconcile its result before changing automation state.",
        )
    for field, value in values.items():
        setattr(config, field, value)
    db.commit()
    return {
        "publisher_auto_queue_enabled": config.publisher_auto_queue_enabled,
        "automation_paused": config.automation_paused,
    }

@router.put("/api/v1/admin/scheduler")
def update_scheduler_settings(
    request: Request, data: SchedulerUpdate, db: Annotated[Session, Depends(get_db)]
):
    if data.ai_generation_enabled and not data.ai_generation_support_confirmed:
        raise HTTPException(
            status_code=409,
            detail="계정의 무인 Codex 사용 범위와 과금 설정을 확인할 때까지 예약 생성을 사용할 수 없다.",
        )
    config = ensure_scheduler_config(db)
    db.execute(
        update(SchedulerConfig)
        .where(SchedulerConfig.id == config.id)
        .values(automation_paused=SchedulerConfig.automation_paused)
    )
    db.refresh(config)
    if (
        (data.automatic_publication_enabled != config.automatic_publication_enabled
         or data.publication_mode != config.publication_mode
         or (data.daily_publication_limit is not None
             and data.daily_publication_limit != config.daily_publication_limit))
        and _publication_submit_in_flight(db)
    ):
        raise HTTPException(
            status_code=409,
            detail="A final Tistory action may already be in flight. Record or reconcile its result before changing publication settings.",
        )
    config.collection_enabled = data.collection_enabled
    config.collection_times = data.collection_times
    config.timezone = "Asia/Seoul"
    config.ai_generation_enabled = data.ai_generation_enabled
    config.ai_generation_times = data.ai_generation_times
    config.ai_generation_support_confirmed = data.ai_generation_support_confirmed
    if data.minimum_recommendation_score is not None:
        config.minimum_recommendation_score = data.minimum_recommendation_score
    if data.source_max_age_hours is not None:
        config.source_max_age_hours = data.source_max_age_hours
    if data.daily_generation_limit is not None:
        config.daily_generation_limit = data.daily_generation_limit
    if data.daily_scheduled_generation_limit is not None:
        config.daily_scheduled_generation_limit = data.daily_scheduled_generation_limit
    if data.daily_publication_limit is not None:
        config.daily_publication_limit = data.daily_publication_limit
    config.automatic_publication_enabled = data.automatic_publication_enabled
    config.publication_mode = data.publication_mode
    config.publication_times = data.publication_times
    db.commit()
    scheduler = getattr(request.app.state, "collection_scheduler", None)
    if scheduler is not None:
        scheduler.refresh()
    return _scheduler_data(request, db)


@router.get("/api/v1/admin/worker-control")
def worker_control_status(db: Annotated[Session, Depends(get_db)]):
    config = ensure_scheduler_config(db)
    db.commit()
    heartbeat = db.get(WorkerHeartbeat, 1)
    return {
        "queue_worker_enabled": config.queue_worker_enabled,
        "queue_state": heartbeat.queue_state if heartbeat else "OFFLINE",
        "checked_at": heartbeat.checked_at.isoformat() if heartbeat and heartbeat.checked_at else None,
        "daily_generation_limit": min(2, config.daily_generation_limit),
        "daily_scheduled_generation_limit": min(1, config.daily_scheduled_generation_limit),
        "daily_automatic_publication_limit": min(3, config.daily_publication_limit),
    }


@router.put("/api/v1/admin/worker-control")
def update_worker_control(data: WorkerControlUpdate, db: Annotated[Session, Depends(get_db)]):
    config = ensure_scheduler_config(db)
    config.queue_worker_enabled = data.queue_worker_enabled
    heartbeat = db.get(WorkerHeartbeat, 1)
    if heartbeat is not None and not data.queue_worker_enabled and heartbeat.queue_state != "WORKING":
        heartbeat.queue_state = "PAUSED"
    db.commit()
    return {"queue_worker_enabled": config.queue_worker_enabled}


@router.post("/api/v1/admin/worker-control/acknowledge-stop")
def acknowledge_worker_stop_route(db: Annotated[Session, Depends(get_db)]):
    from app.services.worker_safety import acknowledge_worker_stop

    try:
        heartbeat = acknowledge_worker_stop(db)
    except WorkerBlocked as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    return {"queue_state": heartbeat.queue_state, "checked_at": heartbeat.checked_at.isoformat()}


@router.post("/api/v1/admin/generation-jobs/{job_id}/approve-for-queue")
def approve_for_queue(job_id: int, db: Annotated[Session, Depends(get_db)]):
    job = db.get(GenerationJob, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="생성 요청을 찾을 수 없다.")
    try:
        approve_generation_job_for_queue(db, job)
    except WorkerBlocked as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    db.commit()
    return {"id": job.id, "approved_for_queue": True}


@router.post("/api/v1/admin/generation-jobs/{job_id}/revoke-queue-approval")
def revoke_queue_approval(job_id: int, db: Annotated[Session, Depends(get_db)]):
    job = db.get(GenerationJob, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="생성 요청을 찾을 수 없다.")
    if job.status != "AWAITING_HOST_CLI":
        raise HTTPException(status_code=409, detail="아직 가져가지 않은 생성 요청만 변경할 수 있다.")
    job.approved_for_queue = False
    job.approved_for_queue_at = None
    db.commit()
    return {"id": job.id, "approved_for_queue": False}


@router.post("/api/v1/admin/generation-jobs/{job_id}/resolve-uncertain")
def resolve_uncertain_generation_job(job_id: int, db: Annotated[Session, Depends(get_db)]):
    job = db.get(GenerationJob, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="생성 요청을 찾을 수 없다.")
    if job.status != "HOST_CLI_RUNNING":
        raise HTTPException(status_code=409, detail="생성 요청이 실행 중 불확실 상태가 아니다.")
    job.status = "FAILED_NO_RETRY"
    job.error_message = "An administrator marked the interrupted request uncertain; no retry was attempted."
    finish_codex_job(db, job, succeeded=False)
    db.commit()
    return {"id": job.id, "status": job.status}


@router.get("/api/v1/admin/codex-status")
def codex_status(db: Session = Depends(get_db)):  # noqa: B008
    cfg = get_settings()
    waiting = db.scalar(select(GenerationJob.id).where(GenerationJob.status == "AWAITING_HOST_CLI").limit(1))
    heartbeat = db.get(WorkerHeartbeat, 1)
    current = False
    if heartbeat and heartbeat.checked_at:
        checked = heartbeat.checked_at.replace(tzinfo=UTC) if heartbeat.checked_at.tzinfo is None else heartbeat.checked_at
        current = (datetime.now(UTC) - checked).total_seconds() < 300
    return {"provider": "official_codex_cli", "worker_configured": len(cfg.worker_token) >= 32,
            "worker_available": bool(current and heartbeat and heartbeat.available),
            "chatgpt_authenticated": bool(current and heartbeat and heartbeat.chatgpt_authenticated),
            "ai_paused": bool(heartbeat and heartbeat.ai_paused),
            "worker_state": heartbeat.state if current and heartbeat else "OFFLINE",
            "status_checked_at": heartbeat.checked_at.isoformat() if heartbeat and heartbeat.checked_at else None,
            "pending_jobs": waiting is not None, "external_ai_api_fallback": False}


@router.get("/api/v1/admin/operational-events")
def operational_events(db: Session = Depends(get_db)):  # noqa: B008
    return [{"id": event.id, "kind": event.kind, "severity": event.severity,
             "related_job_id": event.related_job_id, "status": event.status,
             "occurred_at": event.occurred_at.isoformat(), "details": event.details}
            for event in db.scalars(select(OperationalEvent).order_by(
                OperationalEvent.occurred_at.desc()).limit(200))]


@router.post("/api/v1/admin/operational-events/{event_id}/resolve")
def resolve_operational_event(event_id: int, db: Session = Depends(get_db)):  # noqa: B008
    event = db.get(OperationalEvent, event_id)
    if event is None:
        raise HTTPException(status_code=404, detail="장애 이벤트를 찾을 수 없다.")
    if event.status != "RESOLVED":
        event.status = "RESOLVED"
        event.resolved_at = datetime.now(UTC)
        db.commit()
    return {"id": event.id, "status": event.status, "resolved_at": event.resolved_at.isoformat()}


@router.post("/api/v1/worker/status")
def worker_status(data: WorkerStatusUpdate, db: Annotated[Session, Depends(get_db)]):
    heartbeat = set_worker_status(
        db,
        available=data.available,
        chatgpt_authenticated=data.chatgpt_authenticated,
        error_code=data.error_code,
        queue_state=data.queue_state,
    )
    return {"status": "recorded", "worker_state": heartbeat.state, "ai_paused": heartbeat.ai_paused}


@router.post("/api/v1/worker/claim-next")
def worker_claim_next(db: Session = Depends(get_db)):  # noqa: B008
    try:
        job = claim_codex_job(db)
    except WorkerBlocked as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    if job is None:
        return {"status": "idle"}
    return {"status": "HOST_CLI_RUNNING", "job_id": job.id, "prompt": job.prompt}


@router.get("/api/v1/worker/queue/status")
def worker_queue_status(db: Annotated[Session, Depends(get_db)]):
    config = ensure_scheduler_config(db)
    db.commit()
    heartbeat = db.get(WorkerHeartbeat, 1)
    return {
        "enabled": config.queue_worker_enabled,
        "queue_state": heartbeat.queue_state if heartbeat is not None else "OFFLINE",
        "waiting": db.scalar(
            select(GenerationJob.id)
            .where(GenerationJob.status == "AWAITING_HOST_CLI", GenerationJob.approved_for_queue.is_(True))
            .limit(1)
        ) is not None,
    }


@router.post("/api/v1/worker/queue/claim-next")
def worker_claim_approved_next(db: Session = Depends(get_db)):  # noqa: B008
    try:
        job = claim_approved_codex_job(db)
    except WorkerBlocked as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    if job is None:
        return {"status": "idle"}
    return {"status": "HOST_CLI_RUNNING", "job_id": job.id, "prompt": job.prompt}
