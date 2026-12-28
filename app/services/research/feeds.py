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
    FeedDefinition("AWS News Blog", "https://aws.amazon.com/blogs/aws/feed/", "Cloud", ("aws.amazon.com",)),
    FeedDefinition("AWS Security Blog", "https://aws.amazon.com/blogs/security/feed/", "Security", ("aws.amazon.com",)),
    FeedDefinition("AWS DevOps Blog", "https://aws.amazon.com/blogs/devops/feed/", "DevOps", ("aws.amazon.com",)),
    FeedDefinition("AWS Database Blog", "https://aws.amazon.com/blogs/database/feed/", "Database", ("aws.amazon.com",)),
    FeedDefinition("AWS Architecture Blog", "https://aws.amazon.com/blogs/architecture/feed/", "Cloud", ("aws.amazon.com",)),
    FeedDefinition("Google Cloud Blog", "https://cloudblog.withgoogle.com/rss", "Cloud", ("cloudblog.withgoogle.com", "cloud.google.com")),
    FeedDefinition("Google Cloud Security", "https://cloudblog.withgoogle.com/products/identity-security/rss/", "Security", ("cloudblog.withgoogle.com", "cloud.google.com")),
    FeedDefinition("Kubernetes Blog", "https://kubernetes.io/feed.xml", "DevOps", ("kubernetes.io",)),
    FeedDefinition("Kubernetes CVE Feed", "https://kubernetes.io/docs/reference/issues-security/official-cve-feed/feed.xml", "Security", ("kubernetes.io", "github.com")),
    FeedDefinition("CNCF Blog", "https://www.cncf.io/blog/feed/", "Cloud", ("www.cncf.io", "cncf.io")),
    FeedDefinition("Cloudflare Blog", "https://blog.cloudflare.com/rss/", "Security", ("blog.cloudflare.com",)),
    FeedDefinition("GitLab Blog", "https://about.gitlab.com/atom.xml", "DevOps", ("about.gitlab.com",)),
    FeedDefinition("Go Blog", "https://go.dev/blog/feed.atom", "Development", ("go.dev",)),
    FeedDefinition("Grafana Blog", "https://grafana.com/blog/index.xml", "DevOps", ("grafana.com",)),
    FeedDefinition("Elastic Blog", "https://www.elastic.co/blog/feed", "Database", ("www.elastic.co", "elastic.co")),
    FeedDefinition("Microsoft Azure Blog", "https://azure.microsoft.com/en-us/blog/feed/", "Cloud", ("azure.microsoft.com",)),
    FeedDefinition("Microsoft DevBlogs", "https://devblogs.microsoft.com/feed/", "Development", ("devblogs.microsoft.com",)),
    FeedDefinition("MongoDB Blog", "https://www.mongodb.com/blog/rss", "Database", ("www.mongodb.com",)),
    FeedDefinition("Databricks Blog", "https://www.databricks.com/feed", "Database", ("www.databricks.com",)),
    FeedDefinition("GitHub Changelog", "https://github.blog/changelog/feed/", "Development", ("github.blog", "blog.github.com")),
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
) -> dict[str, int | list[str] | list[dict[str, str | int]]]:
    seed_feeds(db)
    current = _as_utc(now or datetime.now(UTC))
    definitions = {definition.url: definition for definition in FEEDS}
    enabled = list(
        db.scalars(
            select(FeedSource)
            .where(FeedSource.enabled.is_(True))
            .order_by(FeedSource.last_checked_at.asc().nulls_first(), FeedSource.id)
        )
    )
    selected = []
    cooldown_skipped = 0
    for source in enabled:
        last_checked = _as_utc(source.last_checked_at)
        if last_checked and current - last_checked < FEED_COOLDOWN:
            cooldown_skipped += 1
        else:
            selected.append(source)
    selected = selected[:MAX_FEEDS_PER_RUN]
    owns_client = client is None
    active_client = client or httpx.Client(
        timeout=httpx.Timeout(REQUEST_TIMEOUT_SECONDS),
        follow_redirects=True,
        max_redirects=3,
        headers={"User-Agent": "BlogPilot/0.1 (+local editorial feed reader)", "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml"},
    )
    added = duplicates = failures = 0
    source_results: list[dict[str, str | int]] = []
    failure_categories: list[str] = []
    try:
        for source in selected:
            source_added = source_duplicates = invalid_entries = 0
            source.last_checked_at = current
            source.last_error = ""
            definition = definitions.get(source.url)
            if definition is None:
                source.last_error = "Feed URL is not in the approved source list"
                failures += 1
                failure_categories.append(f"{source.name}:InvalidSource")
                source_results.append({
                    "name": source.name, "status": "FAILED", "added": 0,
                    "duplicates": 0, "invalid_entries": 0, "error": "InvalidSource",
                })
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
                            redirect_host = (parsed_redirect.hostname or "").lower().rstrip(".")
                            if parsed_redirect.scheme.lower() != "https" or redirect_host not in definition.allowed_hosts:
                                raise ValueError("feed redirected outside the approved host list")
                            continue
                        response.raise_for_status()
                        final_host = (urlparse(str(response.url)).hostname or "").lower().rstrip(".")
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
                entries = _entries(payload)
                for entry in entries:
                    safe_url = _safe_item_url(entry["url"], definition)
                    published_at = _parse_date(entry["date"])
                    if not safe_url or published_at is None:
                        invalid_entries += 1
                        continue
                    if safe_url in existing_urls:
                        duplicates += 1
                        source_duplicates += 1
                        continue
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
                    source_added += 1
                db.commit()
                source_results.append({
                    "name": source.name,
                    "status": "COLLECTED",
                    "added": source_added,
                    "duplicates": source_duplicates,
                    "invalid_entries": invalid_entries,
                    "entries": len(entries),
                    "error": "",
                })
            except (httpx.HTTPError, ElementTree.ParseError, ValueError) as exc:
                source.last_error = f"{type(exc).__name__}: {str(exc)[:400]}"
                failures += 1
                failure_categories.append(f"{source.name}:{type(exc).__name__}")
                db.commit()
                source_results.append({
                    "name": source.name,
                    "status": "FAILED",
                    "added": source_added,
                    "duplicates": source_duplicates,
                    "invalid_entries": invalid_entries,
                    "error": f"{type(exc).__name__}: {str(exc)[:160]}",
                })
    finally:
        if owns_client:
            active_client.close()
    return {
        "added": added,
        "duplicates": duplicates,
        "skipped": cooldown_skipped,
        "failures": failures,
        "failure_categories": failure_categories,
        "source_results": source_results,
    }
