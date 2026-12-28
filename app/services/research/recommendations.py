from __future__ import annotations

import csv
import io
import re
import unicodedata
from datetime import UTC, datetime, timedelta
from difflib import SequenceMatcher
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.article import Article
from app.models.records import ArticleSource, GenerationJob, LegacyPost, SourceItem
from app.services.research.feeds import FEEDS

TRACKING_KEYS = {"fbclid", "gclid", "dclid", "mc_cid", "mc_eid"}
TECH_TERMS = {
    "api", "cloud", "code", "coding", "container", "cve", "database", "developer",
    "devops", "docker", "github", "linux", "malware", "network", "python", "release",
    "security", "server", "software", "vulnerability", "보안", "개발", "서버", "취약점",
    "클라우드", "파이썬", "도커", "리눅스", "업데이트", "코드", "인증", "암호화",
    "algorithm", "ansible", "authentication", "authorization", "backup", "containerd",
    "database migration", "dbaas", "elasticsearch", "endpoint", "firmware", "firewall",
    "developers", "development", "grafana", "helm", "iam", "inference", "json", "k8s",
    "kafka", "kernel",
    "kubernetes", "llm", "load balancer", "mongodb", "mysql", "oauth", "observability",
    "opentelemetry", "patch", "pipeline", "postgresql", "prometheus", "protocol",
    "redis", "replication", "restore", "router", "serverless", "service mesh", "snapshot",
    "supply chain", "telemetry", "terraform", "throughput", "valkey", "virtual machine",
    "zero trust", "알고리즘", "데이터베이스", "백업", "복구", "커널", "쿠버네티스",
    "프로토콜", "파이프라인", "모니터링", "관측성", "인프라", "네트워크", "방화벽",
}
PROMOTIONAL_PATTERNS = re.compile(
    r"\b(?:sponsored(?: content)?|advertisement|promo code|discount code|buy now|limited time offer)\b",
    re.IGNORECASE,
)
TRUSTED_SOURCES = {feed.name for feed in FEEDS}


def normalize_url(value: str) -> str:
    try:
        parsed = urlsplit(value.strip())
        scheme = parsed.scheme.lower()
        host = (parsed.hostname or "").lower().rstrip(".")
        if scheme not in {"http", "https"} or not host or parsed.username or parsed.password:
            return ""
        port = parsed.port
        netloc = host if port is None or (scheme, port) in {("http", 80), ("https", 443)} else f"{host}:{port}"
        path = re.sub(r"/{2,}", "/", parsed.path or "/").rstrip("/")
        query = sorted(
            (key, val)
            for key, val in parse_qsl(parsed.query, keep_blank_values=True)
            if not key.lower().startswith("utm_") and key.lower() not in TRACKING_KEYS
        )
        return urlunsplit((scheme, netloc, path, urlencode(query, doseq=True), ""))
    except (ValueError, UnicodeError):
        return ""


def normalize_title(value: str) -> str:
    folded = unicodedata.normalize("NFKC", value).casefold()
    return "".join(char for char in folded if char.isalnum())[:500]


def _utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _article_titles_and_urls(db: Session) -> tuple[list[str], list[str]]:
    articles = list(db.scalars(select(Article)))
    titles = [normalize_title(article.title) for article in articles]
    sources = list(db.scalars(select(ArticleSource.citation)))
    urls = []
    for citation in sources:
        urls.extend(re.findall(r"https?://[^\s|<>]+", citation))
    return titles, urls


def source_duplicate_check(db: Session, item: SourceItem) -> dict:
    candidate_url = normalize_url(item.url)
    candidate_title = normalize_title(item.title)
    duplicate_reasons: list[str] = []
    titles: list[str] = []

    for other in db.scalars(select(SourceItem).where(SourceItem.id != item.id)):
        if candidate_url and normalize_url(other.url) == candidate_url:
            duplicate_reasons.append("정규화된 원본 URL이 기존 소재와 같다")
        titles.append(normalize_title(other.title))

    for legacy in db.scalars(select(LegacyPost)):
        if candidate_url and legacy.normalized_url == candidate_url:
            duplicate_reasons.append("기존 티스토리 게시글 URL과 같다")
        titles.append(legacy.normalized_title)

    article_titles, article_urls = _article_titles_and_urls(db)
    if candidate_title and candidate_title in article_titles:
        duplicate_reasons.append("기존 BlogPilot 게시글 제목과 같다")
    if candidate_url and any(normalize_url(url) == candidate_url for url in article_urls):
        duplicate_reasons.append("기존 BlogPilot 게시글 출처 URL과 같다")
    if candidate_title and candidate_title in titles:
        duplicate_reasons.append("기존 소재 또는 등록 게시글 제목과 같다")

    job_exists = db.scalar(
        select(GenerationJob.id).where(
            GenerationJob.source_item_id == item.id,
            GenerationJob.status != "FAILED_NO_RETRY",
        ).limit(1)
    ) is not None
    if job_exists:
        duplicate_reasons.append("이미 생성 요청 또는 게시글이 연결되어 있다")

    comparisons = [(title, SequenceMatcher(None, candidate_title, title).ratio())
                   for title in titles if len(candidate_title) >= 8 and len(title) >= 8]
    best = max(comparisons, key=lambda pair: pair[1], default=("", 0.0))
    potential = best[1] >= 0.86 and not duplicate_reasons
    return {
        "duplicate_blocked": bool(duplicate_reasons),
        "duplicate_reasons": list(dict.fromkeys(duplicate_reasons)),
        "potential_duplicate": potential,
        "similar_title": best[0] if potential else "",
        "similarity": round(best[1], 3) if potential else None,
        "generation_status": "완료 또는 진행 중" if job_exists else "미생성",
    }


def recommendation_data(db: Session, item: SourceItem, *, now: datetime | None = None) -> dict:
    current = _utc(now or datetime.now(UTC))
    published = _utc(item.published_at) or _utc(item.collected_at)
    hours = max(0.0, (current - published).total_seconds() / 3600) if published else 10_000
    recency = max(0, min(40, round(40 * max(0, 1 - hours / 168))))
    text = f"{item.title} {item.summary} {item.category}".casefold()
    hits = sum(
        1
        for term in TECH_TERMS
        if (
            bool(re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", text))
            if term.isascii()
            else term in text
        )
    )
    relevance = min(30, hits * 5)
    trust = 20 if item.source_name in TRUSTED_SOURCES else 0

    recent_article_count = db.scalar(
        select(func.count(Article.id)).where(
            Article.category == item.category,
            Article.deleted_at.is_(None),
            Article.created_at >= current - timedelta(days=30),
            Article.created_at <= current,
        )
    ) or 0
    category_count = int(recent_article_count)
    diversity = max(0, 10 - category_count * 2)
    breakdown = {"recency": recency, "relevance": relevance, "trust": trust, "diversity": diversity}
    reasons = [
        f"최신성 {recency}/40점 ({hours:.0f}시간 전 기준)",
        f"기술 관련성 {relevance}/30점 ({hits}개 고유 기술 키워드 일치)",
        f"출처 신뢰도 {trust}/20점",
        f"주제 다양성 {diversity}/10점",
    ]
    duplicate = source_duplicate_check(db, item)
    return {
        **breakdown,
        "recommendation_score": sum(breakdown.values()),
        "score_breakdown": breakdown,
        "technical_relevance": relevance,
        "promotional_content": bool(
            PROMOTIONAL_PATTERNS.search(f"{item.title} {item.summary}")
        ),
        "recommendation_reasons": reasons,
        **duplicate,
    }


def import_legacy_csv(db: Session, content: str) -> dict:
    if len(content.encode("utf-8")) > 1_000_000:
        return {"imported": 0, "skipped": 0, "errors": ["CSV must be at most 1 MB"]}
    reader = csv.DictReader(io.StringIO(content.lstrip("\ufeff")))
    if not reader.fieldnames:
        return {"imported": 0, "skipped": 0, "errors": ["CSV header is required"]}
    headers = {name.strip().casefold(): name for name in reader.fieldnames if name}
    title_key = next((headers[key] for key in ("title", "제목") if key in headers), None)
    url_key = next((headers[key] for key in ("url", "주소") if key in headers), None)
    if not title_key or not url_key:
        return {"imported": 0, "skipped": 0, "errors": ["CSV must have title and url columns"]}

    imported = skipped = 0
    errors = []
    existing_urls = set(db.scalars(select(LegacyPost.normalized_url)))
    for index, row in enumerate(reader, start=2):
        if index > 1001:
            errors.append("CSV must contain at most 1000 data rows")
            break
        title = (row.get(title_key) or "").strip()
        url = (row.get(url_key) or "").strip()
        normalized_url = normalize_url(url)
        if not title or len(title) > 500:
            errors.append(f"row {index}: title is required and must be at most 500 characters")
            continue
        if len(url) > 2000:
            errors.append(f"row {index}: URL must be at most 2000 characters")
            continue
        if not normalized_url:
            errors.append(f"row {index}: URL must use http or https")
            continue
        if normalized_url in existing_urls:
            skipped += 1
            continue
        db.add(LegacyPost(title=title, url=url, normalized_title=normalize_title(title), normalized_url=normalized_url))
        existing_urls.add(normalized_url)
        imported += 1
    db.commit()
    return {"imported": imported, "skipped": skipped, "errors": errors}
