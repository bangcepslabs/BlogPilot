import json
from datetime import UTC, datetime, timedelta
from urllib.parse import quote
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import select

from app.models.records import FeedSource, GenerationJob, ScheduledRun, SourceItem
from app.services.research.automation import (
    run_generation_once,
    select_recommended_source_with_diagnostics,
)
from app.services.research.feeds import FEEDS, collect_feeds, seed_feeds
from app.services.research.generation import VerifiedSource, build_generation_prompt
from app.services.scheduler import ensure_scheduler_config, run_collection_once
from app.services.worker_safety import claim_approved_codex_job, set_worker_status


def _item(db, *, title, path, published_at):
    item = SourceItem(
        source_name="GitHub Blog",
        title=title,
        url=f"https://blog.github.com/{path}/",
        summary="Official developer and server security guidance.",
        category="Development",
        published_at=published_at,
    )
    db.add(item)
    db.flush()
    return item


def test_official_feed_catalog_has_25_to_30_unique_feeds():
    assert 25 <= len(FEEDS) <= 30
    assert len({feed.url for feed in FEEDS}) == len(FEEDS)
    assert all(feed.url.startswith("https://") and feed.allowed_hosts for feed in FEEDS)


def test_seed_catalog_is_idempotent_and_preserves_existing_feed_settings(db_session_factory):
    with db_session_factory() as db:
        seed_feeds(db)
        first = db.scalar(select(FeedSource).order_by(FeedSource.id))
        first.enabled = False
        original_category = first.category
        db.commit()

        seed_feeds(db)
        feeds = list(db.scalars(select(FeedSource).order_by(FeedSource.id)))

        assert len(feeds) == len(FEEDS)
        assert feeds[0].enabled is False
        assert feeds[0].category == original_category
        assert len({feed.url for feed in feeds}) == len(FEEDS)


def test_collection_rotates_due_feeds_instead_of_starving_after_first_batch(
    db_session_factory, monkeypatch
):
    monkeypatch.setattr("app.services.research.feeds.MAX_FEEDS_PER_RUN", 3)
    calls = []

    def response(request):
        calls.append(str(request.url))
        item_url = f"https://{request.url.host}/article/{quote(request.url.path, safe='')}"
        xml = (
            "<rss><channel><item><title>Official technical update</title>"
            f"<link>{item_url}</link><pubDate>Sun, 27 Dec 2026 12:00:00 GMT</pubDate>"
            "<description>Security and operations details.</description>"
            "</item></channel></rss>"
        )
        return httpx.Response(
            200, request=request, text=xml, headers={"content-type": "application/rss+xml"}
        )

    now = datetime(2026, 12, 28, 1, 0, tzinfo=UTC)
    with db_session_factory() as db, httpx.Client(transport=httpx.MockTransport(response)) as client:
        first = collect_feeds(db, client=client, now=now)
        second = collect_feeds(db, client=client, now=now + timedelta(minutes=6))

        assert len(calls) == 6
        assert len(set(calls)) == 6
        assert first["added"] == 3
        assert second["added"] == 3
        assert len(first["source_results"]) == 3
        assert len(second["source_results"]) == 3
        assert {row["name"] for row in first["source_results"]}.isdisjoint(
            {row["name"] for row in second["source_results"]}
        )


def test_four_daily_collection_slots_cover_all_27_sources(db_session_factory, monkeypatch):
    monkeypatch.setattr("app.services.research.feeds.MAX_FEEDS_PER_RUN", 7)

    def response(request):
        item_url = f"https://{request.url.host}/article/{quote(request.url.path, safe='')}"
        xml = (
            "<rss><channel><item><title>Official technical update</title>"
            f"<link>{item_url}</link><pubDate>Mon, 28 Dec 2026 00:00:00 GMT</pubDate>"
            "<description>Security and operations details.</description>"
            "</item></channel></rss>"
        )
        return httpx.Response(
            200, request=request, text=xml, headers={"content-type": "application/rss+xml"}
        )

    counts = {}
    slots = (0, 6, 12, 17)
    start = datetime(2026, 12, 28, 6, 0, tzinfo=ZoneInfo("Asia/Seoul"))
    with db_session_factory() as db, httpx.Client(transport=httpx.MockTransport(response)) as client:
        for offset in slots:
            result = collect_feeds(db, client=client, now=start + timedelta(hours=offset))
            names = [row["name"] for row in result["source_results"]]
            assert len(names) == 7
            for name in names:
                counts[name] = counts.get(name, 0) + 1

        assert set(counts) == {feed.name for feed in FEEDS}
        assert max(counts.values()) <= 2
        assert all(counts[feed.name] >= 1 for feed in FEEDS)


def test_collection_rejects_items_without_verified_publication_date(
    db_session_factory, monkeypatch
):
    monkeypatch.setattr("app.services.research.feeds.MAX_FEEDS_PER_RUN", 1)

    def response(request):
        return httpx.Response(
            200,
            request=request,
            text=(
                "<rss><channel><item><title>Official update</title>"
                "<link>https://www.microsoft.com/security/article</link>"
                "<description>Has no publication date.</description></item></channel></rss>"
            ),
            headers={"content-type": "application/rss+xml"},
        )

    with db_session_factory() as db, httpx.Client(transport=httpx.MockTransport(response)) as client:
        result = collect_feeds(db, client=client, now=datetime(2026, 12, 28, tzinfo=UTC))

        assert result["added"] == 0
        assert result["source_results"][0]["invalid_entries"] == 1
        assert db.scalar(select(SourceItem)) is None


def test_recent_72_hour_source_wins_over_higher_scoring_fallback(
    db_session_factory, monkeypatch
):
    from app.services.research import automation

    now = datetime(2026, 12, 28, 1, 0, tzinfo=UTC)
    with db_session_factory() as db:
        recent = _item(db, title="Recent official server update", path="recent", published_at=now - timedelta(hours=10))
        fallback = _item(db, title="Older official server update", path="fallback", published_at=now - timedelta(hours=100))
        db.commit()

        def score(_db, item, *, now):
            return {
                "recommendation_score": 66 if item.id == recent.id else 100,
                "duplicate_blocked": False,
                "potential_duplicate": False,
                "recommendation_reasons": [],
            }

        monkeypatch.setattr(automation, "recommendation_data", score)
        selected, details, diagnosis = select_recommended_source_with_diagnostics(db, now=now)

        assert selected.id == recent.id
        assert details["recommendation_score"] == 66
        assert diagnosis["eligible_72h_count"] == 1
        assert diagnosis["eligible_168h_fallback_count"] == 1
        assert diagnosis["selected_window_hours"] == 72
        assert diagnosis["fallback_used"] is False
        assert fallback.id != selected.id


def test_168_hour_fallback_selects_candidate_and_records_age_context(
    db_session_factory, monkeypatch
):
    from app.services.research import automation

    now = datetime(2026, 12, 28, 1, 0, tzinfo=UTC)
    with db_session_factory() as db:
        item = _item(db, title="Recent official server update", path="fallback", published_at=now - timedelta(hours=100))
        db.commit()
        monkeypatch.setattr(
            automation,
            "recommendation_data",
            lambda *_args, **_kwargs: {
                "recommendation_score": 75,
                "duplicate_blocked": False,
                "potential_duplicate": False,
                "recommendation_reasons": [],
            },
        )

        selected, details, diagnosis = select_recommended_source_with_diagnostics(db, now=now)

        assert selected.id == item.id
        assert details["source_age_hours"] == 100
        assert diagnosis["fallback_used"] is True
        assert diagnosis["selected_window_hours"] == 168
        assert diagnosis["final_eligible_count"] == 1

        verified = VerifiedSource(
            title="Official server update", url=item.url, published_at=item.published_at,
            excerpt="Official evidence about the server update.",
        )
        prompt = build_generation_prompt(item, verified, now=now)
        assert '"source_age_hours": 100' in prompt
        assert "Do not present a source older than 72 hours as breaking or newly published" in prompt


def test_source_just_over_72_hours_uses_fallback_window(db_session_factory, monkeypatch):
    from app.services.research import automation

    now = datetime(2026, 12, 28, 1, 0, tzinfo=UTC)
    with db_session_factory() as db:
        item = _item(
            db,
            title="Official server update",
            path="over-72-hours",
            published_at=now - timedelta(hours=72, minutes=1),
        )
        db.commit()
        monkeypatch.setattr(
            automation,
            "recommendation_data",
            lambda *_args, **_kwargs: {
                "recommendation_score": 75,
                "duplicate_blocked": False,
                "potential_duplicate": False,
                "recommendation_reasons": [],
            },
        )

        selected, _details, diagnosis = select_recommended_source_with_diagnostics(db, now=now)

        assert selected.id == item.id
        assert diagnosis["eligible_72h_count"] == 0
        assert diagnosis["eligible_168h_fallback_count"] == 1
        assert diagnosis["selected_window_hours"] == 168
        assert diagnosis["fallback_used"] is True


def test_low_relevance_and_explicit_promotional_items_are_not_selected(
    db_session_factory, monkeypatch
):
    from app.services.research import automation

    now = datetime(2026, 12, 28, 1, 0, tzinfo=UTC)
    with db_session_factory() as db:
        low = _item(db, title="Company update", path="low-relevance", published_at=now)
        ad = _item(db, title="Sponsored Kubernetes update", path="sponsored", published_at=now)
        db.commit()

        def recommendation(_db, item, *, now):
            return {
                "recommendation_score": 90,
                "technical_relevance": 5 if item.id == low.id else 15,
                "promotional_content": item.id == ad.id,
                "duplicate_blocked": False,
                "potential_duplicate": False,
                "recommendation_reasons": [],
            }

        monkeypatch.setattr(automation, "recommendation_data", recommendation)
        selected, details, diagnosis = select_recommended_source_with_diagnostics(db, now=now)

        assert selected is None and details is None
        assert diagnosis["excluded_low_relevance_count"] == 1
        assert diagnosis["excluded_promotional_content_count"] == 1
        assert diagnosis["final_eligible_count"] == 0


def test_selected_candidate_registers_approved_job_for_mock_worker_claim(
    db_session_factory, monkeypatch
):
    from app.services.research import automation

    now = datetime(2026, 12, 28, 1, 0, tzinfo=UTC)
    with db_session_factory() as db:
        config = ensure_scheduler_config(db)
        config.ai_generation_enabled = True
        config.ai_generation_support_confirmed = True
        config.queue_worker_enabled = True
        set_worker_status(db, available=True, chatgpt_authenticated=True, now=now)
        source = _item(
            db,
            title="Kubernetes server security update",
            path="mock-queue-link",
            published_at=now - timedelta(hours=2),
        )
        db.commit()
        monkeypatch.setattr(
            automation,
            "recommendation_data",
            lambda *_args, **_kwargs: {
                "recommendation_score": 80,
                "technical_relevance": 20,
                "promotional_content": False,
                "duplicate_blocked": False,
                "potential_duplicate": False,
                "recommendation_reasons": [],
            },
        )
        registrations = []

        def mock_register(session, source_item_id, *, now):
            registrations.append(source_item_id)
            job = GenerationJob(
                status="AWAITING_HOST_CLI",
                source_item_id=source_item_id,
                prompt="mock only; no AI provider invoked",
                created_at=now,
            )
            session.add(job)
            session.flush()
            return job

        result = run_generation_once(
            db,
            slot_key="generation:mock-worker-link:09:00",
            scheduled_for=now,
            now=now,
            request_fn=mock_register,
        )
        job = db.get(GenerationJob, result["job_id"])
        claimed = claim_approved_codex_job(db, now=now)

        assert result["status"] == "SUCCEEDED"
        assert registrations == [source.id]
        assert job.approved_for_queue is True
        assert claimed is not None and claimed.id == job.id
        assert claimed.status == "HOST_CLI_RUNNING"


def test_no_candidate_diagnostic_counts_and_schedule_history_are_persisted(
    db_session_factory, monkeypatch
):
    from app.services.research import automation

    now = datetime(2026, 12, 28, 1, 0, tzinfo=UTC)
    with db_session_factory() as db:
        config = ensure_scheduler_config(db)
        config.ai_generation_enabled = True
        config.ai_generation_support_confirmed = True
        config.queue_worker_enabled = True
        set_worker_status(db, available=True, chatgpt_authenticated=True, now=now)

        old = _item(db, title="Old server patch", path="old", published_at=now - timedelta(hours=200))
        requested = _item(db, title="Already requested server patch", path="requested", published_at=now - timedelta(hours=20))
        duplicate = _item(db, title="Similar server security patch", path="duplicate", published_at=now - timedelta(hours=20))
        low_score = _item(db, title="Unrelated notice", path="low-score", published_at=now - timedelta(hours=20))
        db.add(GenerationJob(id=4, status="FAILED_NO_RETRY", source_item_id=requested.id, prompt="fixture"))
        db.commit()

        def recommendation(_db, item, *, now):
            return {
                "recommendation_score": 20 if item.id == low_score.id else 80,
                "duplicate_blocked": item.id == duplicate.id,
                "potential_duplicate": False,
                "recommendation_reasons": [],
            }

        monkeypatch.setattr(automation, "recommendation_data", recommendation)
        result = run_generation_once(
            db,
            slot_key="generation:diagnostic:09:00",
            scheduled_for=now,
            now=now,
            request_fn=lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("must not register")),
        )

        assert result["status"] == "SKIPPED_NO_CANDIDATE"
        diagnosis = result["selection_diagnostics"]
        assert diagnosis["search_target_count"] == 4
        assert diagnosis["excluded_by_age_count"] == 1
        assert diagnosis["excluded_existing_request_count"] == 1
        assert diagnosis["excluded_duplicate_suspected_count"] == 1
        assert diagnosis["excluded_below_score_count"] == 1
        assert diagnosis["final_eligible_count"] == 0
        assert diagnosis["reason_code"] == "NO_ELIGIBLE_CANDIDATE"
        run = db.scalar(select(ScheduledRun).where(ScheduledRun.idempotency_key == "generation:diagnostic:09:00"))
        assert json.loads(run.result_summary)["selection_diagnostics"] == diagnosis
        assert old.id != requested.id


def test_operations_page_shows_feed_outcomes_and_no_candidate_reason(
    client, db_session_factory
):
    with db_session_factory() as db:
        seed_feeds(db)
        db.add(
            ScheduledRun(
                idempotency_key="collection:feed-ui-test",
                task_kind="collection",
                scheduled_for=datetime(2026, 12, 28, tzinfo=UTC),
                started_at=datetime(2026, 12, 28, tzinfo=UTC),
                finished_at=datetime(2026, 12, 28, tzinfo=UTC),
                status="SUCCEEDED",
                result_summary=json.dumps(
                    {
                        "source_results": [
                            {
                                "name": FEEDS[0].name,
                                "status": "COLLECTED",
                                "added": 4,
                                "duplicates": 3,
                                "invalid_entries": 1,
                            }
                        ]
                    },
                    ensure_ascii=False,
                ),
            )
        )
        db.add(
            ScheduledRun(
                idempotency_key="generation:no-candidate-ui-test",
                task_kind="generation",
                scheduled_for=datetime(2026, 12, 28, tzinfo=UTC),
                started_at=datetime(2026, 12, 28, tzinfo=UTC),
                finished_at=datetime(2026, 12, 28, tzinfo=UTC),
                status="SKIPPED_NO_CANDIDATE",
                result_summary=json.dumps(
                    {
                        "selection_diagnostics": {
                            "search_target_count": 91,
                            "excluded_by_age_count": 0,
                            "excluded_missing_publication_date_count": 0,
                            "excluded_existing_request_count": 91,
                            "excluded_duplicate_suspected_count": 0,
                            "excluded_low_relevance_count": 2,
                            "excluded_promotional_content_count": 1,
                            "excluded_below_score_count": 0,
                            "final_eligible_count": 0,
                            "reason": "기존 생성 요청에 연결된 소재 91건을 제외했다.",
                        }
                    },
                    ensure_ascii=False,
                ),
            )
        )
        db.commit()

    response = client.get("/operations")

    assert response.status_code == 200
    assert "공식 RSS/Atom 출처별 최근 결과" in response.text
    assert FEEDS[0].name in response.text
    assert "신규 4" in response.text
    assert "중복 3" in response.text
    assert "기존 생성 요청에 연결된 소재 91건을 제외했다." in response.text
    assert "기술 관련성 미달 2건" in response.text
    assert "광고성 1건" in response.text


def test_collection_schedule_persists_per_source_outcomes(db_session_factory):
    with db_session_factory() as db:
        result = run_collection_once(
            db,
            slot_key="collection:source-summary-test",
            scheduled_for=datetime(2026, 12, 28, tzinfo=UTC),
            collect_fn=lambda _db: {
                "added": 2,
                "duplicates": 1,
                "skipped": 0,
                "failures": 0,
                "source_results": [
                    {
                        "name": "Official test feed",
                        "status": "COLLECTED",
                        "added": 2,
                        "duplicates": 1,
                        "invalid_entries": 3,
                        "entries": 6,
                    }
                ],
            },
            recommend_fn=lambda *_args, **_kwargs: {},
        )
        run = db.scalar(
            select(ScheduledRun).where(
                ScheduledRun.idempotency_key == "collection:source-summary-test"
            )
        )

        assert result["status"] == "SUCCEEDED"
        assert json.loads(run.result_summary)["source_results"] == [
            {
                "name": "Official test feed",
                "status": "COLLECTED",
                "added": 2,
                "duplicates": 1,
                "invalid_entries": 3,
                "entries": 6,
                "error": "",
            }
        ]
