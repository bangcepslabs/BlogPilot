"""Browser parsing regression tests for the admin article action forms."""

from datetime import UTC, datetime

import pytest

from app.models.article import Article, ArticleStatus


def test_article_action_forms_are_not_nested_and_keep_their_owners(client, db_session_factory):
    playwright_api = pytest.importorskip("playwright.sync_api")
    with db_session_factory() as db:
        article = Article(
            title="관리 화면 브라우저 회귀 테스트",
            body="## 브라우저 파싱\n\n폼 소유자를 확인한다.",
            status=ArticleStatus.APPROVED,
        )
        db.add(article)
        db.commit()
        article_id = article.id

    response = client.get(f"/articles/{article_id}/edit")
    assert response.status_code == 200
    with playwright_api.sync_playwright() as playwright:
        # GitHub-hosted kernels disable Chromium user namespaces. These tests
        # parse only an isolated local response; the production publisher keeps
        # chromium_sandbox=True in its persistent context.
        browser = playwright.chromium.launch(headless=True, chromium_sandbox=False)
        page = browser.new_page()
        page.set_content(response.text)
        parsed = page.evaluate(
            """() => ({
              nestedForms: document.querySelectorAll('form form').length,
              formIds: [...document.querySelectorAll('form')].map(form => form.id),
              buttons: ['approve-form','reject-form','delete-form','fact-check-form']
                .map(id => ({id, buttonOwner: document.querySelector(`[form="${id}"]`)?.form?.id || null}))
            })"""
        )
        browser.close()

    assert parsed["nestedForms"] == 0
    assert len(parsed["formIds"]) == len(set(parsed["formIds"]))
    assert {item["id"]: item["buttonOwner"] for item in parsed["buttons"]} == {
        "approve-form": "approve-form",
        "reject-form": "reject-form",
        "delete-form": "delete-form",
        "fact-check-form": "fact-check-form",
    }


def test_approved_fact_checked_article_uses_external_prepare_form_in_browser(client, db_session_factory):
    playwright_api = pytest.importorskip("playwright.sync_api")
    with db_session_factory() as db:
        article = Article(
            title="발행 준비 화면 회귀 테스트",
            body="본문",
            status=ArticleStatus.APPROVED,
            fact_checked_at=datetime.now(UTC),
        )
        db.add(article)
        db.commit()
        article_id = article.id

    response = client.get(f"/articles/{article_id}/edit")
    assert response.status_code == 200
    with playwright_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, chromium_sandbox=False)
        page = browser.new_page()
        page.set_content(response.text)
        result = page.evaluate(
            """() => ({
              nestedForms: document.querySelectorAll('form form').length,
              owner: document.querySelector('[form="tistory-prepare-form"]')?.form?.id || null,
              prepareFormCount: document.querySelectorAll('form#tistory-prepare-form').length
            })"""
        )
        browser.close()

    assert result == {"nestedForms": 0, "owner": "tistory-prepare-form", "prepareFormCount": 1}
