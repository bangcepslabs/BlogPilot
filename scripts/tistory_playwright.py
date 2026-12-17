"""Human-supervised entry into Tistory's official editor using its visible UI only."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Protocol
from urllib.parse import parse_qsl, urlsplit

try:
    from playwright.sync_api import Error as PlaywrightError
except ImportError:
    class PlaywrightError(Exception):
        """Fallback type for running unit tests without the optional package."""


class PublisherPayloadLike(Protocol):
    title: str
    body_html: str
    category: str
    tags: tuple[str, ...]


class TistorySessionRequired(RuntimeError):
    """The operator must sign in or resolve an account challenge manually."""


class TistoryEditorChanged(RuntimeError):
    """The official editor did not expose the expected visible controls."""


def configured_editor_url(value: str) -> str:
    """Validate a public blog-specific editor URL without allowing open redirects."""
    parsed = urlsplit(value.strip())
    host = parsed.hostname or ""
    query = dict(parse_qsl(parsed.query, keep_blank_values=True))
    valid_query = set(query) <= {"type", "returnURL"}
    valid_query = valid_query and query.get("type", "post") == "post"
    valid_query = valid_query and (
        "returnURL" not in query or query["returnURL"].startswith("/manage/")
    )
    if (
        parsed.scheme != "https"
        or not host.endswith(".tistory.com")
        or host in {"www.tistory.com", "tistory.com"}
        or parsed.username
        or parsed.password
        or parsed.path.rstrip("/") != "/manage/newpost"
        or parsed.fragment
        or not valid_query
    ):
        raise RuntimeError(
            "Set BLOGPILOT_TISTORY_EDITOR_URL to the selected blog's HTTPS /manage/newpost URL"
        )
    return value.strip()


@dataclass(frozen=True)
class EditorEntryResult:
    title_entered: bool
    body_entered: bool
    category_entered: bool
    tags_entered: bool
    publication_submitted: bool = False


def _first_visible(page: Any, selectors: tuple[str, ...]):
    for selector in selectors:
        locator = page.locator(selector).first
        try:
            if locator.is_visible(timeout=800):
                return locator
        except PlaywrightError:
            continue
    return None


TITLE_SELECTORS = (
    'input[placeholder*="제목"]',
    'textarea[placeholder*="제목"]',
    '[role="textbox"][aria-label*="제목"]',
)


def editor_title_field(page: Any, *, wait_seconds: float = 0) -> Any:
    """Return a visible title control, failing closed on an unexpected editor page."""
    deadline = time.monotonic() + wait_seconds
    while True:
        title = _first_visible(page, TITLE_SELECTORS)
        if title is not None:
            return title
        if time.monotonic() >= deadline:
            raise TistoryEditorChanged("The official editor title field was not found")
        page.wait_for_timeout(250)


def editor_diagnostics(page: Any) -> dict[str, Any]:
    """Return only structural, value-free editor details for safe UI inspection."""
    location = urlsplit(getattr(page, "url", "") or "")
    frame_details = []
    for frame in page.frames:
        frame_location = urlsplit(frame.url or "")
        try:
            controls = frame.locator(
                'input, textarea, [role="textbox"], [contenteditable="true"]'
            ).evaluate_all(
                """els => els.filter(el => !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length))
                  .map(el => ({tag: el.tagName.toLowerCase(), type: el.getAttribute('type'),
                    name: el.getAttribute('name'), id: el.id || null,
                    placeholder: el.getAttribute('placeholder'),
                    aria_label: el.getAttribute('aria-label'), role: el.getAttribute('role'),
                    contenteditable: el.getAttribute('contenteditable')}))"""
            )
        except PlaywrightError:
            controls = []
        frame_details.append(
            {
                "name": frame.name,
                "location": f"{frame_location.hostname or ''}{frame_location.path}",
                "controls": controls,
            }
        )
    return {
        "location": f"{location.hostname or ''}{location.path}",
        "title_control_visible": _first_visible(page, TITLE_SELECTORS) is not None,
        "frames": frame_details,
    }


def is_login_or_challenge(page: Any) -> bool:
    url = (getattr(page, "url", "") or "").lower()
    if any(part in url for part in ("accounts.kakao.com", "/login", "/captcha", "challenge")):
        return True
    for selector in ('input[type="password"]', 'input[autocomplete="username"]'):
        try:
            if page.locator(selector).first.is_visible(timeout=250):
                return True
        except (AttributeError, PlaywrightError):
            continue
    text = (page.locator("body").inner_text(timeout=1500) or "").lower()
    return any(word in text for word in ("captcha", "보안 확인", "추가 인증", "본인 확인"))


def enter_official_editor(page: Any, payload: PublisherPayloadLike) -> EditorEntryResult:
    """Populate a logged-in Tistory editor. Never presses a publish/save control."""
    if is_login_or_challenge(page):
        raise TistorySessionRequired("Tistory login or account verification must be completed manually")

    title = editor_title_field(page)
    title.fill(payload.title)

    editor_frame = page.frame_locator("iframe#editor-tistory_ifr")
    body = editor_frame.locator("body[contenteditable=true]")
    try:
        body.wait_for(state="visible", timeout=15_000)
    except PlaywrightError as exc:
        raise TistoryEditorChanged("The official rich-text editor was not found") from exc

    # Paste sanitized HTML through Chromium's clipboard into the visible rich-text
    # editor. This exercises the same HTML paste route as a user and avoids raw-tag
    # text or undocumented editor APIs.
    page.evaluate(
        """async (html) => {
          const item = new ClipboardItem({
            'text/html': new Blob([html], {type: 'text/html'}),
            'text/plain': new Blob([new DOMParser().parseFromString(html, 'text/html').body.innerText], {type: 'text/plain'})
          });
          await navigator.clipboard.write([item]);
        }""",
        payload.body_html,
    )
    body.click()
    body.press("Control+V")
    body_text = body.inner_text(timeout=3000)
    body_html = body.inner_html(timeout=3000)
    title_text = title.evaluate(
        "el => ('value' in el ? el.value : el.innerText)"
    )
    if payload.title not in title_text or not body_text.strip():
        raise TistoryEditorChanged("The editor did not retain the title or pasted body")

    category_entered = False
    category = _first_visible(
        page,
        (
            'select[name*="category"]',
            '[role="combobox"][aria-label*="카테고리"]',
            'input[placeholder*="카테고리"]',
        ),
    )
    if category is not None:
        try:
            if category.evaluate("el => el.tagName.toLowerCase()") == "select":
                category.select_option(label=payload.category)
            else:
                category.fill(payload.category)
            category_entered = True
        except PlaywrightError:
            category_entered = False

    tags_entered = False
    tags = _first_visible(
        page,
        ('input[placeholder*="태그"]', 'input[aria-label*="태그"]'),
    )
    if tags is not None:
        try:
            for tag in payload.tags:
                tags.fill(tag)
                tags.press("Enter")
            tags_entered = True
        except PlaywrightError:
            tags_entered = False

    expected = payload.body_html.lower()
    rendered = body_html.lower()
    required_markup = {
        "heading": "<h2" not in expected or "<h2" in rendered,
        "table": "<table" not in expected or "<table" in rendered,
        "code block": "<pre" not in expected or ("<pre" in rendered and "<code" in rendered),
        "bold text": "<strong" not in expected or "<strong" in rendered,
        "link": "<a " not in expected or "<a " in rendered,
    }
    if not all(required_markup.values()):
        missing = ", ".join(name for name, present in required_markup.items() if not present)
        raise TistoryEditorChanged(f"Formatting was not preserved after paste: {missing}")

    return EditorEntryResult(
        title_entered=True,
        body_entered=True,
        category_entered=category_entered,
        tags_entered=tags_entered,
    )
