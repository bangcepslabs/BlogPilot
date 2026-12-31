from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import create_app
from app.models.article import Article, ArticleStatus
from app.models.records import ArticleSource, PublicationLog, ScheduledRun, SchedulerConfig
from app.services.publishing import (
    PublicationBlocked,
    PublicationStatus,
    queue_direct_editor_entry,
)
from scripts.tistory_playwright import (
    _category_is_selected,
    _mapped_category_name,
    _normalized_html_text,
    _normalized_plain_text,
    _normalized_tag_chip,
    _register_tags,
    _select_category,
    _table_cell_texts,
    _visible_editor_draft_id,
    _visible_tag_chips,
    configured_editor_url,
    editor_content_diagnostics,
    editor_diagnostics,
    editor_url_for_draft,
    is_login_or_challenge,
    missing_editor_formatting,
    wait_for_settled_editor,
)


def _article(db, *, approved=True, fact_checked=True):
    article = Article(
        title="Playwright 에디터 입력 검증",
        body="## 제목\n\n본문이다.",
        category="개발",
        tags=["Playwright", "티스토리"],
        status=ArticleStatus.APPROVED if approved else ArticleStatus.REVIEW_PENDING,
        fact_checked_at=datetime.now(UTC) if fact_checked else None,
        publication_status=PublicationStatus.PUBLISH_PENDING.value,
    )
    db.add(article)
    db.flush()
    db.add(ArticleSource(article_id=article.id, citation="공식 문서 | https://example.com/docs"))
    db.flush()
    return article


def test_editor_queue_requires_approved_and_fact_checked(db_session_factory):
    with db_session_factory() as db:
        for approved, checked in ((False, True), (True, False)):
            article = _article(db, approved=approved, fact_checked=checked)
            try:
                queue_direct_editor_entry(db, article)
            except PublicationBlocked:
                pass
            else:
                raise AssertionError("unapproved or unchecked article entered the queue")
            assert article.publication_status == PublicationStatus.PUBLISH_PENDING.value


def test_editor_queue_claim_and_completion_are_single_use(client, db_session_factory):
    assert client.get("/api/v1/worker/tistory/queue").json() == {"pending": False}
    with db_session_factory() as db:
        article = _article(db)
        article_id = article.id
        db.commit()

    queued = client.post(
        f"/articles/{article_id}/tistory/direct", data={"_csrf": "test-csrf"}
    )
    assert queued.status_code == 200
    assert "Playwright 직접 작성 요청" not in queued.text
    assert client.get("/api/v1/worker/tistory/queue").json() == {"pending": True}

    claim = client.post("/api/v1/worker/tistory/claim-next", json={})
    assert claim.status_code == 200
    payload = claim.json()
    assert payload["article_id"] == article_id
    assert "<h2>제목</h2>" in payload["body_html"]
    assert payload["category"] == "개발"
    assert payload["tags"] == ["Playwright", "티스토리"]

    duplicate_claim = client.post("/api/v1/worker/tistory/claim-next", json={})
    assert duplicate_claim.json() == {"status": "idle"}
    assert client.get("/api/v1/worker/tistory/queue").json() == {"pending": False}

    completed = client.post(
        f"/api/v1/worker/tistory/{article_id}/complete",
        json={"outcome": "EDITOR_READY"},
    )
    assert completed.status_code == 200, completed.text
    assert completed.json()["status"] == PublicationStatus.PUBLISH_PENDING.value
    with db_session_factory() as db:
        article = db.get(Article, article_id)
        assert article is not None
        assert article.publication_status == PublicationStatus.PUBLISH_PENDING.value
        history = list(db.scalars(
            select(PublicationLog)
            .where(PublicationLog.article_id == article_id)
            .order_by(PublicationLog.id)
        ))
        assert [event.outcome for event in history] == [
            PublicationStatus.PUBLISHING.value,
            PublicationStatus.PUBLISH_PENDING.value,
        ]
        assert "no save or publish" in history[-1].details.lower()


def test_uncertain_editor_worker_result_blocks_requeue(client, db_session_factory):
    with db_session_factory() as db:
        article = _article(db)
        article_id = article.id
        db.commit()
    client.post(f"/articles/{article_id}/tistory/direct", data={"_csrf": "test-csrf"})
    client.post("/api/v1/worker/tistory/claim-next", json={})
    response = client.post(
        f"/api/v1/worker/tistory/{article_id}/complete",
        json={"outcome": "PUBLISH_UNCERTAIN", "details": "editor state must be checked"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == PublicationStatus.PUBLISH_UNCERTAIN.value
    assert client.post(
        f"/articles/{article_id}/tistory/direct", data={"_csrf": "test-csrf"}
    ).status_code == 409


def test_tistory_worker_api_requires_worker_token():
    response = TestClient(create_app()).post("/api/v1/worker/tistory/claim-next", json={})
    assert response.status_code == 401


def test_publisher_heartbeat_and_admin_status_only_expose_safe_fields(client):
    result = client.post(
        "/api/v1/worker/tistory/heartbeat", json={"state": "READY", "headless": True}
    )
    assert result.status_code == 200
    status = client.get("/api/v1/admin/tistory/status")
    assert status.status_code == 200
    assert status.json()["worker_state"] == "READY"
    assert status.json()["headless"] is True
    assert status.json()["automatic_publication"] is False
    assert "cookie" not in status.text.lower()
    assert "token" not in status.text.lower()


def test_publisher_auth_required_heartbeat_is_displayed_safely(client):
    response = client.post(
        "/api/v1/worker/tistory/heartbeat",
        json={"state": "AUTH_REQUIRED", "headless": False},
    )
    assert response.status_code == 200
    status = client.get("/api/v1/admin/tistory/status").json()
    assert status["worker_state"] == "AUTH_REQUIRED"
    assert status["headless"] is False
    assert "token" not in str(status).lower()


def test_publisher_auth_transitions_create_deduplicated_operational_events(
    client, db_session_factory
):
    from sqlalchemy import select

    from app.models.records import OperationalEvent

    for state in ("AUTH_REQUIRED", "AUTH_REQUIRED", "IDLE"):
        response = client.post(
            "/api/v1/worker/tistory/heartbeat", json={"state": state, "headless": False}
        )
        assert response.status_code == 200
    with db_session_factory() as db:
        events = list(
            db.scalars(
                select(OperationalEvent).where(
                    OperationalEvent.kind.in_(
                        ["TISTORY_AUTH_REQUIRED", "TISTORY_AUTH_RECOVERED"]
                    )
                )
            )
        )
        assert {event.kind for event in events} == {
            "TISTORY_AUTH_REQUIRED",
            "TISTORY_AUTH_RECOVERED",
        }
        assert len(events) == 2


def test_publisher_status_reports_confirmed_publication_success_and_failure(client, db_session_factory):
    with db_session_factory() as db:
        article = _article(db)
        db.add_all(
            [
                PublicationLog(article_id=article.id, outcome="PUBLISHED", details="confirmed"),
                PublicationLog(article_id=article.id, outcome="PUBLISH_FAILED", details="pre-entry failure"),
            ]
        )
        db.commit()
    status = client.get("/api/v1/admin/tistory/status").json()
    assert status["last_success_at"] is not None
    assert status["last_failure_at"] is not None
    assert status["automatic_publication"] is False


def test_publisher_admin_pause_resume_is_persistent_and_worker_respects_it(client):
    paused = client.post(
        "/admin/tistory/control", data={"_csrf": "test-csrf", "action": "PAUSE"},
        follow_redirects=False,
    )
    assert paused.status_code == 303
    assert client.get("/api/v1/worker/tistory/control").json() == {
        "paused": True,
        "state": "PAUSED",
    }
    client.post("/api/v1/worker/tistory/heartbeat", json={"state": "IDLE"})
    assert client.get("/api/v1/admin/tistory/status").json()["worker_state"] == "PAUSED"

    resumed = client.post(
        "/admin/tistory/control", data={"_csrf": "test-csrf", "action": "RESUME"},
        follow_redirects=False,
    )
    assert resumed.status_code == 303
    assert client.get("/api/v1/worker/tistory/control").json() == {
        "paused": False,
        "state": "IDLE",
    }


def test_claim_next_does_not_claim_while_publisher_paused(client, db_session_factory):
    with db_session_factory() as db:
        article = _article(db)
        article_id = article.id
        db.commit()
    client.post(f"/articles/{article_id}/tistory/direct", data={"_csrf": "test-csrf"})
    client.post("/admin/tistory/control", data={"_csrf": "test-csrf", "action": "PAUSE"}, follow_redirects=False)
    assert client.post("/api/v1/worker/tistory/claim-next", json={}).json() == {"status": "idle"}
    assert client.get("/api/v1/worker/tistory/queue").json() == {"pending": True}


def test_category_mapping_targets_exact_tistory_label(monkeypatch):
    monkeypatch.setenv("BLOGPILOT_TISTORY_CATEGORY_MAP", '{"개발": "IT 보안"}')
    class Option:
        def is_visible(self, **_kwargs): return True
        def get_attribute(self, _name): return None
        def inner_text(self): return "IT 보안"
        def click(self): page.button_text = "카테고리\nIT 보안\n더보기"

    class Options:
        def count(self): return 1
        def nth(self, _index): return Option()

    class Menu:
        def wait_for(self, **_kwargs): pass
        def locator(self, _selector): return Options()

    class Empty:
        first = None
        def __init__(self): self.first = self
        def is_visible(self, **_kwargs): return False

    class Button:
        first = None
        def __init__(self): self.first = self
        def is_visible(self, **_kwargs): return True
        def evaluate(self, _script): return "button"
        def get_attribute(self, _name): return "category-list"
        def click(self): pass
        def inner_text(self): return page.button_text

    class Page:
        button_text = "카테고리\n더보기"
        def __init__(self): self.button = Button()
        def locator(self, selector):
            if selector == "#category-btn": return self.button
            if selector == "#category-list": return Menu()
            return Empty()

    page = Page()
    assert _select_category(page, "개발") is True


@pytest.mark.parametrize(
    ("source_category", "expected"),
    [("Linux", "리눅스"), ("Ubuntu", "리눅스"), ("Docker", "가상화"), ("DevOps", "서버 인프라")],
)
def test_common_infrastructure_categories_map_to_existing_blog_labels(source_category, expected):
    assert _mapped_category_name(source_category, {}) == expected


@pytest.mark.parametrize("category", [
    "development", "backend", "infrastructure", "server infrastructure", "server-infrastructure",
])
def test_verified_development_category_aliases_map_to_existing_server_category(category):
    assert _mapped_category_name(category, {}) == "서버 인프라"


def test_explicit_blog_category_mapping_overrides_infrastructure_alias():
    assert _mapped_category_name("Docker", {"Docker": "서버 인프라"}) == "서버 인프라"


def test_login_and_security_challenges_are_detected_without_attempting_bypass():
    class Body:
        def inner_text(self, **kwargs):
            return "보안 확인을 완료해 주세요"

    class Page:
        url = "https://www.tistory.com/login"

        def locator(self, _selector):
            return Body()

    assert is_login_or_challenge(Page()) is True

    class NormalEditorCopy:
        url = "https://bangceps.tistory.com/manage/newpost"

        def locator(self, _selector):
            class Text:
                def inner_text(self, **kwargs):
                    return "글 설정에서 로그인을 안내하는 도움말을 확인한다."

            return Text()

    assert is_login_or_challenge(NormalEditorCopy()) is False


def test_editor_url_must_be_blog_specific_and_safe():
    assert configured_editor_url(
        "https://bangceps.tistory.com/manage/newpost/?type=post&returnURL=%2Fmanage%2Fposts%2F"
    ).startswith("https://bangceps.tistory.com/manage/newpost")

    generic = "https://www.tistory.com/manage/newpost"
    try:
        configured_editor_url(generic)
    except RuntimeError:
        pass
    else:
        raise AssertionError("generic Tistory URL must not be accepted")

    external_return = (
        "https://bangceps.tistory.com/manage/newpost?returnURL=https://evil.example"
    )
    try:
        configured_editor_url(external_return)
    except RuntimeError:
        pass
    else:
        raise AssertionError("external return URLs must not be accepted")


def test_existing_draft_resume_requires_numeric_id_from_official_editor_url():
    class Page:
        url = "https://bangceps.tistory.com/manage/newpost/?type=post&id=123456"

    base = "https://bangceps.tistory.com/manage/newpost/?type=post&returnURL=%2Fmanage%2Fposts%2F"
    assert _visible_editor_draft_id(Page()) == "123456"
    assert "id=123456" in editor_url_for_draft(base, "123456")

    Page.url = "https://bangceps.tistory.com/manage/newpost/?type=post"
    assert _visible_editor_draft_id(Page()) == ""
    with pytest.raises(Exception, match="identifier"):
        editor_url_for_draft(base, "")

    Page.url = "https://evil.example/manage/newpost/?type=post&id=123456"
    assert _visible_editor_draft_id(Page()) == ""


def test_editor_diagnostics_exclude_query_and_control_values():
    class Locator:
        first = None

        def __init__(self):
            self.first = self

        def is_visible(self, **kwargs):
            return False

        def evaluate_all(self, script):
            assert "el.value" not in script
            return [{"tag": "input", "name": "title", "placeholder": "제목"}]

    class Frame:
        name = "editor"
        url = "https://bangceps.tistory.com/manage/newpost?session=do-not-log"

        def locator(self, _selector):
            return Locator()

    class Page:
        def __init__(self):
            self.url = "https://bangceps.tistory.com/manage/newpost?token=do-not-log"
            self.frames = [Frame()]

        def locator(self, _selector):
            return Locator()

    result = editor_diagnostics(Page())
    assert result["location"] == "bangceps.tistory.com/manage/newpost"
    assert result["frames"][0]["location"] == "bangceps.tistory.com/manage/newpost"
    assert "do-not-log" not in str(result)
    assert "must-not-appear" not in str(result)


def test_editor_format_check_accepts_equivalent_rich_text_markup():
    expected = (
        '<h2>Heading</h2><strong>Bold</strong><pre><code>print("ok")</code></pre>'
        '<table><tr><td>Cell</td></tr></table><a href="https://example.com">Link</a>'
    )
    rendered = (
        '<h3>Heading</h3><b>Bold</b><pre class="tt-code">print("ok")</pre>'
        '<table><tr><td>Cell</td></tr></table><a href="https://example.com">Link</a>'
    )

    assert missing_editor_formatting(expected, rendered) == []
    assert missing_editor_formatting(expected, "<p>plain text</p>") == [
        "heading",
        "table",
        "code block",
        "bold text",
        "link",
    ]


def test_editor_text_check_normalizes_html_entities_unicode_and_whitespace():
    assert _normalized_html_text("<p>안녕&nbsp; 세계</p>") == "안녕 세계"
    assert _normalized_plain_text("Cafe\u0301\n  API") == "Café API"
    assert _normalized_plain_text("literal &amp; entity") == "literal &amp; entity"


def test_html_text_comparison_does_not_invent_spaces_at_inline_boundaries():
    expected_html = '<p>Fast<strong>API</strong>Test <a href="https://example.com">Link</a>End</p>'
    browser_inner_text = "FastAPITest LinkEnd"

    assert _normalized_html_text(expected_html) == browser_inner_text
    assert _normalized_plain_text(browser_inner_text) == browser_inner_text


def test_table_text_compares_cell_content_and_order_without_invented_separators():
    expected = "<table><tr><th>확인 항목</th><th>검사 내용</th></tr></table>"
    rendered = "<table><tr><td>확인 항목</td><td>검사 내용</td></tr></table>"

    assert _normalized_html_text(expected) == ""
    assert _table_cell_texts(expected) == _table_cell_texts(rendered)
    assert _table_cell_texts(expected) != _table_cell_texts(
        "<table><tr><td>검사 내용</td><td>확인 항목</td></tr></table>"
    )


def test_category_selection_requires_a_complete_label_match():
    assert _category_is_selected("카테고리\n개발\n더보기", "개발")
    assert _category_is_selected("카테고리\nIT 보안\n더보기", "IT 보안")
    assert not _category_is_selected("카테고리\n개발 운영\n더보기", "개발")


def test_tag_chip_label_normalization_removes_only_widget_markers():
    assert _normalized_tag_chip("#FastAPI ×") == "FastAPI"
    assert _normalized_tag_chip("헬스 체크") == "헬스 체크"


def test_tag_verification_reads_widget_chip_elements():
    class TagInput:
        def evaluate(self, script):
            assert "a[aria-label]" in script
            return ["#FastAPI", "#Tistory", "#검증", "#"]

    assert _visible_tag_chips(TagInput()) == ("FastAPI", "Tistory", "검증")


def test_tag_registration_uses_comma_and_verifies_actual_chip():
    class Page:
        def wait_for_timeout(self, _milliseconds): pass

    class TagInput:
        def __init__(self): self.chips = []
        def fill(self, value): self.value = value
        def press(self, key):
            assert key == "Comma"
            self.chips.append(self.value)
        def evaluate(self, _script): return self.chips

    control = TagInput()
    assert _register_tags(Page(), control, ("one", "two")) is True
    assert control.chips == ["one", "two"]


def test_category_button_selects_exact_controlled_option_and_checks_result():
    class Option:
        def is_visible(self, **_kwargs):
            return True

        def get_attribute(self, name):
            return None

        def inner_text(self):
            return "개발"

        def click(self):
            page.button_text = "카테고리\n개발\n더보기"

    class Options:
        def count(self):
            return 1

        def nth(self, _index):
            return Option()

    class Menu:
        def wait_for(self, **_kwargs):
            pass

        def locator(self, selector):
            return Options() if selector == '[role="option"]' else EmptyOptions()

    class EmptyOptions:
        def __init__(self):
            self.first = self

        def is_visible(self, **_kwargs):
            return False

        def count(self):
            return 0

    class Button:
        first = None

        def __init__(self):
            self.first = self

        def is_visible(self, **_kwargs):
            return True

        def evaluate(self, _script):
            return "button"

        def get_attribute(self, name):
            return "category-list" if name == "aria-controls" else None

        def click(self):
            pass

        def inner_text(self):
            return page.button_text

    class Page:
        button_text = "카테고리\n더보기"

        def __init__(self):
            self.button = Button()

        def locator(self, selector):
            if selector == "#category-btn":
                return self.button
            if selector == "#category-list":
                return Menu()
            return EmptyOptions()

    page = Page()
    assert _select_category(page, "개발") is True


def test_editor_diagnostics_compare_body_exactly_and_report_each_format():
    expected_html = (
        '<h2>Heading</h2><p>Fast<strong>API</strong>Test</p><pre><code>x</code></pre>'
        '<table><tr><td>Cell</td></tr></table><a href="https://example.com">Link</a>'
    )
    body_text = "Heading FastAPITest x Cell Link"
    rendered_html = (
        '<h3>Heading</h3><p>Fast<b>API</b>Test</p><pre class="tt-code">x</pre>'
        '<table><tr><td>Cell</td></tr></table><a href="https://example.com">Link</a>'
    )
    details = editor_content_diagnostics(
        "제목", "제목", expected_html, body_text, rendered_html
    )

    assert details["title"]["matches"] is True
    assert details["body"]["matches"] is True
    assert details["table_cells"]["matches"] is True
    assert all(item["present"] for item in details["formatting"].values())

    extra_text = editor_content_diagnostics(
        "제목", "제목", "<p>원문</p>", "원문 추가", "<p>원문 추가</p>"
    )
    assert extra_text["body"]["matches"] is False
    assert extra_text["body"]["differences"]


def test_editor_readback_waits_for_async_paste_and_stable_dom():
    class Page:
        waits = 0

        def wait_for_timeout(self, _milliseconds):
            self.waits += 1

    class Title:
        def evaluate(self, _script):
            return "Test title"

    class Body:
        def __init__(self):
            self.reads = 0

        def inner_text(self, **_kwargs):
            return "" if self.reads < 2 else "Async body"

        def inner_html(self, **_kwargs):
            self.reads += 1
            return "" if self.reads < 3 else "<p>Async body</p>"

    page = Page()
    snapshot = wait_for_settled_editor(
        page,
        Title(),
        Body(),
        expected_title="Test title",
        expected_body_html="<p>Async body</p>",
    )

    assert snapshot["title_text"] == "Test title"
    assert snapshot["body_text"] == "Async body"
    assert snapshot["body_html"] == "<p>Async body</p>"
    assert snapshot["diagnostics"]["body"]["matches"] is True
    assert page.waits >= 3


def test_stale_login_path_with_visible_editor_title_is_not_treated_as_login():
    class Locator:
        def __init__(self, selector):
            self.first = self
            self.selector = selector

        def is_visible(self, **kwargs):
            return "placeholder" in self.selector and "제목" in self.selector

        def inner_text(self, **kwargs):
            return ""

    class Page:
        url = "https://bangceps.tistory.com/auth/login"

        def locator(self, selector):
            return Locator(selector)

    assert is_login_or_challenge(Page()) is False


def test_automatic_private_result_is_persisted_once_and_finishes_schedule(
    client, db_session_factory, monkeypatch
):
    from app.core.config import get_settings
    from app.services.publishing.automatic import queue_scheduled_publication_once

    monkeypatch.setenv("AUTO_PUBLISH", "true")
    get_settings.cache_clear()
    try:
        with db_session_factory() as db:
            article = _article(db)
            article_id = article.id
            article_title = article.title
            db.add(SchedulerConfig(
                id=1,
                automatic_publication_enabled=True,
                publication_mode="AUTO_PRIVATE",
                daily_publication_limit=1,
            ))
            db.commit()
            queued = queue_scheduled_publication_once(
                db,
                slot_key="publication:2026-12-30:10:00",
                scheduled_for=datetime(2026, 12, 30, 10, 0, tzinfo=UTC),
                now=datetime(2026, 12, 30, 1, 0, tzinfo=UTC),
            )
            assert queued["status"] == "QUEUED"

        claim = client.post("/api/v1/worker/tistory/claim-next", json={}).json()
        assert claim["article_id"] == article_id
        assert claim["publication_mode"] == "AUTO_PRIVATE"
        completed = client.post(
            f"/api/v1/worker/tistory/{article_id}/complete",
            json={
                "outcome": "PRIVATE_REGISTERED",
                "publication_url": "https://blog.tistory.com/23",
                "published_title": article_title,
                "details": "fixture result confirmed",
            },
        )
        assert completed.status_code == 200
        assert completed.json()["status"] == "PRIVATE_REGISTERED"
        with db_session_factory() as db:
            article = db.get(Article, article_id)
            assert article.publication_url == "https://blog.tistory.com/23"
            run = db.scalar(select(ScheduledRun).where(ScheduledRun.task_kind == "publication"))
            assert run.status == "SUCCEEDED"
            assert list(db.scalars(select(PublicationLog).where(
                PublicationLog.article_id == article_id,
                PublicationLog.outcome == "PRIVATE_REGISTERED",
            )))
    finally:
        get_settings.cache_clear()


def test_automatic_public_result_requires_server_side_public_page_verification(
    client, db_session_factory, monkeypatch
):
    import app.api.admin_routes as routes
    from app.core.config import get_settings
    from app.services.publishing.automatic import queue_scheduled_publication_once

    monkeypatch.setenv("AUTO_PUBLISH", "true")
    get_settings.cache_clear()
    try:
        with db_session_factory() as db:
            article = _article(db)
            article_id = article.id
            article_title = article.title
            db.add(SchedulerConfig(
                id=1,
                automatic_publication_enabled=True,
                publication_mode="AUTO_PUBLIC",
                daily_publication_limit=1,
            ))
            db.commit()
            queue_scheduled_publication_once(
                db,
                slot_key="publication:2026-12-30:12:00",
                scheduled_for=datetime(2026, 12, 30, 12, 0, tzinfo=UTC),
                now=datetime(2026, 12, 30, 2, 0, tzinfo=UTC),
            )
        client.post("/api/v1/worker/tistory/claim-next", json={})
        monkeypatch.setattr(
            routes,
            "verify_publication",
            lambda url, title: type("Verified", (), {"url": url, "title": title})(),
        )
        response = client.post(
            f"/api/v1/worker/tistory/{article_id}/complete",
            json={
                "outcome": "PUBLISHED",
                "publication_url": "https://blog.tistory.com/24",
                "published_title": article_title,
            },
        )
        assert response.status_code == 200
        assert response.json()["status"] == "PUBLISHED"
        with db_session_factory() as db:
            article = db.get(Article, article_id)
            assert article.publication_url == "https://blog.tistory.com/24"
    finally:
        get_settings.cache_clear()


def test_automatic_uncertain_result_is_durable_and_not_requeued(
    client, db_session_factory, monkeypatch
):
    from app.core.config import get_settings
    from app.services.publishing.automatic import queue_scheduled_publication_once

    monkeypatch.setenv("AUTO_PUBLISH", "true")
    get_settings.cache_clear()
    try:
        with db_session_factory() as db:
            article = _article(db)
            article_id = article.id
            db.add(SchedulerConfig(
                id=1,
                automatic_publication_enabled=True,
                publication_mode="AUTO_PRIVATE",
                daily_publication_limit=1,
            ))
            db.commit()
            queue_scheduled_publication_once(
                db,
                slot_key="publication:2026-12-30:18:00",
                scheduled_for=datetime(2026, 12, 30, 18, 0, tzinfo=UTC),
                now=datetime(2026, 12, 30, 3, 0, tzinfo=UTC),
            )
        client.post("/api/v1/worker/tistory/claim-next", json={})
        response = client.post(
            f"/api/v1/worker/tistory/{article_id}/complete",
            json={"outcome": "PUBLISH_UNCERTAIN", "details": "confirmation was lost"},
        )
        assert response.status_code == 200
        assert response.json()["status"] == "PUBLISH_UNCERTAIN"
        with db_session_factory() as db:
            assert db.get(Article, article_id).publication_status == "PUBLISH_UNCERTAIN"
            run = db.scalar(select(ScheduledRun).where(ScheduledRun.task_kind == "publication"))
            assert run.status == "PUBLISH_UNCERTAIN"
    finally:
        get_settings.cache_clear()


def test_tistory_status_reports_effective_publication_gate(client, db_session_factory, monkeypatch):
    from app.core.config import get_settings
    from app.models.records import SchedulerConfig

    monkeypatch.setenv("AUTO_PUBLISH", "true")
    get_settings.cache_clear()
    try:
        with db_session_factory() as db:
            db.add(SchedulerConfig(
                id=1,
                automatic_publication_enabled=True,
                publication_mode="AUTO_PRIVATE",
                publication_times=["10:00"],
            ))
            db.commit()
        response = client.get("/api/v1/admin/tistory/status")
        assert response.status_code == 200
        body = response.json()
        assert body["automatic_publication"] is True
        assert body["automatic_publication_configured"] is True
        assert body["automatic_publication_mode"] == "AUTO_PRIVATE"
        assert body["automatic_publication_host_gate"] is True
    finally:
        get_settings.cache_clear()
