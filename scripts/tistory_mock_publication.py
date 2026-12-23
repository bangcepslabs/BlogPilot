"""Exercise final publication steps against an isolated loopback Playwright fixture."""

from __future__ import annotations

import os
from dataclasses import dataclass
from urllib.parse import urlsplit

from app.services.publishing import PublicationMode
from scripts.tistory_playwright import TistorySessionRequired, is_login_or_challenge


class MockPublicationUncertain(RuntimeError):
    """Final click may have succeeded; an operator must inspect before retrying."""


@dataclass(frozen=True)
class MockPublicationResult:
    mode: PublicationMode
    url: str
    title: str


def _require_mock_page(page) -> None:
    parsed = urlsplit(page.url)
    if (
        os.environ.get("APP_ENV") != "test"
        or parsed.scheme != "http"
        or parsed.hostname not in {"127.0.0.1", "localhost"}
        or parsed.path != "/mock-editor"
        or page.locator('[data-blogpilot-mock="1"]').count() != 1
    ):
        raise RuntimeError("Automatic submission is restricted to the test-only loopback fixture")


def submit_mock_publication(page, payload, mode: PublicationMode) -> MockPublicationResult:
    """Verify fields, submit once, and verify the fixture result without live network access."""
    _require_mock_page(page)
    if mode not in {PublicationMode.AUTO_PRIVATE, PublicationMode.AUTO_PUBLIC}:
        raise ValueError("Select a simulated automatic publication mode")
    if is_login_or_challenge(page):
        raise TistorySessionRequired("Manual authentication or challenge resolution is required")

    fields = {
        "title": payload.title,
        "body": payload.body_html,
        "category": payload.category,
        "tags": ",".join(payload.tags),
    }
    for name, value in fields.items():
        field = page.get_by_test_id(name)
        field.fill(value)
        if field.input_value() != value:
            raise RuntimeError(f"Mock editor {name} readback failed")
    page.get_by_test_id("complete").click()
    _require_mock_page(page)
    page.get_by_test_id("visibility").select_option(
        "private" if mode == PublicationMode.AUTO_PRIVATE else "public"
    )
    if is_login_or_challenge(page):
        raise TistorySessionRequired("Manual authentication or challenge resolution is required")
    try:
        page.get_by_test_id("publish").click(timeout=5_000)
    except Exception as exc:
        raise MockPublicationUncertain("Final mock click result is unknown; do not retry") from exc
    result_url = page.get_by_test_id("result-url").get_attribute("href") or ""
    result_title = page.get_by_test_id("result-title").inner_text().strip()
    parsed = urlsplit(result_url)
    if (
        parsed.scheme != "http"
        or parsed.hostname not in {"127.0.0.1", "localhost"}
        or not parsed.path.startswith("/mock-post/")
        or result_title != payload.title
    ):
        raise MockPublicationUncertain("Mock publication result could not be verified")
    if mode == PublicationMode.AUTO_PUBLIC:
        try:
            response = page.goto(result_url, wait_until="domcontentloaded", timeout=5_000)
            if response is None or response.status != 200:
                raise ValueError("Mock public page was not accessible")
            if page.locator("h1").first.inner_text().strip() != payload.title:
                raise ValueError("Mock public page title differs from the manuscript")
        except Exception as exc:
            raise MockPublicationUncertain("Mock public page verification failed; do not retry") from exc
    return MockPublicationResult(mode=mode, url=result_url, title=result_title)
