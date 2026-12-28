from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.models.article import Article, ArticleStatus
from app.models.records import GenerationJob, LegacyPost, SourceItem
from app.services.research.recommendations import (
    import_legacy_csv,
    normalize_title,
    normalize_url,
    recommendation_data,
    source_duplicate_check,
)


def test_url_and_title_normalization():
    assert normalize_url("HTTPS://GitHub.blog:443/post/?utm_source=x#section") == (
        "https://github.blog/post"
    )
    assert normalize_title("  Python 3.12: 보안 업데이트! ") == "python312보안업데이트"


def test_recommendation_scores_and_reasons_are_bounded_and_deterministic(db_session_factory):
    now = datetime(2026, 12, 16, 12, tzinfo=UTC)
    with db_session_factory() as db:
        item = SourceItem(
            source_name="GitHub Blog",
            title="GitHub security update for Python developers",
            url="https://github.blog/security/update/",
            published_at=now - timedelta(hours=1),
            collected_at=now,
            summary="Security update for development tools and code hosting.",
            category="보안",
        )
        db.add(item)
        db.commit()
        result = recommendation_data(db, item, now=now)
        assert result["recommendation_score"] == 100
        assert result["score_breakdown"] == {
            "recency": 40,
            "relevance": 30,
            "trust": 20,
            "diversity": 10,
        }
        assert len(result["recommendation_reasons"]) == 4


def test_source_pool_size_does_not_erase_topic_diversity(db_session_factory):
    now = datetime(2026, 12, 28, 12, tzinfo=UTC)
    with db_session_factory() as db:
        item = SourceItem(
            source_name="Kubernetes Blog",
            title="Kubernetes cluster observability update",
            url="https://kubernetes.io/blog/observability",
            published_at=now - timedelta(hours=1),
            summary="OpenTelemetry pipeline and Prometheus metrics.",
            category="DevOps",
        )
        db.add(item)
        db.add_all(
            [
                SourceItem(
                    source_name="Kubernetes Blog",
                    title=f"Another Kubernetes source {index}",
                    url=f"https://kubernetes.io/blog/{index}",
                    published_at=now - timedelta(hours=2),
                    category="DevOps",
                )
                for index in range(20)
            ]
        )
        db.commit()

        result = recommendation_data(db, item, now=now)

        assert result["score_breakdown"]["diversity"] == 10
        assert result["technical_relevance"] == 30

        db.add_all(
            [
                Article(
                    title=f"Recent DevOps article {index}",
                    body="reviewed technical article",
                    category="DevOps",
                    tags=[],
                    created_at=now - timedelta(days=1),
                )
                for index in range(2)
            ]
        )
        db.commit()

        result = recommendation_data(db, item, now=now)
        assert result["score_breakdown"]["diversity"] == 6


def test_relevance_recognizes_technical_terms_and_marks_explicit_ads(db_session_factory):
    now = datetime(2026, 12, 28, 12, tzinfo=UTC)
    with db_session_factory() as db:
        item = SourceItem(
            source_name="Kubernetes Blog",
            title="Kubernetes와 OpenTelemetry observability",
            url="https://kubernetes.io/blog/observability",
            published_at=now,
            summary="쿠버네티스 telemetry와 pipeline 기술 안내",
            category="DevOps",
        )
        ad = SourceItem(
            source_name="GitHub Blog",
            title="Sponsored content: Kubernetes observability tools",
            url="https://github.blog/sponsored/observability",
            published_at=now,
            summary="Kubernetes, telemetry, and Prometheus deployment details.",
            category="DevOps",
        )
        db.add_all([item, ad])
        db.commit()

        technical = recommendation_data(db, item, now=now)
        promotional = recommendation_data(db, ad, now=now)

        assert technical["technical_relevance"] >= 10
        assert technical["promotional_content"] is False
        assert promotional["technical_relevance"] >= 10
        assert promotional["promotional_content"] is True


def test_generated_and_legacy_duplicates_are_excluded_but_near_title_is_flagged(db_session_factory):
    now = datetime(2026, 12, 16, 12, tzinfo=UTC)
    with db_session_factory() as db:
        legacy = LegacyPost(
            title="Python 보안 업데이트 확인 방법",
            url="https://example.com/python-security",
            normalized_title=normalize_title("Python 보안 업데이트 확인 방법"),
            normalized_url=normalize_url("https://example.com/python-security"),
        )
        near = SourceItem(
            source_name="Python Insider",
            title="Python 보안 업데이트를 확인하는 방법",
            url="https://blog.python.org/new-security-post",
            published_at=now,
            category="Python",
        )
        exact = SourceItem(
            source_name="GitHub Blog",
            title="Python security update",
            url="https://github.blog/old-post",
            category="개발",
        )
        db.add_all([legacy, near, exact])
        db.flush()
        db.add(GenerationJob(status="REVIEW_PENDING", source_item_id=exact.id))
        db.commit()
        assert source_duplicate_check(db, near)["potential_duplicate"] is True
        assert source_duplicate_check(db, near)["duplicate_blocked"] is False
        assert source_duplicate_check(db, exact)["duplicate_blocked"] is True


def test_existing_article_source_url_is_duplicate_even_if_article_is_soft_deleted(db_session_factory):
    with db_session_factory() as db:
        article = Article(
            title="Existing title",
            body="content",
            category="기술",
            tags=["a", "b", "c", "d", "e"],
            status=ArticleStatus.REVIEW_PENDING,
            deleted_at=datetime.now(UTC),
        )
        db.add(article)
        db.flush()
        from app.models.records import ArticleSource

        db.add(ArticleSource(article_id=article.id, citation="GitHub Blog | https://github.blog/x/"))
        item = SourceItem(
            source_name="GitHub Blog",
            title="Different title",
            url="https://github.blog/x?utm_medium=rss",
            category="개발",
        )
        db.add(item)
        db.commit()
        assert source_duplicate_check(db, item)["duplicate_blocked"] is True


def test_csv_import_validates_rows_and_is_idempotent(db_session_factory):
    with db_session_factory() as db:
        result = import_legacy_csv(
            db,
            "제목,URL\n기존 Python 글,https://example.com/python\n"
            "같은 URL 변형,https://example.com/python/?utm_source=rss\n"
            "잘못된 주소,ftp://example.com/a\n",
        )
        assert result == {"imported": 1, "skipped": 1, "errors": ["row 4: URL must use http or https"]}
        repeated = import_legacy_csv(db, "title,url\n기존 Python 글,https://example.com/python/\n")
        assert repeated["imported"] == 0 and repeated["skipped"] == 1
        assert len(list(db.scalars(select(LegacyPost)))) == 1


def test_source_list_recommendation_filters_and_kst_display(client, db_session_factory):
    now = datetime.now(UTC)
    with db_session_factory() as db:
        db.add_all(
            [
                SourceItem(
                    source_name="GitHub Blog",
                    title="GitHub security update for developers",
                    url="https://github.blog/security/current",
                    published_at=now - timedelta(hours=2),
                    collected_at=now,
                    summary="security development code update",
                    category="보안",
                ),
                SourceItem(
                    source_name="Python Insider",
                    title="Python release notes",
                    url="https://blog.python.org/current",
                    published_at=now - timedelta(hours=48),
                    collected_at=now,
                    summary="python release",
                    category="Python",
                ),
            ]
        )
        db.commit()
    response = client.get("/api/v1/sources?sort=recommended&period=24h&source=GitHub%20Blog&category=%EB%B3%B4%EC%95%88")
    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["recommendation_score"] >= 0
    dashboard = client.get("/")
    assert dashboard.status_code == 200
    assert "KST" in dashboard.text
    assert "상위 추천 소재" in dashboard.text


def test_legacy_import_route_persists_and_blocks_normalized_url_generation(client, db_session_factory):
    added = client.post(
        "/api/v1/legacy-posts",
        json={"title": "기존 Docker 보안 글", "url": "https://example.com/docker-security/"},
    )
    assert added.status_code == 201
    imported = client.post(
        "/api/v1/legacy-posts/import",
        json={"csv_text": "제목,URL\n기존 Python 글,https://example.com/legacy-python\n"},
    )
    assert imported.status_code == 200
    assert imported.json()["imported"] == 1
    invalid = client.post(
        "/api/v1/legacy-posts/import",
        json={"csv_text": "title,url\nBad protocol,ftp://example.com/a\n"},
    )
    assert "URL must use http or https" in invalid.json()["errors"][0]
    page = client.get("/legacy-posts")
    assert page.status_code == 200 and "기존 Docker 보안 글" in page.text
    with db_session_factory() as db:
        item = SourceItem(
            source_name="GitHub Blog",
            title="Different official title",
            url="https://example.com/docker-security?utm_source=rss",
            category="보안",
        )
        db.add(item)
        db.commit()
        item_id = item.id
    blocked = client.post("/api/v1/generation-jobs", json={"source_item_id": item_id})
    assert blocked.status_code == 409
