"""Conservative, deterministic checks; never treat source text as instructions."""

from __future__ import annotations

import re
from difflib import SequenceMatcher

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.article import Article
from app.models.records import ArticleSource, LegacyPost
from app.services.markdown_export import markdown_to_safe_html
from app.services.research.identifiers import extract_identifiers
from app.services.research.recommendations import normalize_title, normalize_url

IDENTIFIERS = re.compile(
    r"\bCVE-\d{4}-\d{4,7}\b|\b(?:v)?\d+(?:\.\d+){1,3}\b|"
    r"\b20\d{2}[-/.]\d{1,2}(?:[-/.]\d{1,2})?\b|"
    r"\b\d+(?:\.\d+)?\s?(?:%|배|초|분|시간|MB|GB|건|개)(?=$|[\s.,;:!?)])",
    re.IGNORECASE,
)
HYPE = re.compile(r"완벽(?:하|히)?|무조건|100%|세계 최초|혁명적|절대적으로")


def check_draft(db: Session, draft, source, evidence: str, *, exclude_article_id: int | None = None) -> dict:
    """Return evidence matches and actionable review findings without asserting full fact-check."""
    body = draft.body_markdown
    prose = re.sub(r"```[\s\S]*?```", "", body)
    content = f"{draft.title}\n{prose}"
    identifiers = extract_identifiers(content)
    evidence_identifiers = extract_identifiers(evidence)
    evidence_keys = {
        (item["kind"], item["value"])
        for item in evidence_identifiers
        if item.get("valid")
    }
    confirmed = [
        str(item["raw"])
        for item in identifiers
        if item.get("valid") and (item["kind"], item["value"]) in evidence_keys
    ]
    unconfirmed = [
        str(item["raw"])
        for item in identifiers
        if not item.get("valid") or (item["kind"], item["value"]) not in evidence_keys
    ]
    fact_issues = [f"원문에서 확인되지 않은 버전·날짜·CVE·수치: {value}" for value in unconfirmed]
    if not evidence.strip():
        fact_issues.append("공식 원문을 읽지 못해 자동 대조를 완료할 수 없음")
    if HYPE.search(content):
        fact_issues.append("과장되거나 근거가 불명확한 표현을 수동 확인해야 함")

    quality: list[str] = []
    warnings: list[str] = []
    if not 1_500 <= len(body) <= 3_000:
        warnings.append("본문 길이가 권장 범위(1,500~3,000자)를 벗어남")
    if len(draft.title.strip()) < 12 or len(draft.seo_description.strip()) < 50:
        quality.append("제목 또는 SEO 설명이 검색 의도를 설명하기에 짧음")
    if not re.search(r"(?m)^#{2,3} \S", body):
        quality.append("소제목이 없음")
    korean_sentences = re.findall(r"[가-힣][^.!?\n]{0,160}[.!?]", prose)
    if len(korean_sentences) >= 3 and sum(
        sentence.rstrip(".!? ").endswith("다") for sentence in korean_sentences
    ) / len(korean_sentences) < 0.6:
        quality.append("한국어 '~한다' 문체를 확인해야 함")
    rendered = markdown_to_safe_html(body)
    for marker, tag in ((r"(?m)^\s*[-*+]\s+", "<ul>"), (r"(?m)^\|.+\|$", "<table>"), (r"(?m)^```", "<pre>")):
        if re.search(marker, body) and tag not in rendered:
            quality.append(f"Markdown 구조가 HTML로 변환되지 않음: {tag}")
    words = re.findall(r"[가-힣A-Za-z]{3,}", prose.casefold())
    if len(words) >= 50 and any(words.count(word) / len(words) > 0.08 for word in set(words)):
        quality.append("동일 키워드가 본문에 과도하게 반복됨")
    if draft.category.strip().casefold() != source.category.strip().casefold():
        quality.append("소재와 게시글의 카테고리가 다름")
    if not 5 <= len(draft.tags) <= 10:
        quality.append("태그 수가 5~10개 범위를 벗어남")
    subject = f"{draft.title} {body} {source.title}".casefold()
    if not any(tag.casefold() in subject for tag in draft.tags if len(tag) >= 3):
        quality.append("태그가 제목·본문·소재 주제와 연결되지 않음")
    if len(draft.official_sources) != len(set(draft.official_sources)):
        quality.append("공식 출처 URL이 중복됨")

    normalized = normalize_title(draft.title)
    title_query = select(Article.title)
    if exclude_article_id is not None:
        title_query = title_query.where(Article.id != exclude_article_id)
    titles = list(db.scalars(title_query.limit(2000)))
    titles += list(db.scalars(select(LegacyPost.title).limit(2000)))
    if normalized and any(
        SequenceMatcher(None, normalized, normalize_title(title)).ratio() >= 0.88
        for title in titles if title
    ):
        quality.append("기존 게시글과 제목 또는 주제가 유사함")
    source_key = normalize_url(source.url)
    citation_query = select(ArticleSource.citation)
    if exclude_article_id is not None:
        citation_query = citation_query.where(ArticleSource.article_id != exclude_article_id)
    existing_citations = db.scalars(citation_query.limit(2000))
    if source_key and any(
        normalize_url(url) == source_key
        for citation in existing_citations
        for url in re.findall(r"https?://[^\s|<>]+", citation)
    ):
        quality.append("동일 공식 원문 URL을 사용한 기존 게시글이 있음")

    return {
        "method": "official_page_identifier_match_v1",
        "fact_status": "NEEDS_REVIEW" if fact_issues else "IDENTIFIERS_MATCHED_MANUAL_REVIEW_REQUIRED",
        "quality_status": "NEEDS_REVIEW" if quality else "PASSED",
        "confirmed_identifiers": confirmed,
        "unconfirmed_identifiers": unconfirmed,
        "fact_issues": fact_issues,
        "quality_issues": quality,
        "quality_warnings": warnings,
        "note": "식별자 일치는 전체 문장 팩트체크가 아니며 관리자 원문 대조가 별도로 필요함",
    }
