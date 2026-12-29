import json
from datetime import UTC, datetime

import httpx
from sqlalchemy import select

from app.models.article import Article, ArticleStatus
from app.models.records import (
    ArticleSource,
    FeedSource,
    GenerationJob,
    PublicationLog,
    SourceItem,
    ValidationResult,
)
from app.services.auto_queue import process_approved_job_once
from app.services.publishing import ManualPublisher, PublicationMode, PublicationStatus
from app.services.publishing.mock_publication import record_mock_result
from app.services.research.automation import run_generation_once
from app.services.research.feeds import FEEDS, collect_feeds, seed_feeds
from app.services.research.generation import request_generation_job
from app.services.scheduler import ensure_scheduler_config, run_collection_once
from app.services.worker_safety import set_worker_status


class PipelineFixtureProvider:
    status = "mock"

    def __init__(self, source_url: str, category: str):
        self.source_url = source_url
        self.category = category
        self.calls = 0

    def generate(self, _prompt: str) -> str:
        self.calls += 1
        claim = "Operators should verify the official Linux server security release before applying updates."
        return json.dumps(
            {
                "title": "Linux server security release validation for operators",
                "seo_description": "Verify official Linux server security release details before applying updates.",
                "category": self.category,
                "tags": ["Linux", "Server", "Security", "Kubernetes", "Updates"],
                "body_markdown": (
                    "Linux server security release validation for operators explains how to compare a source notice with a maintained environment before package changes. "
                    "Record installed versions, service ownership, the maintenance window, and a rollback point. "
                    "## Verify the source\n\n"
                    + claim
                    + "\n\n## Plan a safe update\n\n"
                    "Review affected components separately; a host package change does not establish that every service is vulnerable. "
                    "Apply updates in a controlled test environment, inspect logs, and verify expected health checks. "
                    "Keep the vendor reference with the change record so another operator can repeat the review.\n\n"
                    f"Official source: [{self.source_url}]({self.source_url})"
                ),
                "official_sources": [self.source_url],
                "fact_claims": [{"claim": claim, "source_quote": claim}],
            },
            ensure_ascii=False,
        )


def test_mock_continuous_pipeline_from_feed_to_simulated_private_result(
    db_session_factory, monkeypatch
):
    from app.services.research import auto_approval

    monkeypatch.setattr(
        auto_approval,
        "get_settings",
        lambda: type("Settings", (), {"auto_approval_enabled": True})(),
    )
    now = datetime(2026, 12, 29, 9, 0, tzinfo=UTC)
    claim = "Operators should verify the official Linux server security release before applying updates."
    feed_origins = {str(httpx.URL(FEEDS[0].url)): 0}

    def transport(request: httpx.Request) -> httpx.Response:
        host = request.url.host
        feed_index = feed_origins.get(str(request.url))
        if feed_index is not None:
            recent_entry = feed_index == 0
            title = (
                "Linux server security release Kubernetes CVE vulnerability updates"
                if recent_entry
                else f"General product announcement {host}"
            )
            published = "Tue, 29 Dec 2026 08:00:00 GMT" if recent_entry else "Wed, 23 Dec 2026 08:00:00 GMT"
            summary = "Official Linux server security release and Kubernetes updates." if recent_entry else "General product information."
            body = (
                "<rss><channel><item>"
                f"<title>{title}</title>"
                f"<link>https://{host}/2026/12/29/security-release</link>"
                f"<pubDate>{published}</pubDate>"
                f"<description>{summary}</description>"
                "</item></channel></rss>"
            )
            return httpx.Response(200, request=request, text=body, headers={"content-type": "application/rss+xml"})
        page = f"<html><title>Official release</title><body>{claim} Official source excerpt.</body></html>"
        return httpx.Response(200, request=request, text=page, headers={"content-type": "text/html"})

    with db_session_factory() as db:
        config = ensure_scheduler_config(db)
        config.collection_enabled = True
        config.ai_generation_enabled = True
        config.ai_generation_support_confirmed = True
        config.queue_worker_enabled = True
        config.publisher_auto_queue_enabled = True
        config.automatic_approval_enabled = True
        config.automatic_approval_initialized = True
        config.automation_paused = False
        set_worker_status(db, available=True, chatgpt_authenticated=True, now=now)
        seed_feeds(db)
        for feed in db.query(FeedSource).all():
            feed.enabled = feed.url == FEEDS[0].url
        db.commit()

        with httpx.Client(transport=httpx.MockTransport(transport)) as client:
            collection = run_collection_once(
                db,
                slot_key="collection:continuous:2026-12-29:06:00",
                scheduled_for=now,
                collect_fn=lambda session: collect_feeds(session, client=client, now=now),
            )
            assert collection["status"] == "SUCCEEDED", collection
            assert collection["added"] > 0

            generation = run_generation_once(
                db,
                slot_key="generation:continuous:2026-12-29:09:00",
                scheduled_for=now,
                now=now,
                request_fn=lambda session, source_id, *, now: request_generation_job(
                    session, source_id, client=client, now=now
                ),
            )

        assert generation["status"] == "SUCCEEDED"
        job_id = generation["job_id"]
        job = db.get(GenerationJob, job_id)
        source = db.get(SourceItem, job.source_item_id)
        provider = PipelineFixtureProvider(source.url, source.category)
        set_worker_status(
            db, available=True, chatgpt_authenticated=True
        )
        generated = process_approved_job_once(db, provider)

        assert provider.calls == 1
        assert generated["status"] == "REVIEW_PENDING"
        article = db.get(Article, generated["article_id"])
        validation = db.scalar(
            select(ValidationResult).where(ValidationResult.article_id == article.id)
        )
        assert article.status == ArticleStatus.APPROVED, validation.details
        assert article.fact_checked_at is None
        assert article.publication_status == PublicationStatus.PUBLISHING.value
        details = json.loads(validation.details)
        assert details["automatic_approval"]["human_fact_check_recorded"] is False
        assert details["publisher_queue"]["status"] == "QUEUED_FOR_ATTENDED_EDITOR_INPUT"
        assert db.scalar(select(ArticleSource.id).where(ArticleSource.article_id == article.id))

        editor = ManualPublisher().prepare(article, [source.url])
        assert "<h2>" in editor.body_html and source.url in editor.body_html
        simulated = record_mock_result(
            db,
            article,
            mode=PublicationMode.AUTO_PRIVATE,
            url="http://127.0.0.1/mock-post/1",
            title=article.title,
            now=now,
        )
        db.commit()
        assert simulated == PublicationStatus.SIMULATED_PRIVATE_REGISTERED
        assert article.publication_status != PublicationStatus.PUBLISHED.value
        assert db.scalar(
            select(PublicationLog.id).where(
                PublicationLog.article_id == article.id,
                PublicationLog.outcome == PublicationStatus.SIMULATED_PRIVATE_REGISTERED.value,
            )
        )
