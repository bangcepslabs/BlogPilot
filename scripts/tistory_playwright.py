"""Human-supervised entry into Tistory's official editor using its visible UI only."""

from __future__ import annotations

import json
import os
import re
import time
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher
from html.parser import HTMLParser
from typing import Any, ClassVar, Protocol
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


def missing_editor_formatting(expected_html: str, rendered_html: str) -> list[str]:
    """Compare semantic formatting while allowing Tistory's equivalent markup."""
    checks = editor_formatting_diagnostics(expected_html, rendered_html)
    return [name for name, result in checks.items() if result["expected"] and not result["present"]]


def _normalized_plain_text(value: str) -> str:
    return " ".join(unicodedata.normalize("NFC", value).split())


class _BlockAwareTextParser(HTMLParser):
    """Extract text without inventing spaces at inline formatting boundaries."""

    _BLOCK_TAGS: ClassVar[set[str]] = {
        "address", "article", "aside", "blockquote", "body", "dd", "div", "dl",
        "dt", "fieldset", "figcaption", "figure", "footer", "form", "h1", "h2",
        "h3", "h4", "h5", "h6", "header", "hr", "li", "main", "nav", "ol",
        "p", "pre", "section", "table", "tbody", "tfoot", "thead",
        "tr", "ul", "br",
    }

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._ignored_depth = 0
        self._table_depth = 0

    def handle_starttag(self, tag: str, attrs):
        if tag in {"script", "style"}:
            self._ignored_depth += 1
        elif not self._ignored_depth and tag == "table":
            self._table_depth += 1
            self.parts.append("\n")
        elif not self._ignored_depth and not self._table_depth and tag in self._BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str):
        if tag in {"script", "style"} and self._ignored_depth:
            self._ignored_depth -= 1
        elif not self._ignored_depth and tag == "table" and self._table_depth:
            self._table_depth -= 1
            self.parts.append("\n")
        elif not self._ignored_depth and not self._table_depth and tag in self._BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data: str):
        if not self._ignored_depth and not self._table_depth:
            self.parts.append(data)


def _normalized_html_text(value: str) -> str:
    parser = _BlockAwareTextParser()
    parser.feed(value)
    parser.close()
    return _normalized_plain_text("".join(parser.parts))


class _TableCellTextParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables: list[list[list[str]]] = []
        self._table: list[list[str]] | None = None
        self._row: list[str] | None = None
        self._cell_parts: list[str] | None = None

    def handle_starttag(self, tag: str, attrs):
        if tag == "table":
            self._table = []
        elif tag == "tr" and self._table is not None:
            self._row = []
        elif tag in {"td", "th"} and self._row is not None:
            self._cell_parts = []

    def handle_endtag(self, tag: str):
        if tag in {"td", "th"} and self._cell_parts is not None and self._row is not None:
            self._row.append(_normalized_plain_text("".join(self._cell_parts)))
            self._cell_parts = None
        elif tag == "tr" and self._row is not None and self._table is not None:
            self._table.append(self._row)
            self._row = None
        elif tag == "table" and self._table is not None:
            self.tables.append(self._table)
            self._table = None

    def handle_data(self, data: str):
        if self._cell_parts is not None:
            self._cell_parts.append(data)


def _table_cell_texts(value: str) -> tuple[tuple[tuple[str, ...], ...], ...]:
    parser = _TableCellTextParser()
    parser.feed(value)
    parser.close()
    return tuple(tuple(tuple(row) for row in table) for table in parser.tables)


def _text_difference_summary(expected: str, actual: str, *, limit: int = 8) -> list[dict[str, Any]]:
    differences = []
    matcher = SequenceMatcher(None, expected, actual, autojunk=False)
    for operation, start_expected, end_expected, start_actual, end_actual in matcher.get_opcodes():
        if operation == "equal":
            continue
        differences.append(
            {
                "operation": operation,
                "expected_range": [start_expected, end_expected],
                "actual_range": [start_actual, end_actual],
                "expected_codepoints": [f"U+{ord(char):04X}" for char in expected[start_expected:end_expected]][:20],
                "actual_codepoints": [f"U+{ord(char):04X}" for char in actual[start_actual:end_actual]][:20],
            }
        )
        if len(differences) >= limit:
            differences.append({"truncated": True})
            break
    return differences


def editor_content_diagnostics(
    expected_title: str,
    title_text: str,
    expected_body_html: str,
    body_text: str,
    body_html: str,
) -> dict[str, Any]:
    """Compare source text and each required formatting kind without logging content."""
    title_expected = _normalized_plain_text(expected_title)
    title_actual = _normalized_plain_text(title_text)
    body_expected = _normalized_html_text(expected_body_html)
    body_actual = _normalized_html_text(body_html)
    expected_tables = _table_cell_texts(expected_body_html)
    actual_tables = _table_cell_texts(body_html)
    formatting = editor_formatting_diagnostics(expected_body_html, body_html)
    return {
        "title": {
            "matches": title_actual == title_expected,
            "expected_chars": len(title_expected),
            "actual_chars": len(title_actual),
        },
        "body": {
            "matches": body_actual == body_expected,
            "expected_chars": len(body_expected),
            "actual_chars": len(body_actual),
            "visible_chars": len(_normalized_plain_text(body_text)),
            "differences": _text_difference_summary(body_expected, body_actual),
        },
        "table_cells": {
            "matches": actual_tables == expected_tables,
            "expected_tables": len(expected_tables),
            "actual_tables": len(actual_tables),
            "expected_rows": [len(table) for table in expected_tables],
            "actual_rows": [len(table) for table in actual_tables],
        },
        "formatting": formatting,
    }


def editor_formatting_diagnostics(expected_html: str, rendered_html: str) -> dict[str, dict[str, bool]]:
    expected = expected_html.lower()
    rendered = rendered_html.lower()
    actual = {
        "heading": bool(re.search(r"<h[1-6]\b", rendered)),
        "table": bool(re.search(r"<table\b", rendered)),
        "code block": bool(
            re.search(r"<pre\b", rendered)
            or re.search(r"data-ke-type\s*=\s*['\"]codeblock", rendered)
            or re.search(r"class\s*=\s*['\"][^'\"]*(?:code|prism|codemirror)", rendered)
            or re.search(r"white-space\s*:\s*pre(?:-wrap)?", rendered)
        ),
        "bold text": bool(
            re.search(r"<(?:strong|b)\b", rendered)
            or re.search(r"font-weight\s*:\s*(?:bold|[6-9]00)\b", rendered)
        ),
        "link": bool(re.search(r"<a\b[^>]*\bhref\s*=", rendered)),
    }
    return {
        name: {"expected": expected_present, "present": actual[name]}
        for name, expected_present in {
            "heading": bool(re.search(r"<h[1-6]\b", expected)),
            "table": bool(re.search(r"<table\b", expected)),
            "code block": bool(re.search(r"<pre\b", expected)),
            "bold text": bool(re.search(r"<strong\b", expected)),
            "link": bool(re.search(r"<a\b", expected)),
        }.items()
    }


def _first_visible(page: Any, selectors: tuple[str, ...]):
    for selector in selectors:
        locator = page.locator(selector).first
        try:
            if locator.is_visible(timeout=800):
                return locator
        except (AttributeError, PlaywrightError):
            continue
    return None


def _normalized_tag_chip(value: str) -> str:
    value = _normalized_plain_text(value).strip("# \t\r\n")
    return re.sub(r"\s*[×✕✖]\s*$", "", value).strip()


DEFAULT_TISTORY_CATEGORY_ALIASES = {
    "linux": "리눅스",
    "ubuntu": "리눅스",
    "devops": "서버 인프라",
    "docker": "가상화",
    "container": "가상화",
    "containers": "가상화",
}


def _mapped_category_name(category_name: str, mapping: dict[str, str]) -> str:
    normalized = unicodedata.normalize("NFC", category_name).strip().casefold()
    for source, target in mapping.items():
        if unicodedata.normalize("NFC", source).strip().casefold() == normalized:
            return target.strip()
    return DEFAULT_TISTORY_CATEGORY_ALIASES.get(normalized, category_name)


def _category_is_selected(button_text: str, expected: str) -> bool:
    value = _normalized_plain_text(expected)
    raw_lines = [line.strip() for line in unicodedata.normalize("NFC", button_text).splitlines() if line.strip()]
    if _normalized_plain_text(" ".join(raw_lines)) == value:
        return True
    label_lines = [line for line in raw_lines if line not in {"카테고리", "더보기"}]
    return _normalized_plain_text(" ".join(label_lines)) == value


def _visible_tag_chips(tag_input: Any) -> tuple[str, ...]:
    try:
        values = tag_input.evaluate(
            """input => {
              const root = input.closest('.editor_tag') || document.querySelector('.editor_tag');
              if (!root) return [];
              const visible = el => !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
              return [...root.querySelectorAll('span.txt_tag,[data-tag]')]
                .filter(el => visible(el))
                .map(el => {
                  const editLink = el.querySelector('a[aria-label]') || el.querySelector('a:not(.btn_delete)');
                  return el.getAttribute('data-tag') || editLink?.textContent?.trim() ||
                    [...el.childNodes].filter(n => n.nodeType === Node.TEXT_NODE)
                      .map(n => n.textContent).join('').trim() || el.innerText || '';
                })
                .filter(Boolean);
            }"""
        )
    except PlaywrightError:
        return ()
    return tuple(dict.fromkeys(_normalized_tag_chip(value) for value in values if _normalized_tag_chip(value)))


def _register_tags(page: Any, tag_input: Any, expected_tags: tuple[str, ...]) -> bool:
    for tag in expected_tags:
        tag_input.fill(tag)
        tag_input.press("Comma")
        deadline = time.monotonic() + 2
        normalized = _normalized_tag_chip(tag)
        while time.monotonic() < deadline:
            if normalized in _visible_tag_chips(tag_input):
                break
            page.wait_for_timeout(100)
    expected = {_normalized_tag_chip(tag) for tag in expected_tags}
    return bool(expected) and expected <= set(_visible_tag_chips(tag_input))


def _select_category(page: Any, category_name: str) -> bool:
    try:
        mapping = json.loads(os.environ.get("BLOGPILOT_TISTORY_CATEGORY_MAP", "{}"))
    except json.JSONDecodeError as exc:
        raise TistoryEditorChanged("BLOGPILOT_TISTORY_CATEGORY_MAP must be a JSON object") from exc
    if not isinstance(mapping, dict) or any(
        not isinstance(key, str) or not isinstance(value, str) or not value.strip()
        for key, value in mapping.items()
    ):
        raise TistoryEditorChanged("BLOGPILOT_TISTORY_CATEGORY_MAP must map category names to labels")
    category_name = _mapped_category_name(category_name, mapping)
    category = _first_visible(
        page,
        (
            'select[name*="category"]',
            '#category-btn',
            '[role="combobox"][aria-label*="카테고리"]',
            'input[placeholder*="카테고리"]',
        ),
    )
    if category is None:
        return False
    try:
        tag_name = category.evaluate("el => el.tagName.toLowerCase()")
        if tag_name == "select":
            category.select_option(label=category_name)
            selected = category.locator("option:checked").inner_text()
            return _normalized_plain_text(selected) == _normalized_plain_text(category_name)
        if tag_name != "button":
            category.fill(category_name)
            actual = category.input_value()
            return _normalized_plain_text(actual) == _normalized_plain_text(category_name)

        menu_id = category.get_attribute("aria-controls")
        if not menu_id:
            return False
        category.click()
        menu = page.locator(f"#{menu_id}")
        menu.wait_for(state="visible", timeout=2000)
        wanted = _normalized_plain_text(category_name)
        for selector in ('[role="option"]', '[role="menuitem"]', "button", "a", "li", "div"):
            options = menu.locator(selector)
            for index in range(options.count()):
                option = options.nth(index)
                try:
                    if not option.is_visible(timeout=100):
                        continue
                    label = option.get_attribute("aria-label") or option.inner_text()
                    if _normalized_plain_text(label) == wanted:
                        option.click()
                        actual = category.inner_text()
                        return _category_is_selected(actual, wanted)
                except PlaywrightError:
                    continue
    except PlaywrightError as exc:
        raise TistoryEditorChanged("Tistory category control could not be selected") from exc
    raise TistoryEditorChanged(f"Tistory category is unavailable: {category_name}")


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


def editor_is_blank(page: Any) -> bool:
    """Only claim another item when the current official editor has no unsaved post."""
    title = editor_title_field(page)
    title_value = title.evaluate("el => ('value' in el ? el.value : el.innerText).trim()")
    body = page.frame_locator("iframe#editor-tistory_ifr").locator("body[contenteditable=true]")
    body_text = body.inner_text(timeout=3000).strip()
    visible_chips = page.locator(".editor_tag .txt_tag").evaluate_all(
        "els => els.filter(el => !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length)).length"
    )
    return not title_value and not body_text and not visible_chips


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
    if any(part in url for part in ("accounts.kakao.com", "/captcha", "challenge")):
        return True
    is_login_url = "/login" in url
    for selector in ('input[type="password"]', 'input[autocomplete="username"]'):
        try:
            if page.locator(selector).first.is_visible(timeout=250):
                return True
        except (AttributeError, PlaywrightError):
            continue
    if is_login_url:
        text = (page.locator("body").inner_text(timeout=1500) or "").lower()
        if any(word in text for word in ("captcha", "보안 확인", "추가 인증", "본인 확인")):
            return True
        return _first_visible(page, TITLE_SELECTORS) is None
    return False


def wait_for_settled_editor(
    page: Any,
    title: Any,
    body: Any,
    *,
    expected_title: str,
    expected_body_html: str,
    timeout_seconds: float = 10,
    stable_samples: int = 3,
) -> dict[str, Any]:
    """Read the same editor controls after asynchronous paste reaches a stable DOM."""
    deadline = time.monotonic() + timeout_seconds
    previous_snapshot = None
    stable_count = 0
    latest: dict[str, Any] = {}
    while True:
        body_text = body.inner_text(timeout=3000)
        body_html = body.inner_html(timeout=3000)
        title_text = title.evaluate("el => ('value' in el ? el.value : el.innerText)")
        snapshot_signature = (title_text, body_text, body_html)
        if snapshot_signature == previous_snapshot:
            stable_count += 1
        else:
            previous_snapshot = snapshot_signature
            stable_count = 1
        diagnostics = editor_content_diagnostics(
            expected_title, title_text, expected_body_html, body_text, body_html
        )
        latest = {
            "title_text": title_text,
            "body_text": body_text,
            "body_html": body_html,
            "diagnostics": diagnostics,
            "stable_samples": stable_count,
        }
        if body_text.strip() and stable_count >= stable_samples:
            return latest
        if time.monotonic() >= deadline:
            return latest
        page.wait_for_timeout(250)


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
    snapshot = wait_for_settled_editor(
        page,
        title,
        body,
        expected_title=payload.title,
        expected_body_html=payload.body_html,
    )
    diagnostics = snapshot["diagnostics"]
    failures = []
    if not diagnostics["title"]["matches"]:
        failures.append(
            "title mismatch "
            f"(expected_chars={diagnostics['title']['expected_chars']}; "
            f"actual_chars={diagnostics['title']['actual_chars']})"
        )
    if not diagnostics["body"]["matches"]:
        failures.append(
            "body text mismatch "
            f"(expected_chars={diagnostics['body']['expected_chars']}; "
            f"actual_chars={diagnostics['body']['actual_chars']}; "
            f"differences={diagnostics['body']['differences']})"
        )
    missing_markup = [
        name for name, result in diagnostics["formatting"].items()
        if result["expected"] and not result["present"]
    ]
    if missing_markup:
        failures.append("missing formatting: " + ", ".join(missing_markup))
    if not diagnostics["table_cells"]["matches"]:
        failures.append(
            "table cell text/order mismatch "
            f"(expected_tables={diagnostics['table_cells']['expected_tables']}; "
            f"actual_tables={diagnostics['table_cells']['actual_tables']}; "
            f"expected_rows={diagnostics['table_cells']['expected_rows']}; "
            f"actual_rows={diagnostics['table_cells']['actual_rows']})"
        )
    if failures:
        raise TistoryEditorChanged("Editor validation failed: " + "; ".join(failures))

    category_entered = _select_category(page, payload.category)

    tags_entered = False
    tags = _first_visible(
        page,
        ('input[placeholder*="태그"]', 'input[aria-label*="태그"]'),
    )
    if tags is not None:
        try:
            tags_entered = _register_tags(page, tags, tuple(payload.tags))
        except PlaywrightError:
            tags_entered = False

    return EditorEntryResult(
        title_entered=True,
        body_entered=True,
        category_entered=category_entered,
        tags_entered=tags_entered,
    )
