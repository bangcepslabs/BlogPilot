from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse, urlunparse
from xml.etree import ElementTree

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.records import FeedSource, SourceItem

REQUEST_TIMEOUT_SECONDS = 10.0
FEED_COOLDOWN = timedelta(minutes=5)
MAX_FEEDS_PER_RUN = 7
MAX_RESPONSE_BYTES = 2_000_000
MAX_ENTRIES_PER_FEED = 20


@dataclass(frozen=True)
class FeedDefinition:
    name: str
    url: str
    category: str
    allowed_hosts: tuple[str, ...]


FEEDS = (
    FeedDefinition(
        "Microsoft Security",
        "https://www.microsoft.com/en-us/security/blog/feed/",
        "보안",
        ("www.microsoft.com",),
    ),
    FeedDefinition(
        "KISA 보호나라",
        "https://www.boho.or.kr/kr/rss.do?bbsId=B0000133",
        "보안",
        ("www.boho.or.kr", "boho.or.kr"),
    ),
    FeedDefinition("GitHub Blog", "https://github.blog/feed/", "개발", ("github.blog", "blog.github.com")),
    FeedDefinition("Docker Blog", "https://www.docker.com/blog/feed/", "DevOps", ("www.docker.com",)),
    FeedDefinition("Ubuntu Blog", "https://ubuntu.com/blog/feed", "Linux", ("ubuntu.com",)),
    FeedDefinition("OpenAI News", "https://openai.com/news/rss.xml", "AI 소식", ("openai.com",)),
    FeedDefinition("Python Insider", "https://blog.python.org/rss.xml", "Python", ("blog.python.org",)),
)


class _TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip_depth = 0

    def handle_starttag(self, tag, attrs):
        if tag.lower() in {"script", "style", "noscript", "svg"}:
            self.skip_depth += 1

    def handle_endtag(self, tag):
        if tag.lower() in {"script", "style", "noscript", "svg"} and self.skip_depth:
            self.skip_depth -= 1

    def handle_data(self, data):
        if not self.skip_depth:
            self.parts.append(data)


def _plain_text(value: str, limit: int = 1200) -> str:
    parser = _TextExtractor()
    try:
        parser.feed(value)
    except (ValueError, AssertionError):
        return ""
    return re.sub(r"\s+", " ", " ".join(parser.parts)).strip()[:limit]


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def _child_text(element: ElementTree.Element, *names: str) -> str:
    wanted = {name.lower() for name in names}
    for child in element.iter():
        if child is element or _local_name(child.tag) not in wanted:
            continue
        if child.text and child.text.strip():
            return child.text.strip()
        if child.attrib.get("href"):
            return child.attrib["href"].strip()
    return ""


def _parse_date(value: str) -> datetime | None:
    if not value:
        return None
    try:
        parsed = parsedate_to_datetime(value)
    except (TypeError, ValueError, OverflowError):
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError:
            try:
                parsed = datetime.combine(date.fromisoformat(value[:10]), datetime.min.time())
            except ValueError:
                return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _safe_item_url(raw_url: str, feed: FeedDefinition) -> str | None:
    parsed = urlparse(raw_url.strip())
    if parsed.scheme.lower() != "https" or not parsed.hostname or parsed.username or parsed.password:
        return None
    try:
        if parsed.port not in {None, 443}:
            return None
    except ValueError:
        return None
    host = parsed.hostname.lower().rstrip(".")
    if host not in feed.allowed_hosts:
        return None
    return urlunparse(("https", host, parsed.path or "/", "", parsed.query, ""))


def _entries(payload: bytes) -> list[dict[str, str]]:
    root = ElementTree.fromstring(payload)
    local = _local_name(root.tag)
    if local not in {"rss", "feed", "rdf"}:
        raise ValueError("unsupported feed document")
    items = [node for node in root.iter() if _local_name(node.tag) in {"item", "entry"}]
    result = []
    for item in items[:MAX_ENTRIES_PER_FEED]:
        title = _child_text(item, "title")
        url = _child_text(item, "link", "guid")
        date_text = _child_text(item, "pubdate", "published", "updated", "date", "issued")
        summary = _child_text(item, "description", "summary", "content", "encoded")
        if title and url:
            result.append({"title": _plain_text(title, 500), "url": url, "date": date_text, "summary": _plain_text(summary)})
    return result


def seed_feeds(db: Session) -> None:
    existing = set(db.scalars(select(FeedSource.url)).all())
    for definition in FEEDS:
        if definition.url not in existing:
            db.add(
                FeedSource(
                    name=definition.name,
                    url=definition.url,
                    category=definition.category,
                    enabled=True,
                )
            )
    db.commit()


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def collect_feeds(
    db: Session,
    *,
    client: httpx.Client | None = None,
    now: datetime | None = None,
) -> dict[str, int | list[str]]:
    seed_feeds(db)
    current = _as_utc(now or datetime.now(UTC))
    definitions = {definition.url: definition for definition in FEEDS}
    selected = list(db.scalars(select(FeedSource).where(FeedSource.enabled.is_(True)).order_by(FeedSource.id)))
    if len(selected) > MAX_FEEDS_PER_RUN:
        selected = selected[:MAX_FEEDS_PER_RUN]
    owns_client = client is None
    active_client = client or httpx.Client(
        timeout=httpx.Timeout(REQUEST_TIMEOUT_SECONDS),
        follow_redirects=True,
        max_redirects=3,
        headers={"User-Agent": "BlogPilot/0.1 (+local editorial feed reader)", "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml"},
    )
    added = duplicates = skipped = failures = 0
    failure_categories: list[str] = []
    recent_cutoff = current - timedelta(hours=72)
    try:
        for source in selected:
            last_checked = _as_utc(source.last_checked_at)
            if last_checked and current - last_checked < FEED_COOLDOWN:
                skipped += 1
                continue
            source.last_checked_at = current
            source.last_error = ""
            definition = definitions.get(source.url)
            if definition is None:
                source.last_error = "Feed URL is not in the approved source list"
                failures += 1
                failure_categories.append(f"{source.name}:InvalidSource")
                continue
            try:
                feed_url = source.url
                payload = b""
                for _ in range(4):
                    with active_client.stream("GET", feed_url, follow_redirects=False) as response:
                        if response.status_code in {301, 302, 303, 307, 308}:
                            location = response.headers.get("location")
                            if not location:
                                raise ValueError("feed redirected without a location")
                            feed_url = urljoin(feed_url, location)
                            parsed_redirect = urlparse(feed_url)
                            if parsed_redirect.scheme != "https" or parsed_redirect.hostname not in definition.allowed_hosts:
                                raise ValueError("feed redirected outside the approved host list")
                            continue
                        response.raise_for_status()
                        final_host = urlparse(str(response.url)).hostname
                        if final_host not in definition.allowed_hosts:
                            raise ValueError("feed redirected outside the approved host list")
                        content_type = response.headers.get("content-type", "").lower()
                        if not any(kind in content_type for kind in ("xml", "rss", "atom")):
                            raise ValueError("response was not an XML feed")
                        length = response.headers.get("content-length")
                        if length and int(length) > MAX_RESPONSE_BYTES:
                            raise ValueError("feed response exceeded the size limit")
                        chunks = []
                        total = 0
                        for chunk in response.iter_bytes():
                            total += len(chunk)
                            if total > MAX_RESPONSE_BYTES:
                                raise ValueError("feed response exceeded the size limit")
                            chunks.append(chunk)
                        payload = b"".join(chunks)
                        break
                else:
                    raise ValueError("feed exceeded the redirect limit")
                existing_urls = set(db.scalars(select(SourceItem.url)).all())
                for entry in _entries(payload):
                    safe_url = _safe_item_url(entry["url"], definition)
                    if not safe_url:
                        continue
                    if safe_url in existing_urls:
                        duplicates += 1
                        continue
                    published_at = _parse_date(entry["date"])
                    # Keep recent items first; older feed items remain available for context.
                    _ = published_at is not None and published_at >= recent_cutoff
                    db.add(
                        SourceItem(
                            source_name=source.name,
                            title=entry["title"],
                            url=safe_url,
                            published_at=published_at,
                            collected_at=current,
                            summary=entry["summary"],
                            category=source.category,
                        )
                    )
                    existing_urls.add(safe_url)
                    added += 1
                db.commit()
            except (httpx.HTTPError, ElementTree.ParseError, ValueError) as exc:
                source.last_error = f"{type(exc).__name__}: {str(exc)[:400]}"
                failures += 1
                failure_categories.append(f"{source.name}:{type(exc).__name__}")
                db.commit()
    finally:
        if owns_client:
            active_client.close()
    return {
        "added": added,
        "duplicates": duplicates,
        "skipped": skipped,
        "failures": failures,
        "failure_categories": failure_categories,
    }
