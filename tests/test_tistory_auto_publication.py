"""Playwright publication-mode tests use only a loopback editor fixture."""

import pytest
from playwright.sync_api import sync_playwright
from pydantic import ValidationError

from app.core.config import Settings
from app.models.article import Article, ArticleStatus
from app.models.records import SchedulerConfig
from app.schemas.operations import SchedulerUpdate
from app.services.publishing import PublicationMode
from app.services.publishing.automatic import queue_scheduled_publication_once
from scripts.tistory_playwright import (
    PublicationResultUncertain,
    TistorySessionRequired,
    publish_official_editor,
)


@pytest.fixture
def page():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, chromium_sandbox=False)
        try:
            yield browser.new_page()
        finally:
            browser.close()


@pytest.mark.parametrize(
    ("mode", "expected_status", "visibility"),
    [
        (PublicationMode.AUTO_PRIVATE, "PRIVATE_REGISTERED", "private"),
        (PublicationMode.AUTO_PUBLIC, "PUBLISHED", "public"),
    ],
)
def test_visible_editor_publication_submits_once_and_verifies_mode(
    page, mode, expected_status, visibility
):
    page.set_content(
        """<main>
        <button>\uC644\uB8CC</button>
        <section role="dialog" hidden>
          <label><input type="radio" name="visibility" value="private">\uBE44\uACF5\uAC1C</label>
          <label><input type="radio" name="visibility" value="public">\uACF5\uAC1C</label>
          <button>\uBC1C\uD589</button>
        </section>
        <div id="result" hidden><p>\uBC1C\uD589 \uC644\uB8CC</p>
          <a href="https://fixture.tistory.com/23">\uAE00 \uBCF4\uAE30</a>
          <span class="result-title">Validation article</span>
        </div>
        <script>
        let submissions = 0;
        document.querySelector('main > button').onclick = () => document.querySelector('[role=dialog]').hidden = false;
        document.querySelector('[role=dialog] button').onclick = () => {
          submissions += 1;
          document.querySelector('[role=dialog]').hidden = true;
          document.querySelector('#result').hidden = false;
        };
        window.submissionCount = () => submissions;
        </script></main>"""
    )
    payload = type("Payload", (), {"title": "Validation article"})()
    verified = lambda url, title: (url, title)

    result = publish_official_editor(page, payload, mode, verify_public=verified)

    assert result.status == expected_status
    assert result.title == "Validation article"
    assert result.url == "https://fixture.tistory.com/23"
    assert page.locator(f'input[name="visibility"][value="{visibility}"]').is_checked()
    assert page.evaluate("window.submissionCount()") == 1


def test_draft_mode_uses_draft_action_without_publication_submit(page):
    page.set_content(
        """<main><button id="draft">\uC784\uC2DC\uC800\uC7A5</button>
        <p id="saved" hidden>\uC784\uC2DC\uC800\uC7A5\uB418\uC5C8\uC2B5\uB2C8\uB2E4</p>
        <script>document.querySelector('#draft').onclick = () => document.querySelector('#saved').hidden = false;</script>
        </main>"""
    )
    payload = type("Payload", (), {"title": "Validation article"})()

    result = publish_official_editor(page, payload, PublicationMode.AUTO_DRAFT)

    assert result.status == "DRAFT_SAVED"
    assert result.url == ""


def test_auth_expiry_stops_before_any_publish_click(page):
    page.route(
        "https://www.tistory.com/auth/login",
        lambda route: route.fulfill(body="<main><p>login</p><button>\uC644\uB8CC</button></main>"),
    )
    page.goto("https://www.tistory.com/auth/login")
    payload = type("Payload", (), {"title": "Validation article"})()

    with pytest.raises(TistorySessionRequired):
        publish_official_editor(page, payload, PublicationMode.AUTO_PUBLIC)


def test_missing_result_after_final_click_is_uncertain_and_never_retried(page):
    page.set_content(
        """<main><button>\uC644\uB8CC</button>
        <section role="dialog" hidden><label><input type="radio" name="visibility" value="public">\uACF5\uAC1C</label>
        <button>\uBC1C\uD589</button></section>
        <script>
        document.querySelector('main > button').onclick = () => document.querySelector('[role=dialog]').hidden = false;
        document.querySelector('[role=dialog] button').onclick = () => document.querySelector('[role=dialog]').hidden = true;
        </script></main>"""
    )
    payload = type("Payload", (), {"title": "Validation article"})()

    with pytest.raises(PublicationResultUncertain):
        publish_official_editor(page, payload, PublicationMode.AUTO_PUBLIC, verify_public=lambda *_: None)


def test_publication_automation_settings_default_to_disabled_and_persist(db_session_factory):
    with db_session_factory() as db:
        config = SchedulerConfig(id=1)
        db.add(config)
        db.commit()
        assert config.automatic_publication_enabled is False
        assert config.publication_mode == "MANUAL"
        assert config.publication_times == ["10:00"]

        config.automatic_publication_enabled = True
        config.publication_mode = "AUTO_PRIVATE"
        config.publication_times = ["09:30", "18:00"]
        db.commit()
        db.expire_all()
        loaded = db.get(SchedulerConfig, 1)
        assert loaded.automatic_publication_enabled is True
        assert loaded.publication_mode == "AUTO_PRIVATE"
        assert loaded.publication_times == ["09:30", "18:00"]


def test_publication_schedule_requires_an_automatic_mode_when_enabled():
    data = SchedulerUpdate(
        collection_enabled=False,
        collection_times=["06:00"],
        automatic_publication_enabled=True,
        publication_mode="AUTO_PUBLIC",
        publication_times=["12:00"],
    )
    assert data.automatic_publication_enabled is True
    assert data.publication_mode == "AUTO_PUBLIC"
    assert data.publication_times == ["12:00"]
    with pytest.raises(ValidationError):
        SchedulerUpdate(
            collection_enabled=False,
            collection_times=["06:00"],
            automatic_publication_enabled=True,
            publication_mode="MANUAL",
        )


def test_auto_publish_is_an_explicit_host_gate_and_off_by_default():
    assert Settings().auto_publish is False
    assert Settings(auto_publish=True).auto_publish is True


def test_scheduled_publication_queues_one_eligible_article_and_enforces_daily_limit(
    db_session_factory, monkeypatch
):
    from datetime import UTC, datetime

    from app.core.config import get_settings

    monkeypatch.setenv("AUTO_PUBLISH", "true")
    get_settings.cache_clear()
    current = datetime(2026, 12, 30, 1, 0, tzinfo=UTC)
    scheduled_for = datetime(2026, 12, 30, 10, 0, tzinfo=UTC)
    try:
        with db_session_factory() as db:
            db.add(SchedulerConfig(
                id=1,
                automatic_publication_enabled=True,
                publication_mode="AUTO_PRIVATE",
                daily_publication_limit=1,
            ))
            article = Article(
                title="Approved draft",
                body="Verified body",
                status=ArticleStatus.APPROVED,
                validation_status="PASSED",
                fact_checked_at=current,
            )
            db.add(article)
            db.commit()
            article_id = article.id

            result = queue_scheduled_publication_once(
                db, slot_key="publication:2026-12-30:10:00", scheduled_for=scheduled_for, now=current
            )
            assert result == {"status": "QUEUED", "article_id": article_id, "mode": "AUTO_PRIVATE"}
            assert db.get(Article, article_id).publication_status == "PUBLISHING"
            assert queue_scheduled_publication_once(
                db, slot_key="publication:2026-12-30:10:00", scheduled_for=scheduled_for, now=current
            )["status"] == "DUPLICATE"
            db.get(Article, article_id).publication_status = "PRIVATE_REGISTERED"
            db.add(Article(
                title="Second approved draft",
                body="Verified body",
                status=ArticleStatus.APPROVED,
                validation_status="PASSED",
                fact_checked_at=current,
            ))
            db.commit()
            assert queue_scheduled_publication_once(
                db, slot_key="publication:2026-12-30:18:00", scheduled_for=scheduled_for, now=current
            )["status"] == "LIMIT_REACHED"
    finally:
        get_settings.cache_clear()


def test_host_worker_routes_automatic_result_and_keeps_manual_path_distinct(monkeypatch):
    import scripts.run_tistory_publisher as worker
    import scripts.tistory_playwright as browser

    calls = []
    responses = [{
        "status": "PUBLISHING",
        "article_id": 42,
        "title": "Fixture article",
        "body_html": "<p>body</p>",
        "category": "Technology",
        "tags": ["fixture"],
        "publication_mode": "AUTO_PRIVATE",
    }]

    def api(path, *, method="POST", data=None):
        calls.append((path, data))
        if path.endswith("claim-next"):
            return responses[0]
        return {"status": "recorded"}

    monkeypatch.setattr(worker, "api_call", api)
    monkeypatch.setattr(worker, "report_state", lambda *args, **kwargs: None)
    monkeypatch.setattr(browser, "editor_title_field", lambda *args, **kwargs: None)
    monkeypatch.setattr(browser, "editor_is_blank", lambda page: True)
    monkeypatch.setattr(browser, "enter_official_editor", lambda page, payload: type(
        "Entry", (), {"title_entered": True, "body_entered": True,
        "publication_submitted": False, "category_entered": True, "tags_entered": True}
    )())
    submission_calls = []
    monkeypatch.setattr(browser, "publish_official_editor", lambda page, payload, mode, **kwargs: (
        submission_calls.append(mode) or type(
            "Submitted", (), {"status": "PRIVATE_REGISTERED",
             "url": "https://fixture.tistory.com/42", "title": "Fixture article"}
        )()
    ))

    assert worker.process_queued_job(object(), headless=True) is True
    assert submission_calls == [PublicationMode.AUTO_PRIVATE]
    complete = next(data for path, data in calls if path.endswith("/complete"))
    assert complete["outcome"] == "PRIVATE_REGISTERED"
    assert complete["publication_url"] == "https://fixture.tistory.com/42"


def test_host_worker_marks_post_submit_exception_uncertain_without_retry(monkeypatch):
    import scripts.run_tistory_publisher as worker
    import scripts.tistory_playwright as browser

    calls = []
    monkeypatch.setattr(worker, "api_call", lambda path, **kwargs: (
        {"status": "PUBLISHING", "article_id": 43, "title": "Fixture article",
         "body_html": "<p>body</p>", "category": "Technology", "tags": ["fixture"],
         "publication_mode": "AUTO_PUBLIC"}
        if path.endswith("claim-next") else calls.append((path, kwargs.get("data"))) or {"status": "recorded"}
    ))
    monkeypatch.setattr(worker, "report_state", lambda *args, **kwargs: None)
    monkeypatch.setattr(browser, "editor_title_field", lambda *args, **kwargs: None)
    monkeypatch.setattr(browser, "editor_is_blank", lambda page: True)
    monkeypatch.setattr(browser, "enter_official_editor", lambda page, payload: type(
        "Entry", (), {"title_entered": True, "body_entered": True,
        "publication_submitted": False, "category_entered": True, "tags_entered": True}
    )())
    monkeypatch.setattr(browser, "publish_official_editor", lambda *args, **kwargs: (_ for _ in ()).throw(
        PublicationResultUncertain("fixture confirmation lost")
    ))

    with pytest.raises(PublicationResultUncertain):
        worker.process_queued_job(object(), headless=True)
    complete = next(data for path, data in calls if path.endswith("/complete"))
    assert complete["outcome"] == "PUBLISH_UNCERTAIN"
    assert not any(path.endswith("claim-next") for path, _ in calls)
