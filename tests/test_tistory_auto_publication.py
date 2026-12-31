"""Playwright publication-mode tests use only a loopback editor fixture."""

import pytest
from playwright.sync_api import sync_playwright
from pydantic import ValidationError

from app.core.config import Settings
from app.models.article import Article, ArticleStatus
from app.models.records import PublicationLog, ScheduledRun, SchedulerConfig
from app.schemas.operations import SchedulerUpdate
from app.services.publishing import PublicationMode
from app.services.publishing.automatic import queue_scheduled_publication_once
from app.services.publishing.verification import VerifiedPublication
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
    ("mode", "expected_status", "visibility", "submit_label"),
    [
        (PublicationMode.AUTO_PRIVATE, "PRIVATE_REGISTERED", "private", "\uBE44\uACF5\uAC1C \uC800\uC7A5"),
        (PublicationMode.AUTO_PUBLIC, "PUBLISHED", "public", "\uACF5\uAC1C \uBC1C\uD589"),
    ],
)
def test_visible_editor_publication_submits_once_and_verifies_mode(
    page, mode, expected_status, visibility, submit_label
):
    page.set_content(
        """<main>
        <button>\uC644\uB8CC</button>
        <section role="dialog" hidden>
          <label><input type="radio" name="visibility" value="private">\uBE44\uACF5\uAC1C</label>
          <label><input type="radio" name="visibility" value="public">\uACF5\uAC1C</label>
          <button>__SUBMIT_LABEL__</button>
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
        </script></main>""".replace("__SUBMIT_LABEL__", submit_label)
    )
    payload = type("Payload", (), {"title": "Validation article"})()
    verified = lambda url, title: (url, title)

    result = publish_official_editor(page, payload, mode, verify_public=verified)

    assert result.status == expected_status
    assert result.title == "Validation article"
    assert result.url == "https://fixture.tistory.com/23"
    assert page.locator(f'input[name="visibility"][value="{visibility}"]').is_checked()
    assert page.evaluate("window.submissionCount()") == 1


def test_private_publication_accepts_exact_private_management_row_and_canonical_url(page):
    page.set_content(
        """<main><button>완료</button>
        <section role="dialog" hidden>
          <label><input type="radio" name="visibility" value="private">비공개</label>
          <input id="post-url" value="https://bangceps.tistory.com/entry/fastapi-official-features">
          <button>비공개 발행</button>
        </section>
        <div id="posts" hidden>
          <div class="post-row" style="display:block" data-post-id="57">
            <a href="https://bangceps.tistory.com/entry/fastapi-official-features">FastAPI features documented by the official project</a>
            <select><option>공개</option><option selected>비공개</option></select>
          </div>
        </div>
        <script>
        document.querySelector('main > button').onclick=()=>document.querySelector('[role=dialog]').hidden=false;
        document.querySelector('[role=dialog] button').onclick=()=>{
          document.querySelector('[role=dialog]').hidden=true;
          document.querySelector('#posts').hidden=false;
        };
        </script></main>"""
    )
    payload = type("Payload", (), {
        "title": "FastAPI features documented by the official project"
    })()

    result = publish_official_editor(page, payload, PublicationMode.AUTO_PRIVATE)

    assert result.status == "PRIVATE_REGISTERED"
    assert result.title == payload.title
    assert result.url == "https://bangceps.tistory.com/entry/fastapi-official-features"
    assert result.tistory_post_id == "57"


def test_private_result_does_not_accept_a_public_management_row(page):
    page.set_content(
        """<main><button>완료</button>
        <section role="dialog" hidden>
          <label><input type="radio" name="visibility" value="private">비공개</label>
          <input value="https://bangceps.tistory.com/entry/fastapi-official-features">
          <button>비공개 발행</button>
        </section>
        <div id="posts" hidden><div class="post-row" style="display:block">
          <a href="https://bangceps.tistory.com/entry/fastapi-official-features">FastAPI features documented by the official project</a>
          <select><option selected>공개</option><option>비공개</option></select>
        </div></div>
        <script>
        document.querySelector('main > button').onclick=()=>document.querySelector('[role=dialog]').hidden=false;
        document.querySelector('[role=dialog] button').onclick=()=>{
          document.querySelector('[role=dialog]').hidden=true;document.querySelector('#posts').hidden=false;
        };</script></main>"""
    )
    payload = type("Payload", (), {
        "title": "FastAPI features documented by the official project"
    })()

    with pytest.raises(PublicationResultUncertain):
        publish_official_editor(page, payload, PublicationMode.AUTO_PRIVATE, result_timeout_seconds=0.3)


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


def test_draft_mode_returns_only_the_visible_official_editor_draft_id(page):
    page.route(
        "https://fixture.tistory.com/manage/newpost/**",
        lambda route: route.fulfill(body="<main></main>"),
    )
    page.goto("https://fixture.tistory.com/manage/newpost/?type=post&id=321")
    page.set_content(
        """<main><button id="draft">임시저장</button>
        <p id="saved" hidden>임시저장되었습니다</p>
        <script>document.querySelector('#draft').onclick = () => document.querySelector('#saved').hidden = false;</script>
        </main>"""
    )
    payload = type("Payload", (), {"title": "Validation article"})()

    result = publish_official_editor(page, payload, PublicationMode.AUTO_DRAFT)

    assert result.status == "DRAFT_SAVED"
    assert result.draft_id == "321"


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


def test_public_result_uses_verified_public_page_when_editor_has_no_result_link(page):
    page.route(
        "https://fixture.tistory.com/manage/newpost**",
        lambda route: route.fulfill(body="<html><body></body></html>"),
    )
    page.goto("https://fixture.tistory.com/manage/newpost")
    page.set_content(
        """<main><button>\uC644\uB8CC</button>
        <section role="dialog" hidden>
          <label><input type="radio" value="public">\uACF5\uAC1C</label>
          <button>\uACF5\uAC1C \uBC1C\uD589</button>
        </section><p hidden id="done">\uBC1C\uD589 \uC644\uB8CC</p>
        <script>
        document.querySelector('main > button').onclick=()=>document.querySelector('[role=dialog]').hidden=false;
        document.querySelector('[role=dialog] button').onclick=()=>{
          document.querySelector('[role=dialog]').hidden=true;
          document.querySelector('#done').hidden=false;
        };</script></main>"""
    )
    payload = type("Payload", (), {"title": "Validation article"})()
    checked = []

    def verify(candidate_url, title):
        checked.append((candidate_url, title))
        return VerifiedPublication("https://fixture.tistory.com/50", title)

    result = publish_official_editor(
        page, payload, PublicationMode.AUTO_PUBLIC, verify_public=verify
    )

    assert result.status == "PUBLISHED"
    assert result.url == "https://fixture.tistory.com/50"
    assert checked == [(page.url, "Validation article")]


def test_final_publication_rechecks_settings_before_click_and_blocks_when_disabled(page):
    page.set_content(
        """<main><button>완료</button>
        <section role="dialog" hidden><label><input type="radio" name="visibility" value="public">공개</label>
        <button>발행</button></section>
        <script>let submissions=0;
        document.querySelector('main > button').onclick=()=>document.querySelector('[role=dialog]').hidden=false;
        document.querySelector('[role=dialog] button').onclick=()=>submissions++;
        window.submissionCount=()=>submissions;</script></main>"""
    )
    payload = type("Payload", (), {"title": "Validation article"})()
    rechecks = []

    def recheck():
        rechecks.append("final")
        raise RuntimeError("automatic publication disabled")

    with pytest.raises(RuntimeError, match="automatic publication disabled"):
        publish_official_editor(
            page,
            payload,
            PublicationMode.AUTO_PUBLIC,
            verify_public=lambda *_: None,
            before_final_submit=recheck,
        )

    assert rechecks == ["final"]
    assert page.evaluate("window.submissionCount()") == 0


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


def test_daily_publication_limit_three_allows_three_distinct_private_queue_slots(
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
                daily_publication_limit=3,
            ))
            articles = [Article(
                title=f"Approved private draft {index}",
                body="Verified body with official citations.",
                status=ArticleStatus.APPROVED,
                validation_status="PASSED",
                fact_checked_at=current,
            ) for index in range(4)]
            db.add_all(articles)
            db.commit()

            for index, article in enumerate(articles[:3], start=1):
                result = queue_scheduled_publication_once(
                    db,
                    slot_key=f"publication:2026-12-30:{index}",
                    scheduled_for=scheduled_for,
                    now=current,
                )
                assert result["status"] == "QUEUED"
                db.get(Article, article.id).publication_status = "PRIVATE_REGISTERED"
                db.commit()

            blocked = queue_scheduled_publication_once(
                db,
                slot_key="publication:2026-12-30:4",
                scheduled_for=scheduled_for,
                now=current,
            )
            assert blocked["status"] == "LIMIT_REACHED"
    finally:
        get_settings.cache_clear()


def test_disabling_automatic_publication_cancels_an_unclaimed_queued_item(
    db_session_factory, monkeypatch
):
    from datetime import UTC, datetime

    from app.api.admin_routes import tistory_worker_claim_next
    from app.core.config import get_settings

    monkeypatch.delenv("AUTO_PUBLISH", raising=False)
    get_settings.cache_clear()
    try:
        with db_session_factory() as db:
            config = SchedulerConfig(
                id=1,
                automatic_publication_enabled=False,
                publication_mode="MANUAL",
            )
            article = Article(
                title="Approved scheduled post",
                body="Body with enough source-backed data.",
                status=ArticleStatus.APPROVED,
                validation_status="PASSED",
                publication_status="PUBLISHING",
                fact_checked_at=datetime.now(UTC),
            )
            db.add_all([config, article])
            db.flush()
            queued = ScheduledRun(
                idempotency_key="publication:2030-01-01:10:00",
                task_kind="publication",
                scheduled_for=datetime(2030, 1, 1, 1, tzinfo=UTC),
                status="QUEUED",
                result_summary=f'{{"article_id": {article.id}, "mode": "AUTO_PUBLIC"}}',
            )
            log = PublicationLog(
                article_id=article.id,
                outcome="PUBLISHING",
                details="AUTO_PUBLICATION_QUEUED:AUTO_PUBLIC",
            )
            db.add_all([queued, log])
            db.commit()
            article_id = article.id
            run_id = queued.id
            log_id = log.id

            result = tistory_worker_claim_next(db)

            assert result == {"status": "idle"}
            db.refresh(article)
            db.refresh(queued)
            db.refresh(log)
            assert article.publication_status == "PUBLISH_PENDING"
            assert queued.status == "CANCELLED"
            assert queued.finished_at is not None
            assert log.details.startswith("AUTO_PUBLICATION_CANCELLED:")
            assert article.id == article_id and queued.id == run_id and log.id == log_id
    finally:
        get_settings.cache_clear()


def test_scheduled_publication_resumes_only_a_draft_with_a_verified_external_id(
    db_session_factory, monkeypatch
):
    from datetime import UTC, datetime

    from app.core.config import get_settings

    monkeypatch.setenv("AUTO_PUBLISH", "true")
    get_settings.cache_clear()
    current = datetime(2026, 12, 30, 1, 0, tzinfo=UTC)
    try:
        with db_session_factory() as db:
            db.add(SchedulerConfig(
                id=1,
                automatic_publication_enabled=True,
                publication_mode="AUTO_PRIVATE",
                daily_publication_limit=1,
            ))
            unknown = Article(
                title="Saved but unidentifiable", body="Verified body",
                status=ArticleStatus.APPROVED, validation_status="PASSED",
                publication_status="DRAFT_SAVED", fact_checked_at=current,
                publisher_draft_id=None,
            )
            identified = Article(
                title="Saved and identifiable", body="Verified body",
                status=ArticleStatus.APPROVED, validation_status="PASSED",
                publication_status="DRAFT_SAVED", fact_checked_at=current,
                publisher_draft_id="123456",
            )
            db.add_all([unknown, identified])
            db.commit()

            result = queue_scheduled_publication_once(
                db,
                slot_key="publication:2026-12-30:10:00:resume",
                scheduled_for=current,
                now=current,
            )

            assert result["status"] == "QUEUED"
            assert result["article_id"] == identified.id
            assert db.get(Article, unknown.id).publication_status == "DRAFT_SAVED"
    finally:
        get_settings.cache_clear()


def test_worker_rechecks_publication_gate_before_editor_and_final_action(db_session_factory, monkeypatch):
    from datetime import UTC, datetime

    from app.api.admin_routes import tistory_worker_authorize_publication
    from app.core.config import get_settings

    monkeypatch.setenv("AUTO_PUBLISH", "true")
    get_settings.cache_clear()
    try:
        with db_session_factory() as db:
            config = SchedulerConfig(
                id=1, automatic_publication_enabled=True, publication_mode="AUTO_PRIVATE",
                daily_publication_limit=1,
            )
            article = Article(
                title="Approved article", body="Verified body", status=ArticleStatus.APPROVED,
                validation_status="PASSED", publication_status="PUBLISHING",
                fact_checked_at=datetime.now(UTC),
            )
            db.add_all([config, article])
            db.flush()
            db.add(PublicationLog(
                article_id=article.id, outcome="PUBLISHING",
                details="AUTO_PUBLICATION_CLAIMED:AUTO_PRIVATE",
            ))
            db.add(ScheduledRun(
                idempotency_key="publication:gate-recheck",
                task_kind="publication", scheduled_for=datetime.now(UTC), status="QUEUED",
                result_summary=f'{{"article_id": {article.id}, "mode": "AUTO_PRIVATE"}}',
            ))
            db.commit()

            assert tistory_worker_authorize_publication(
                article.id, {"stage": "EDITOR", "mode": "AUTO_PRIVATE"}, db
            )["authorized"] is True
            config.automatic_publication_enabled = False
            db.commit()
            final = tistory_worker_authorize_publication(
                article.id, {"stage": "FINAL_ACTION", "mode": "AUTO_PRIVATE"}, db
            )
            assert final["authorized"] is False
            assert "settings changed" in final["reason"]
    finally:
        get_settings.cache_clear()


def test_second_claim_cannot_take_another_queued_publication_while_one_is_active(db_session_factory):
    from datetime import UTC, datetime

    from app.api.admin_routes import tistory_worker_claim_next

    now = datetime.now(UTC)
    with db_session_factory() as db:
        config = SchedulerConfig(id=1)
        first = Article(
            title="First approved", body="body", status=ArticleStatus.APPROVED,
            publication_status="PUBLISHING", fact_checked_at=now,
        )
        second = Article(
            title="Second approved", body="body", status=ArticleStatus.APPROVED,
            publication_status="PUBLISHING", fact_checked_at=now,
        )
        db.add_all([config, first, second])
        db.flush()
        db.add_all([
            PublicationLog(
                article_id=first.id, outcome="PUBLISHING",
                details="PLAYWRIGHT_QUEUED: attended official-editor input only; no save or publish",
            ),
            PublicationLog(
                article_id=second.id, outcome="PUBLISHING",
                details="PLAYWRIGHT_QUEUED: attended official-editor input only; no save or publish",
            ),
        ])
        db.commit()

        first_claim = tistory_worker_claim_next(db)
        second_claim = tistory_worker_claim_next(db)

        assert first_claim["status"] == "PUBLISHING"
        assert first_claim["article_id"] == first.id
        assert second_claim == {"status": "idle"}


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
        if path.endswith("authorize"):
            return {"authorized": True}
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
    def submit(page, payload, mode, **kwargs):
        submission_calls.append(mode)
        kwargs["before_final_submit"]()
        return type(
            "Submitted", (), {"status": "PRIVATE_REGISTERED",
                 "url": "https://fixture.tistory.com/42", "title": "Fixture article", "draft_id": ""}
        )()

    monkeypatch.setattr(browser, "publish_official_editor", submit)

    assert worker.process_queued_job(object(), headless=True) is True
    assert submission_calls == [PublicationMode.AUTO_PRIVATE]
    complete = next(data for path, data in calls if path.endswith("/complete"))
    assert complete["outcome"] == "PRIVATE_REGISTERED"
    assert complete["publication_url"] == "https://fixture.tistory.com/42"


def test_host_worker_opens_the_same_verified_tistory_draft_before_followup_publication(monkeypatch):
    import scripts.run_tistory_publisher as worker
    import scripts.tistory_playwright as browser

    monkeypatch.setenv(
        "BLOGPILOT_TISTORY_EDITOR_URL",
        "https://fixture.tistory.com/manage/newpost/?type=post&returnURL=%2Fmanage%2Fposts%2F",
    )
    calls = []
    navigations = []

    class Page:
        def goto(self, url, **_kwargs):
            navigations.append(url)

    def api(path, *, method="POST", data=None):
        calls.append((path, data))
        if path.endswith("claim-next"):
            return {
                "status": "PUBLISHING", "article_id": 44, "title": "Saved draft",
                "body_html": "<p>body</p>", "category": "Technology", "tags": ["fixture"],
                "publication_mode": "AUTO_PRIVATE", "publisher_draft_id": "789",
            }
        if path.endswith("authorize"):
            return {"authorized": True}
        return {"status": "recorded"}

    monkeypatch.setattr(worker, "api_call", api)
    monkeypatch.setattr(worker, "report_state", lambda *args, **kwargs: None)
    monkeypatch.setattr(browser, "editor_title_field", lambda *args, **kwargs: None)
    monkeypatch.setattr(browser, "editor_is_blank", lambda _page: True)
    monkeypatch.setattr(browser, "enter_official_editor", lambda *_args: type(
        "Entry", (), {"title_entered": True, "body_entered": True,
        "publication_submitted": False, "category_entered": True, "tags_entered": True}
    )())

    def submit(_page, _payload, _mode, **kwargs):
        kwargs["before_final_submit"]()
        return type("Submitted", (), {
            "status": "PRIVATE_REGISTERED", "url": "https://fixture.tistory.com/789",
            "title": "Saved draft", "draft_id": "",
        })()

    monkeypatch.setattr(browser, "publish_official_editor", submit)

    assert worker.process_queued_job(Page(), headless=True) is True
    assert navigations == [
        "https://fixture.tistory.com/manage/newpost/?type=post&returnURL=%2Fmanage%2Fposts%2F&id=789"
    ]


def test_host_worker_marks_post_submit_exception_uncertain_without_retry(monkeypatch):
    import scripts.run_tistory_publisher as worker
    import scripts.tistory_playwright as browser

    calls = []

    def api(path, **kwargs):
        if path.endswith("claim-next"):
            return {
                "status": "PUBLISHING", "article_id": 43, "title": "Fixture article",
                "body_html": "<p>body</p>", "category": "Technology", "tags": ["fixture"],
                "publication_mode": "AUTO_PUBLIC",
            }
        calls.append((path, kwargs.get("data")))
        return {"authorized": True} if path.endswith("authorize") else {"status": "recorded"}

    monkeypatch.setattr(worker, "api_call", api)
    monkeypatch.setattr(worker, "report_state", lambda *args, **kwargs: None)
    monkeypatch.setattr(browser, "editor_title_field", lambda *args, **kwargs: None)
    monkeypatch.setattr(browser, "editor_is_blank", lambda page: True)
    monkeypatch.setattr(browser, "enter_official_editor", lambda page, payload: type(
        "Entry", (), {"title_entered": True, "body_entered": True,
        "publication_submitted": False, "category_entered": True, "tags_entered": True}
    )())
    def uncertain_submit(*args, **kwargs):
        kwargs["before_final_submit"]()
        raise PublicationResultUncertain("fixture confirmation lost")

    monkeypatch.setattr(browser, "publish_official_editor", uncertain_submit)

    with pytest.raises(PublicationResultUncertain):
        worker.process_queued_job(object(), headless=True)
    complete = next(data for path, data in calls if path.endswith("/complete"))
    assert complete["outcome"] == "PUBLISH_UNCERTAIN"
    assert not any(path.endswith("claim-next") for path, _ in calls)
