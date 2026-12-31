from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Annotated
from urllib.parse import urlparse

import httpx
from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.article import Article, ArticleStatus
from app.models.records import (
    ArticleSource,
    GenerationJob,
    LegacyPost,
    SourceItem,
    ValidationResult,
)
from app.schemas.content import (
    ArticleResponse,
    GenerationJobComplete,
    GenerationJobCreate,
    GenerationJobResponse,
    LegacyCsvImport,
    LegacyPostCreate,
    ManualArticleCreate,
    ManualSourceCreate,
    SourceItemResponse,
)
from app.services.article_history import record_article_history
from app.services.research.correction import (
    claim_single_correction,
    complete_single_correction,
    fail_single_correction,
)
from app.services.research.feeds import FEEDS, collect_feeds, seed_feeds
from app.services.research.generation import (
    complete_generation_job,
    request_generation_job,
)
from app.services.research.recommendations import (
    import_legacy_csv,
    normalize_title,
    normalize_url,
    recommendation_data,
    source_duplicate_check,
)
from app.services.worker_safety import (
    WorkerBlocked,
    claim_codex_job,
    finish_codex_job,
    source_has_codex_reservation,
)

router = APIRouter()


def _recent(item: SourceItem) -> bool:
    if item.published_at is None:
        return False
    published = item.published_at.replace(tzinfo=UTC) if item.published_at.tzinfo is None else item.published_at
    now = datetime.now(UTC)
    return now - timedelta(hours=72) <= published <= now


def _source_data(item: SourceItem, db: Session | None = None) -> dict:
    recommendation = recommendation_data(db, item) if db is not None else {
        "recommendation_score": 0, "score_breakdown": {}, "recommendation_reasons": [],
        "duplicate_blocked": False, "duplicate_reasons": [], "potential_duplicate": False,
        "similar_title": "", "similarity": None, "generation_status": "미확인",
    }
    return {
        "id": item.id,
        "source_name": item.source_name,
        "title": item.title,
        "url": item.url,
        "published_at": item.published_at,
        "collected_at": item.collected_at,
        "summary": item.summary,
        "category": item.category,
        "recent_72h": _recent(item),
        **recommendation,
    }


def _article_data(article: Article) -> dict:
    return {
        "id": article.id,
        "title": article.title,
        "meta_description": article.meta_description,
        "category": article.category,
        "tags": article.tags,
        "status": article.status.value,
        "validation_status": article.validation_status,
        "generated_at": article.generated_at,
    }


def _job_data(job: GenerationJob) -> dict:
    return {
        "id": job.id,
        "status": job.status,
        "created_at": job.created_at,
        "source_item_id": job.source_item_id,
        "error_message": job.error_message,
    }


def _approved_manual_source(source_name: str, url: str) -> bool:
    host = (urlparse(url).hostname or "").lower().rstrip(".")
    return any(source.name == source_name and host in source.allowed_hosts for source in FEEDS)


def _approved_article_citation(url: str) -> bool:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower().rstrip(".")
    allowed = {host for source in FEEDS for host in source.allowed_hosts}
    allowed.add("fastapi.tiangolo.com")
    try:
        valid_port = parsed.port in {None, 443}
    except ValueError:
        valid_port = False
    return (
        parsed.scheme == "https"
        and host in allowed
        and valid_port
        and not parsed.username
        and not parsed.password
    )


def _sources(db: Session, limit: int = 50) -> list[SourceItem]:
    items = list(db.scalars(select(SourceItem).order_by(SourceItem.published_at.desc(), SourceItem.id.desc()).limit(limit)))
    def order(item: SourceItem) -> tuple[bool, float]:
        moment = item.published_at or item.collected_at
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=UTC)
        return (not _recent(item), -moment.timestamp())

    return sorted(items, key=order)


@router.get("/api/v1/sources", response_model=list[SourceItemResponse])
def source_list(
    db: Annotated[Session, Depends(get_db)],
    sort: str = Query(default="recommended", pattern="^(recommended|latest|source|category)$"),
    period: str = Query(default="all", pattern="^(24h|72h|all)$"),
    source: str | None = None,
    category: str | None = None,
):
    seed_feeds(db)
    items = _sources(db, limit=500)
    now = datetime.now(UTC)
    result = []
    for item in items:
        if source and item.source_name != source:
            continue
        if category and item.category != category:
            continue
        moment = item.published_at or item.collected_at
        moment = moment.replace(tzinfo=UTC) if moment.tzinfo is None else moment.astimezone(UTC)
        if period != "all" and now - moment > timedelta(hours=24 if period == "24h" else 72):
            continue
        data = _source_data(item, db)
        if data["duplicate_blocked"]:
            continue
        result.append((item, data))
    def timestamp(item: SourceItem) -> float:
        moment = item.published_at or item.collected_at
        moment = moment.replace(tzinfo=UTC) if moment.tzinfo is None else moment.astimezone(UTC)
        return moment.timestamp()
    if sort == "recommended":
        result.sort(key=lambda pair: (-pair[1]["recommendation_score"], -timestamp(pair[0])))
    elif sort == "latest":
        result.sort(key=lambda pair: -timestamp(pair[0]))
    elif sort == "source":
        result.sort(key=lambda pair: (pair[0].source_name.casefold(), pair[0].title.casefold()))
    else:
        result.sort(key=lambda pair: (pair[0].category.casefold(), pair[0].title.casefold()))
    return [data for _, data in result]


@router.get("/api/v1/sources/{item_id}", response_model=SourceItemResponse)
def source_detail(item_id: int, db: Annotated[Session, Depends(get_db)]):
    item = db.get(SourceItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="소재를 찾을 수 없다.")
    return _source_data(item, db)


@router.post("/api/v1/sources/collect")
def source_collect(db: Annotated[Session, Depends(get_db)]):
    return {"status": "completed", **collect_feeds(db)}


@router.post("/api/v1/sources/manual", response_model=SourceItemResponse, status_code=201)
def add_manual_source(data: ManualSourceCreate, db: Annotated[Session, Depends(get_db)]):
    url = str(data.url)
    if not _approved_manual_source(data.source_name, url):
        raise HTTPException(status_code=422, detail="등록된 공식 출처 도메인만 소재로 추가할 수 있다.")
    normalized_url = normalize_url(url)
    if any(normalize_url(existing) == normalized_url for existing in db.scalars(select(SourceItem.url))):
        raise HTTPException(status_code=409, detail="이미 수집한 원본 URL이다.")
    item = SourceItem(
        source_name=data.source_name,
        title=data.title.strip(),
        url=url,
        published_at=data.published_at,
        collected_at=datetime.now(UTC),
        summary=data.summary.strip(),
        category=data.category.strip(),
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return _source_data(item, db)


@router.post("/api/v1/legacy-posts", status_code=201)
def add_legacy_post(data: LegacyPostCreate, db: Annotated[Session, Depends(get_db)]):
    url = str(data.url)
    normalized_url = normalize_url(url)
    if not normalized_url:
        raise HTTPException(status_code=422, detail="유효한 HTTP(S) URL을 입력해야 한다.")
    if db.scalar(select(LegacyPost.id).where(LegacyPost.normalized_url == normalized_url)):
        raise HTTPException(status_code=409, detail="기존 게시글 URL이 이미 등록되어 있다.")
    post = LegacyPost(
        title=data.title.strip(), url=url, normalized_title=normalize_title(data.title),
        normalized_url=normalized_url,
    )
    db.add(post)
    db.commit()
    db.refresh(post)
    return {"id": post.id, "title": post.title, "url": post.url}


@router.post("/api/v1/legacy-posts/import")
def legacy_post_csv_import(data: LegacyCsvImport, db: Annotated[Session, Depends(get_db)]):
    return import_legacy_csv(db, data.csv_text)


@router.post("/api/v1/generation-jobs", response_model=GenerationJobResponse, status_code=201)
def create_generation_job(data: GenerationJobCreate, db: Annotated[Session, Depends(get_db)]):
    source = db.get(SourceItem, data.source_item_id)
    if source is None:
        raise HTTPException(status_code=404, detail="소재를 찾을 수 없다.")
    if source_duplicate_check(db, source)["duplicate_blocked"]:
        raise HTTPException(status_code=409, detail="이미 생성했거나 기존 콘텐츠와 중복되는 소재다.")
    if source_has_codex_reservation(db, source.id):
        raise HTTPException(status_code=409, detail="이 소재로 Codex 생성 요청을 이미 등록했다.")
    pending = db.scalar(select(GenerationJob.id).where(
        GenerationJob.source_item_id == data.source_item_id,
    ).limit(1))
    if pending is not None:
        raise HTTPException(status_code=409, detail="이 소재의 생성 요청이 이미 존재한다.")
    try:
        with httpx.Client(timeout=httpx.Timeout(10.0), follow_redirects=False) as client:
            job = request_generation_job(db, data.source_item_id, client=client)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(status_code=502, detail=f"공식 원문을 확인하지 못했다 ({type(exc).__name__}).") from exc
    return _job_data(job)


@router.get("/api/v1/generation-jobs/{job_id}", response_model=GenerationJobResponse)
def generation_job_detail(job_id: int, db: Annotated[Session, Depends(get_db)]):
    job = db.get(GenerationJob, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="생성 요청을 찾을 수 없다.")
    return _job_data(job)


@router.post("/api/v1/generation-jobs/{job_id}/claim")
def claim_generation_job(job_id: int, db: Annotated[Session, Depends(get_db)]):
    try:
        job = claim_codex_job(db, job_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except WorkerBlocked as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    return {"job_id": job.id, "status": job.status, "prompt": job.prompt}


@router.post("/api/v1/generation-jobs/{job_id}/fail")
def fail_generation_job(job_id: int, db: Annotated[Session, Depends(get_db)]):
    job = db.get(GenerationJob, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="생성 요청을 찾을 수 없다.")
    if job.status != "HOST_CLI_RUNNING":
        raise HTTPException(status_code=409, detail="생성 요청이 호스트 Codex CLI에서 실행 중이 아니다.")
    job.status = "FAILED_NO_RETRY"
    job.error_message = "The manual host CLI run failed. Create a new request after reviewing the failure."
    finish_codex_job(db, job, succeeded=False)
    db.commit()
    return _job_data(job)


@router.post("/api/v1/generation-jobs/{job_id}/complete")
def generation_job_complete(
    job_id: int, data: GenerationJobComplete, db: Annotated[Session, Depends(get_db)]
):
    try:
        job, article = complete_generation_job(db, job_id, data.output)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    finish_codex_job(
        db,
        job,
        succeeded=job.status in {"REVIEW_PENDING", "SUCCEEDED"} and article is not None,
    )
    db.commit()
    return {"job": _job_data(job), "article": _article_data(article) if article else None}


@router.post("/api/v1/worker/generation-jobs/{job_id}/correction/claim")
def claim_generation_correction(job_id: int, db: Annotated[Session, Depends(get_db)]):
    correction = claim_single_correction(db, job_id)
    return correction or {"status": "not_eligible"}


@router.post("/api/v1/worker/generation-jobs/{job_id}/correction/complete")
def complete_generation_correction(
    job_id: int, data: GenerationJobComplete, db: Annotated[Session, Depends(get_db)]
):
    try:
        job, article, approved = complete_single_correction(db, job_id, data.output)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"job": _job_data(job), "article": _article_data(article), "automatically_approved": approved}


@router.post("/api/v1/worker/generation-jobs/{job_id}/correction/fail")
def fail_generation_correction(job_id: int, db: Annotated[Session, Depends(get_db)]):
    if not fail_single_correction(db, job_id):
        raise HTTPException(status_code=409, detail="No unconsumed correction attempt exists")
    return {"status": "review_pending", "automatic_retry": False}


@router.get("/api/v1/articles", response_model=list[ArticleResponse])
def article_list(db: Annotated[Session, Depends(get_db)]):
    articles = db.scalars(select(Article).order_by(Article.created_at.desc()).limit(100))
    return [_article_data(article) for article in articles]


@router.post("/api/v1/articles/manual", response_model=ArticleResponse, status_code=201)
def add_manual_article(data: ManualArticleCreate, db: Annotated[Session, Depends(get_db)]):
    if any(not _approved_article_citation(url) for url in data.official_sources):
        raise HTTPException(status_code=422, detail="등록된 공식 출처의 HTTPS 링크만 인용할 수 있다.")
    article = Article(
        title=data.title.strip(),
        body=data.body_markdown,
        meta_description=data.seo_description.strip(),
        category=data.category.strip(),
        tags=data.tags,
        status=ArticleStatus.REVIEW_PENDING,
        validation_status="MANUAL_REVIEW_REQUIRED",
    )
    db.add(article)
    db.flush()
    db.add_all(
        ArticleSource(article_id=article.id, citation=f"{urlparse(url).hostname} | {url}")
        for url in data.official_sources
    )
    record_article_history(db, article, "CREATED")
    db.commit()
    db.refresh(article)
    return _article_data(article)


@router.get("/api/v1/articles/{article_id}")
def article_detail(article_id: int, db: Annotated[Session, Depends(get_db)]):
    article = db.get(Article, article_id)
    if article is None:
        raise HTTPException(status_code=404, detail="게시글을 찾을 수 없다.")
    citations = list(db.scalars(select(ArticleSource.citation).where(ArticleSource.article_id == article.id)))
    validations = list(db.scalars(select(ValidationResult).where(ValidationResult.article_id == article.id)))
    return {
        **_article_data(article),
        "body_markdown": article.body,
        "official_sources": citations,
        "validation_details": [item.details for item in validations],
    }


@router.get("/sources/{item_id}", response_class=HTMLResponse)
def source_page(request: Request, item_id: int, db: Annotated[Session, Depends(get_db)]):
    item = db.get(SourceItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="소재를 찾을 수 없다.")
    return request.app.state.templates.TemplateResponse(
        request=request,
        name="source_detail.html",
        context={"source": item, "recommendation": recommendation_data(db, item), "recent_72h": _recent(item), "csrf_token": request.state.csrf_token},
    )


@router.post("/sources/collect")
def collect_from_dashboard(db: Annotated[Session, Depends(get_db)]):
    result = collect_feeds(db)
    return RedirectResponse(
        url=(
            f"/?collection=complete&added={result['added']}&duplicates={result['duplicates']}"
            f"&skipped={result['skipped']}&failures={result['failures']}"
        ),
        status_code=303,
    )


@router.post("/sources/manual")
def manual_source_from_dashboard(
    source_name: Annotated[str, Form()],
    title: Annotated[str, Form()],
    url: Annotated[str, Form()],
    db: Annotated[Session, Depends(get_db)],
    published_at: Annotated[str, Form()] = "",
    summary: Annotated[str, Form()] = "",
    category: Annotated[str, Form()] = "기술",
):
    try:
        data = ManualSourceCreate(
            source_name=source_name,
            title=title,
            url=url,
            published_at=datetime.fromisoformat(published_at) if published_at else None,
            summary=summary,
            category=category,
        )
        item = add_manual_source(data, db)
    except (ValueError, HTTPException):
        return RedirectResponse(url="/?error=invalid_manual_source", status_code=303)
    return RedirectResponse(url=f"/sources/{item['id']}", status_code=303)


@router.post("/sources/{item_id}/generate")
def request_from_dashboard(item_id: int):
    return RedirectResponse(url=f"/generation-jobs/new?source_item_id={item_id}", status_code=303)


@router.get("/generation-jobs/new", response_class=HTMLResponse)
def generation_request_page(
    request: Request, source_item_id: int, db: Annotated[Session, Depends(get_db)]
):
    item = db.get(SourceItem, source_item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="소재를 찾을 수 없다.")
    return request.app.state.templates.TemplateResponse(
        request=request,
        name="generation_request.html",
        context={"source": item, "csrf_token": request.state.csrf_token},
    )


@router.post("/generation-jobs/new")
def create_from_dashboard(
    source_item_id: Annotated[int, Form()], db: Annotated[Session, Depends(get_db)]
):
    try:
        source = db.get(SourceItem, source_item_id)
        if source is None:
            raise LookupError("source not found")
        if source_duplicate_check(db, source)["duplicate_blocked"]:
            return RedirectResponse(url=f"/sources/{source_item_id}?generation=duplicate", status_code=303)
        if source_has_codex_reservation(db, source_item_id):
            return RedirectResponse(url=f"/sources/{source_item_id}?generation=duplicate", status_code=303)
        pending = db.scalar(select(GenerationJob.id).where(
            GenerationJob.source_item_id == source_item_id,
            GenerationJob.status.in_(
                ["AWAITING_HOST_CLI", "HOST_CLI_RUNNING", "REVIEW_PENDING", "SUCCEEDED"]
            ),
        ).limit(1))
        if pending is not None:
            return RedirectResponse(url=f"/generation-jobs/{pending}", status_code=303)
        with httpx.Client(timeout=httpx.Timeout(10.0), follow_redirects=False) as client:
            job = request_generation_job(db, source_item_id, client=client)
    except (LookupError, httpx.HTTPError, ValueError):
        return RedirectResponse(url=f"/sources/{source_item_id}?generation=failed", status_code=303)
    return RedirectResponse(url=f"/generation-jobs/{job.id}", status_code=303)


@router.get("/generation-jobs/{job_id}", response_class=HTMLResponse)
def generation_job_page(request: Request, job_id: int, db: Annotated[Session, Depends(get_db)]):
    job = db.get(GenerationJob, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="생성 요청을 찾을 수 없다.")
    source = db.get(SourceItem, job.source_item_id) if job.source_item_id else None
    return request.app.state.templates.TemplateResponse(
        request=request,
        name="generation_job.html",
        context={"job": job, "source": source, "csrf_token": request.state.csrf_token},
    )


@router.get("/articles", response_class=HTMLResponse)
def article_page(request: Request, db: Annotated[Session, Depends(get_db)]):
    articles = list(db.scalars(select(Article).order_by(Article.created_at.desc()).limit(100)))
    return request.app.state.templates.TemplateResponse(
        request=request,
        name="articles.html",
        context={"articles": articles},
    )


@router.get("/legacy-posts", response_class=HTMLResponse)
def legacy_posts_page(request: Request, db: Annotated[Session, Depends(get_db)]):
    posts = list(db.scalars(select(LegacyPost).order_by(LegacyPost.created_at.desc()).limit(200)))
    return request.app.state.templates.TemplateResponse(
        request=request,
        name="legacy_posts.html",
        context={"posts": posts, "csrf_token": request.state.csrf_token},
    )


@router.get("/articles/{article_id}", response_class=HTMLResponse)
def article_preview_page(
    request: Request, article_id: int, db: Annotated[Session, Depends(get_db)]
):
    article = db.get(Article, article_id)
    if article is None:
        raise HTTPException(status_code=404, detail="게시글을 찾을 수 없다.")
    citations = list(db.scalars(select(ArticleSource.citation).where(ArticleSource.article_id == article.id)))
    validations = list(db.scalars(select(ValidationResult).where(ValidationResult.article_id == article.id)))
    return request.app.state.templates.TemplateResponse(
        request=request,
        name="article_preview.html",
        context={"article": article, "citations": citations, "validations": validations, "csrf_token": request.state.csrf_token},
    )
