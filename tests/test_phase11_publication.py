"""Phase 11 safety checks use only a loopback browser fixture and in-memory SQLite."""

import json
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.models.article import Article, ArticleStatus
from app.models.records import ArticleSource, PublicationLog, SourceItem, ValidationResult
from app.services.publishing import PublicationBlocked, PublicationMode, PublicationStatus
from app.services.publishing.mock_publication import record_mock_result
from app.services.research.content_checks import check_draft
from scripts.tistory_mock_publication import (
    MockPublicationUncertain,
    submit_mock_publication,
)

URL = "https://github.blog/security/official-update/"


def _draft(body: str) -> SimpleNamespace:
    return SimpleNamespace(
        title="Official security guidance review",
        body_markdown=body,
        seo_description="A careful review of the official security guidance and its practical implications.",
        category="security",
        tags=["security", "official", "guidance", "review", "software"],
        official_sources=[URL],
    )


def test_recommended_body_length_is_warning_not_blocker(db_session_factory):
    with db_session_factory() as db:
        source = SourceItem(source_name="GitHub Blog", title="Official security guidance",
                            url=URL, category="security")
        db.add(source)
        db.flush()
        body = "## Guidance\n\n" + ("careful source review provides useful context for practical readers and improves clear technical writing. " * 70)
        assert len(body) > 3_000
        report = check_draft(db, _draft(body), source, "Official security guidance")
        assert report["quality_warnings"]
        assert report["quality_issues"] == []
        assert report["fact_issues"] == []


def test_edited_draft_is_revalidated_against_current_source(client, db_session_factory):
    body = "## Guidance\n\n" + ("careful source review provides useful context for practical readers and improves clear technical writing. " * 70)
    with db_session_factory() as db:
        source = SourceItem(source_name="GitHub Blog", title="Official security guidance",
                            url=URL, category="security")
        article = Article(title="Official security guidance review", body=body,
                          meta_description=_draft(body).seo_description, category="security",
                          tags=_draft(body).tags, status=ArticleStatus.REVIEW_PENDING)
        db.add_all([source, article])
        db.flush()
        db.add(ArticleSource(article_id=article.id, citation=f"Official security guidance | {URL}"))
        db.add(ValidationResult(article_id=article.id, result="NEEDS_REVIEW", details=json.dumps(
            {"source_url": URL, "source_excerpt": "Official security guidance"}
        )))
        article_id = article.id
        db.commit()
    response = client.put(f"/api/v1/admin/articles/{article_id}", json={"body_markdown": body + " More context."})
    assert response.status_code == 200
    with db_session_factory() as db:
        article = db.get(Article, article_id)
        report = db.scalar(select(ValidationResult).where(ValidationResult.article_id == article_id)
                           .order_by(ValidationResult.id.desc()).limit(1))
        assert article.validation_status == "NEEDS_REVIEW"
        assert json.loads(report.details)["quality_warnings"]
        assert json.loads(report.details)["manuscript_sha256"]
        assert json.loads(report.details)["fact_claims"] == []
        assert any("달라" in issue for issue in json.loads(report.details)["fact_issues"])
        assert article.fact_checked_at is None
    response = client.put(f"/api/v1/admin/articles/{article_id}", json={"official_sources": []})
    assert response.status_code == 200
    with db_session_factory() as db:
        assert db.get(Article, article_id).validation_status == "SOURCE_UNAVAILABLE"


@pytest.mark.parametrize("mode,status", [
    (PublicationMode.AUTO_PRIVATE, PublicationStatus.SIMULATED_PRIVATE_REGISTERED),
    (PublicationMode.AUTO_PUBLIC, PublicationStatus.SIMULATED_PUBLIC_PUBLISHED),
])
def test_mock_results_are_distinct_and_not_retried(db_session_factory, mode, status):
    with db_session_factory() as db:
        article = Article(title="Mock article", status=ArticleStatus.APPROVED,
                          fact_checked_at=datetime.now(UTC),
                          publication_status=PublicationStatus.PUBLISHING.value)
        db.add(article)
        db.flush()
        url = f"http://127.0.0.1/mock-post/{article.id}"
        assert record_mock_result(db, article, mode=mode, url=url, title=article.title) == status
        db.commit()
        assert article.publication_status == status.value
        assert db.scalar(select(PublicationLog).where(PublicationLog.article_id == article.id)).outcome == status.value
        with pytest.raises(PublicationBlocked):
            record_mock_result(db, article, mode=mode, url=url, title=article.title)


def test_mock_recording_rejects_production_and_remote_url(db_session_factory, monkeypatch):
    with db_session_factory() as db:
        article = Article(title="Mock article", status=ArticleStatus.APPROVED,
                          fact_checked_at=datetime.now(UTC),
                          publication_status=PublicationStatus.PUBLISHING.value)
        db.add(article)
        db.flush()
        with pytest.raises(PublicationBlocked):
            record_mock_result(db, article, mode=PublicationMode.AUTO_PUBLIC,
                               url="https://example.tistory.com/mock-post/1", title=article.title)
        monkeypatch.setenv("APP_ENV", "production")
        get_settings.cache_clear()
        with pytest.raises(PublicationBlocked):
            record_mock_result(db, article, mode=PublicationMode.AUTO_PUBLIC,
                               url="http://127.0.0.1/mock-post/1", title=article.title)


def test_playwright_mock_editor_private_and_public(monkeypatch):
    playwright_api = pytest.importorskip("playwright.sync_api")
    monkeypatch.setenv("APP_ENV", "test")
    payload = SimpleNamespace(title="Mock post", body_html="<h2>Body</h2>",
                              category="security", tags=("one", "two"))
    editor = """<!doctype html><body data-blogpilot-mock="1">
      <input data-testid="title"><textarea data-testid="body"></textarea>
      <input data-testid="category"><input data-testid="tags">
      <button data-testid="complete" onclick="document.querySelector('#dialog').hidden=false">Complete</button>
      <section id="dialog" hidden><select data-testid="visibility"><option value="private">Private</option>
      <option value="public">Public</option></select>
      <button data-testid="publish" onclick="document.querySelector('#result').hidden=false">Publish</button></section>
      <section id="result" hidden><a data-testid="result-url" href="http://127.0.0.1/mock-post/1">Result</a>
      <span data-testid="result-title">Mock post</span></section></body>"""
    with playwright_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, chromium_sandbox=False)
        try:
            page = browser.new_page()
            page.route("http://127.0.0.1/mock-editor", lambda route: route.fulfill(status=200, body=editor))
            page.route("http://127.0.0.1/mock-post/1", lambda route: route.fulfill(status=200,
                       body="<h1>Mock post</h1>"))
            for mode in (PublicationMode.AUTO_PRIVATE, PublicationMode.AUTO_PUBLIC):
                page.goto("http://127.0.0.1/mock-editor")
                result = submit_mock_publication(page, payload, mode)
                assert result.mode == mode
                assert result.title == payload.title
            page.goto("http://127.0.0.1/mock-editor")
            page.get_by_test_id("result-title").evaluate("node => node.textContent = 'Wrong title'")
            with pytest.raises(MockPublicationUncertain):
                submit_mock_publication(page, payload, PublicationMode.AUTO_PUBLIC)
            page.goto("http://127.0.0.1/mock-editor")
            monkeypatch.setenv("APP_ENV", "production")
            with pytest.raises(RuntimeError, match="test-only"):
                submit_mock_publication(page, payload, PublicationMode.AUTO_PUBLIC)
        finally:
            browser.close()
