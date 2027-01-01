import json
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.models.article import Article, ArticleStatus
from app.models.records import (
    ArticleSource,
    GenerationJob,
    PublicationLog,
    SourceItem,
    ValidationResult,
)
from app.services.research.auto_approval import automatic_approval_checks, evaluate_fact_claims
from app.services.research.content_checks import check_draft
from app.services.research.revalidation import revalidate_edited_article


def _draft(body: str, title: str = "SPIRE 기술 검증 가이드"):
    return SimpleNamespace(
        title=title,
        body_markdown=body,
        seo_description="공식 원문에 기반해 SPIRE 서명 알고리즘의 기술 검증 방법과 주의사항을 구체적으로 정리한다.",
        category="보안",
        tags=["보안", "SPIRE", "서명", "검증", "알고리즘"],
        official_sources=["https://example.org/official"],
    )


def _source(db, excerpt: str) -> SourceItem:
    source = SourceItem(
        source_name="CNCF Blog", title="SPIRE signing algorithm guidance",
        url="https://example.org/official", category="보안",
        published_at=datetime(2026, 12, 25, tzinfo=UTC), collected_at=datetime.now(UTC),
    )
    db.add(source)
    db.flush()
    return source


@pytest.mark.parametrize(
    "claim_date",
    ["December 25, 2026", "2026년 12월 25일", "2026/12/25", "2026-12-25"],
)
def test_equivalent_date_formats_match_official_evidence(db_session_factory, claim_date):
    with db_session_factory() as db:
        source = _source(db, "The announcement was published on December 25, 2026.")
        report = check_draft(
            db, _draft(f"## 날짜\n\n공식 자료의 날짜는 {claim_date}이다."), source,
            "The announcement was published on December 25, 2026.",
        )
        assert report["fact_issues"] == []


def test_different_or_invalid_dates_remain_unconfirmed(db_session_factory):
    with db_session_factory() as db:
        source = _source(db, "The announcement was published on December 25, 2026.")
        for value in ("2026-12-26", "2026-02-30"):
            report = check_draft(
                db, _draft(f"## 날짜\n\n공식 자료의 날짜는 {value}이다."), source,
                "The announcement was published on December 25, 2026.",
            )
            assert report["fact_issues"]


def test_korean_dates_and_quantities_match_equivalent_official_english_units(db_session_factory):
    evidence = (
        "The 2026 Octoverse report reports 17.9 billion pushes and 34.3 billion commits "
        "in the 12 months ending September 30, alongside a sharp rise in agent-led work. "
        "Ashley Willis shares what she hands off to roughly 40 automations."
    )
    body = (
        "## \uc9d1\uacc4 \ubc94\uc704\n\n"
        "2026\ub144 9\uc6d4 30\uc77c\uae4c\uc9c0 12\uac1c\uc6d4 \ub3d9\uc548 179\uc5b5 \uac74\uc758 push\uc640 "
        "343\uc5b5 \uac74\uc758 commit\uc774 \uc9d1\uacc4\ub410\ub2e4. "
        "\uc0ac\ub840\uc5d0\uc11c\ub294 \uc57d 40\uac1c\uc758 \uc790\ub3d9\ud654\ub97c \uc0ac\uc6a9\ud588\ub2e4."
    )
    with db_session_factory() as db:
        source = _source(db, evidence)
        report = check_draft(db, _draft(body), source, evidence)
    assert report["unconfirmed_identifiers"] == []


def test_hours_are_not_equivalent_to_months():
    from app.services.research.identifiers import extract_identifiers, identifier_supported

    claim = extract_identifiers("The interval was 12\uc2dc\uac04.")
    evidence = extract_identifiers("The report covers the 12 months ending September 30.")
    assert identifier_supported(claim, evidence)[0] is False


def test_hyphenated_node_scale_and_terminal_version_period_match_source():
    from app.services.research.identifiers import extract_identifiers, identifier_supported

    claim = extract_identifiers("Kubernetes v1.37에서 5,000개 노드 테스트를 수행했다.")
    evidence = extract_identifiers(
        "The v1.37 release reports 5,000-node scale tests."
    )

    assert {item["value"] for item in claim} == {"v1.37", "5000|count"}
    assert {item["value"] for item in evidence} == {"v1.37", "5000|count"}
    assert identifier_supported(claim, evidence) == (True, [])


def test_terminal_period_is_allowed_but_version_continuation_is_not_truncated():
    from app.services.research.identifiers import extract_identifiers

    terminal = extract_identifiers("The release is v1.37.")
    continued = extract_identifiers("The release is v1.37.0.2.")

    assert [item["value"] for item in terminal] == ["v1.37"]
    assert [item["value"] for item in continued] == ["v1.37.0.2"]


def test_official_quote_matching_ignores_html_whitespace_before_punctuation():
    sentence = "The benchmark used etcd, lifting throughput to 1,800 QPS."
    claim = {
        "claim": sentence,
        "source_sentence": sentence,
        "source_quote": sentence,
    }

    results, all_supported = evaluate_fact_claims(
        [claim], "The benchmark used etcd , lifting throughput to 1,800 QPS."
    )

    assert all_supported is True
    assert results[0]["source_quote_present"] is True


@pytest.mark.parametrize(
    ("claim", "translation", "sentence", "expected"),
    [
        (
            "이전 릴리스 이후 요청당 할당 바이트는 30% 감소했다.",
            "Since the last release, contributors cut per-request bytes allocated by 30%.",
            "Since last release, contributors reduced overall per-request bytes allocated by 30%.",
            True,
        ),
        (
            "원본 객체 크기의 최대 150배에 해당하는 바이트가 할당된다.",
            "The object update allocates up to 150 times more bytes than the original object size.",
            "The object update allocates up to 150× more bytes than the original object size.",
            True,
        ),
        (
            "이전 릴리스 이후 요청당 할당 바이트는 30% 감소했다.",
            "Since the last release, contributors increased per-request bytes allocated by 30%.",
            "Since last release, contributors reduced overall per-request bytes allocated by 30%.",
            False,
        ),
        (
            "이전 릴리스 이후 요청당 할당 바이트는 30% 감소했다.",
            "Since the last release, contributors cut per-request bytes allocated by 40%.",
            "Since last release, contributors reduced overall per-request bytes allocated by 30%.",
            False,
        ),
        (
            "Pod 쓰기 한계는 1,800 QPS에서 4,800 QPS로 높아졌고 API 서버 CPU는 54% 줄었다.",
            "The healthy write ceiling for Pod objects increased from 1,800 QPS to 4,800 QPS, while API server CPU decreased by 54%.",
            "Write throughput scaled in direct proportion, lifting the healthy write ceiling of Pod objects from 1,800 QPS to 4,800 QPS while cutting API server CPU by 54%.",
            True,
        ),
        (
            "Pod 쓰기 한계는 1,800 QPS에서 4,800 QPS로 높아졌고 API 서버 CPU는 54% 줄었다.",
            "If API server CPU decreased by 54%, the healthy write ceiling increased from 1,800 QPS to 4,800 QPS.",
            "Write throughput scaled in direct proportion, lifting the healthy write ceiling of Pod objects from 1,800 QPS to 4,800 QPS while cutting API server CPU by 54%.",
            False,
        ),
        (
            "kube-apiserver는 전체 객체를 Protobuf로 직렬화해 etcd에 저장한다.",
            "kube-apiserver serializes the full object to Protobuf for etcd.",
            "kube-apiserver serializes the full object to Protobuf for etcd.",
            True,
        ),
        (
            "kube-apiserver는 전체 객체를 Protobuf로 직렬화해 etcd에 저장한다.",
            "kube-apiserver serializes the full object to Protobuf for an in-memory cache.",
            "kube-apiserver serializes the full object to Protobuf for an in-memory cache.",
            False,
        ),
        (
            "할당 한계에 도달하면 kube-apiserver는 시간 기반 및 충돌 기반 대체 경로를 실행한다.",
            "Hitting the allocation limit trips time-based and conflict-driven fallbacks within kube-apiserver.",
            "Hitting the allocation limit slows down all in-flight operations in the Go runtime, tripping time-based and conflict-driven fallbacks within kube-apiserver.",
            True,
        ),
        (
            "할당 한계에 도달하면 kube-apiserver는 시간 기반 및 충돌 기반 대체 경로를 실행할 수 있다.",
            "Hitting the allocation limit may trip time-based and conflict-driven fallbacks within kube-apiserver.",
            "Hitting the allocation limit slows down all in-flight operations in the Go runtime, tripping time-based and conflict-driven fallbacks within kube-apiserver.",
            False,
        ),
        (
            "Pod 쓰기 한계는 1,800 QPS에서 4,800 QPS로 높아졌다.",
            "The healthy write ceiling increased from 4,800 QPS to 1,800 QPS.",
            "The healthy write ceiling increased from 1,800 QPS to 4,800 QPS.",
            False,
        ),
    ],
)
def test_article8_translation_equivalence_and_fact_distortion_are_separated(
    claim, translation, sentence, expected
):
    from app.services.research.auto_approval import evaluate_fact_claims

    record = {
        "claim": claim,
        "claim_translation": translation,
        "source_sentence": sentence,
        "source_quote": sentence,
    }

    results, all_supported = evaluate_fact_claims([record], sentence)

    assert all_supported is expected
    assert results[0]["supported"] is expected


def test_unrelated_negation_in_adjacent_source_clause_does_not_poison_supported_claim():
    from app.services.research.auto_approval import evaluate_fact_claims

    sentence = "The write ceiling increased from 1,800 QPS to 4,800 QPS, without changing etcd."
    record = {
        "claim": "쓰기 한계가 1,800 QPS에서 4,800 QPS로 증가했다.",
        "claim_translation": "The write ceiling increased from 1,800 QPS to 4,800 QPS.",
        "source_sentence": sentence,
        "source_quote": sentence,
    }

    results, all_supported = evaluate_fact_claims([record], sentence)

    assert all_supported is True
    assert results[0]["supported"] is True


def test_generation_prompt_requires_evidence_ledger_before_article_drafting():
    from app.services.research.generation import VerifiedSource, build_generation_prompt

    item = SourceItem(
        source_name="Official source", title="Official source title",
        url="https://example.org/official", published_at=datetime(2026, 12, 30, tzinfo=UTC),
        summary="S" * 3_000, category="IT",
    )
    prompt = build_generation_prompt(
        item,
        VerifiedSource(
            title=item.title, url=item.url, published_at=item.published_at,
            excerpt="E" * 12_000,
        ),
    )

    ledger = prompt.index("First build a source evidence ledger")
    drafting = prompt.index("Then write the article from that ledger")
    assert ledger < drafting
    assert "record one complete source sentence copied verbatim" in prompt
    assert "Do not infer a fact from a URL, feed title, or feed summary" in prompt
    assert "Keep claim_translation limited to the claim itself" in prompt
    assert "Preserve modality too" in prompt
    assert "Do not combine facts from multiple source sentences" in prompt
    assert len(prompt) <= 20_000


def test_generation_prompt_marks_feed_age_as_internal_metadata_only():
    from app.services.research.generation import VerifiedSource, build_generation_prompt

    item = SourceItem(
        source_name="GitHub Blog",
        title="Official source title",
        url="https://example.org/official",
        published_at=datetime(2026, 12, 30, 16, tzinfo=UTC),
        summary="Official source summary",
        category="IT",
    )
    verified = VerifiedSource(
        title="Official source title",
        url=item.url,
        published_at=item.published_at,
        excerpt="Official source text. " * 8,
    )
    prompt = build_generation_prompt(
        item, verified, now=datetime(2026, 12, 31, 4, tzinfo=UTC)
    )
    assert "transient feed metadata for freshness policy only" in prompt
    assert "never include that derived age" in prompt


def test_single_correction_claim_is_durable_and_counts_against_daily_budget(db_session_factory):
    from app.models.records import DailyAIUsage, SchedulerConfig, WorkerHeartbeat
    from app.services.research.correction import claim_single_correction
    from app.services.worker_safety import local_usage_date

    now = datetime(2026, 12, 31, 4, tzinfo=UTC)
    with db_session_factory() as db:
        config = SchedulerConfig(id=1, queue_worker_enabled=True, daily_generation_limit=2)
        heartbeat = WorkerHeartbeat(
            id=1, available=True, chatgpt_authenticated=True, ai_paused=False,
            queue_state="IDLE", checked_at=now,
        )
        source = _source(db, "Official source sentence. " * 8)
        long_evidence = "Official source sentence. " * 240 + "LAST OFFICIAL EVIDENCE SENTENCE."
        article = Article(
            title="Official source validation guide", body="## Evidence\n\nOriginal draft text.",
            status=ArticleStatus.REVIEW_PENDING, validation_status="NEEDS_REVIEW",
        )
        db.add_all([config, heartbeat, article])
        db.flush()
        job = GenerationJob(
            status="REVIEW_PENDING", source_item_id=source.id,
                evidence_snapshot=json.dumps({"page_excerpt": long_evidence}),
            output="{}",
        )
        db.add(job)
        db.flush()
        validation = ValidationResult(
            article_id=article.id, result="NEEDS_REVIEW",
            details=json.dumps({"generation_job_id": job.id, "fact_issues": ["date mismatch"]}),
        )
        db.add(validation)
        db.add(DailyAIUsage(usage_date=local_usage_date(now), reserved_count=1))
        db.commit()

        claim = claim_single_correction(db, job.id, now=now)
        assert claim and claim["attempt"] == 1
        assert "date mismatch" in claim["prompt"]
        assert "First build a source evidence ledger" in claim["prompt"]
        assert "LAST OFFICIAL EVIDENCE SENTENCE." in claim["prompt"]
        assert job.status == "CORRECTION_RUNNING"
        assert db.get(DailyAIUsage, local_usage_date(now)).reserved_count == 2
        assert claim_single_correction(db, job.id, now=now) is None
        assert db.get(DailyAIUsage, local_usage_date(now)).reserved_count == 2


def test_single_correction_is_blocked_when_daily_budget_is_exhausted(db_session_factory):
    from app.models.records import DailyAIUsage, SchedulerConfig, WorkerHeartbeat
    from app.services.research.correction import claim_single_correction
    from app.services.worker_safety import local_usage_date

    now = datetime(2026, 12, 31, 4, tzinfo=UTC)
    with db_session_factory() as db:
        db.add_all([
            SchedulerConfig(id=1, queue_worker_enabled=True, daily_generation_limit=1),
            WorkerHeartbeat(id=1, available=True, chatgpt_authenticated=True,
                            queue_state="IDLE", checked_at=now),
        ])
        source = _source(db, "Official source sentence. " * 8)
        article = Article(title="Official source validation guide", body="draft", status=ArticleStatus.REVIEW_PENDING)
        db.add(article)
        db.flush()
        job = GenerationJob(status="REVIEW_PENDING", source_item_id=source.id,
                            evidence_snapshot=json.dumps({"page_excerpt": "Official source sentence. " * 8}), output="{}")
        db.add(job)
        db.flush()
        db.add(ValidationResult(article_id=article.id, result="NEEDS_REVIEW",
                                details=json.dumps({"generation_job_id": job.id, "fact_issues": ["date mismatch"]})))
        db.add(DailyAIUsage(usage_date=local_usage_date(now), reserved_count=1))
        db.commit()

        assert claim_single_correction(db, job.id, now=now) is None
        assert db.get(DailyAIUsage, local_usage_date(now)).reserved_count == 1
        assert db.get(WorkerHeartbeat, 1).queue_state == "LIMIT_REACHED"


def test_corrected_manuscript_is_rechecked_and_unsupported_identifier_stays_pending(db_session_factory):
    from app.models.records import SchedulerConfig, WorkerHeartbeat
    from app.services.research.correction import claim_single_correction, complete_single_correction

    now = datetime(2026, 12, 31, 4, tzinfo=UTC)
    with db_session_factory() as db:
        db.add_all([
            SchedulerConfig(id=1, queue_worker_enabled=True, daily_generation_limit=2,
                            automatic_approval_enabled=True, automatic_approval_initialized=True),
            WorkerHeartbeat(id=1, available=True, chatgpt_authenticated=True,
                            queue_state="IDLE", checked_at=now),
        ])
        source = _source(db, "Official source describes the supported signing configuration. " * 4)
        article = Article(title="Official source validation guide", body="## Evidence\n\nOld draft.",
                          status=ArticleStatus.REVIEW_PENDING, validation_status="NEEDS_REVIEW")
        db.add(article)
        db.flush()
        job = GenerationJob(status="REVIEW_PENDING", source_item_id=source.id,
                            evidence_snapshot=json.dumps({"page_excerpt": "Official source describes the supported signing configuration. " * 4}),
                            output="{}")
        db.add(job)
        db.flush()
        db.add(ValidationResult(article_id=article.id, result="NEEDS_REVIEW",
                                details=json.dumps({"generation_job_id": job.id, "fact_issues": ["initial mismatch"]})))
        db.commit()
        claim = claim_single_correction(db, job.id, now=now)
        assert claim is not None

        corrected = {
            "title": "Official source validation guide",
            "seo_description": "This practical guide explains how to validate a supported signing configuration from official documentation.",
            "category": source.category,
            "tags": ["security", "signing", "official", "validation", "configuration"],
            "body_markdown": (
                "## Official evidence\n\nOfficial source validation guide explains the supported signing configuration. "
                "This draft also claims version 9.9.9, which is not present in the official source excerpt. "
                "Operators should compare each claim with the source before making changes."
            ),
            "official_sources": [source.url],
            "fact_claims": [],
        }
        job, article, approved = complete_single_correction(db, job.id, json.dumps(corrected))
        assert not approved
        assert article.status == ArticleStatus.REVIEW_PENDING
        latest = db.scalar(select(ValidationResult).where(ValidationResult.article_id == article.id)
                           .order_by(ValidationResult.id.desc()).limit(1))
        details = json.loads(latest.details)
        assert details["unconfirmed_identifiers"]
        assert details["automatic_correction"]["status"] == "COMPLETED_RECHECKED"


def test_official_source_editor_smoke_article_can_pass_automatic_gate_without_human_factcheck(db_session_factory):
    from app.models.records import SchedulerConfig
    from app.services.research.auto_approval import apply_automatic_approval

    sentence = "The passwords were hashed, but with an algorithm that was showing its age."
    claim = sentence
    title = "bcrypt 비밀번호 해시의 설계 원리"
    body = f"# {title}\n\n## 공식 자료 요약\n\n{claim}"
    with db_session_factory() as db:
        source = _source(db, sentence + " The official GitHub Blog discusses the bcrypt password hashing algorithm. " * 3)
        source.source_name = "GitHub Blog"
        source.url = "https://blog.github.com/security/niels-provos-on-bcrypt-honeypots-ai-agents-and-imagining-how-things-go-wrong/"
        source.category = "개발"
        article = Article(
            title=title, body=body,
            meta_description="GitHub 공식 인터뷰에서 bcrypt가 비밀번호 해시 속도를 조정하도록 설계된 배경과 의미를 확인한다.",
            category="개발", tags=["GitHub", "bcrypt", "보안", "해시", "비밀번호"],
            status=ArticleStatus.REVIEW_PENDING, validation_status="AUTOMATED_CHECKS_PASSED",
        )
        db.add(article)
        db.add(SchedulerConfig(id=1, automatic_approval_enabled=True, automatic_approval_initialized=True))
        db.flush()
        job = GenerationJob(status="REVIEW_PENDING", source_item_id=source.id, output="{}")
        db.add(job)
        db.flush()
        claims = [{
            "claim": claim,
            "body_sentence": claim,
            "claim_translation": sentence,
            "source_sentence": sentence,
            "source_quote": sentence,
        }]
        draft = _draft(body, title)
        draft.category = source.category
        draft.tags = article.tags
        draft.seo_description = article.meta_description
        check = check_draft(
            db, draft, source, sentence + " " + "Official supporting context. " * 4,
            exclude_article_id=article.id,
        )
        assert check["quality_status"] == "PASSED", check["quality_issues"]
        assert check["fact_issues"] == []
        db.add(ValidationResult(
            article_id=article.id, result="AUTOMATED_CHECKS_PASSED",
            details=json.dumps({
                **check, "generation_job_id": job.id, "source_url": source.url,
                "source_excerpt": sentence + " " + "Official supporting context. " * 4,
                "citation_issues": [], "fact_claims": claims,
            }, ensure_ascii=False),
        ))
        db.flush()
        approved = apply_automatic_approval(db, article)
        if not approved:
            latest = db.scalar(select(ValidationResult).where(ValidationResult.article_id == article.id)
                               .order_by(ValidationResult.id.desc()).limit(1))
            pytest.fail(json.dumps(json.loads(latest.details)["automatic_approval"], ensure_ascii=False))
        assert approved is True
        assert article.status == ArticleStatus.APPROVED
        assert article.fact_checked_at is None


def test_markdown_link_url_date_is_not_a_body_fact_but_label_still_is_checked(db_session_factory):
    with db_session_factory() as db:
        source = _source(db, "The project documentation explains its signing algorithm.")
        url_only = check_draft(
            db, _draft("## 출처\n\n[공식 자료](https://example.org/releases/2026/12/25)"), source,
            "The project documentation explains its signing algorithm.",
        )
        label_date = check_draft(
            db, _draft("## 출처\n\n[2026/12/25](https://example.org/releases/latest)"), source,
            "The project documentation explains its signing algorithm.",
        )
        assert url_only["unconfirmed_identifiers"] == []
        assert label_date["unconfirmed_identifiers"]


def _claim_details(*, claim, translation, sentence, quote):
    excerpt = "Background. " + sentence + " Additional official details are available."
    return {
        "source_url": "https://example.org/official",
        "source_excerpt": excerpt,
        "citation_issues": [],
        "quality_status": "PASSED",
        "quality_issues": [],
        "fact_issues": [],
        "fact_claims": [{
            "claim": claim,
            "body_sentence": claim,
            "claim_translation": translation,
            "source_sentence": sentence,
            "source_quote": quote,
        }],
    }


def test_cross_language_claim_requires_exact_quote_and_aligned_translation():
    sentence = "SPIRE 1.17.0 may retire a signing algorithm."
    details = _claim_details(
        claim="SPIRE 1.17.0은 서명 알고리즘을 폐기할 수 있다.",
        translation=sentence,
        sentence=sentence,
        quote=sentence,
    )
    result = automatic_approval_checks(
        SimpleNamespace(title="SPIRE 1.17.0", body=details["fact_claims"][0]["claim"]), details,
    )
    assert result["status"] == "PASSED"
    assert result["claim_results"][0]["source_quote_present"] is True
    assert result["claim_results"][0]["translation_aligned"] is True
    assert result["human_fact_check_recorded"] is False


def test_cross_language_claim_blocks_scope_overstatement_missing_from_english_evidence():
    sentence = "SPIRE 1.17.0 may retire a signing algorithm."
    details = _claim_details(
        claim="SPIRE 1.17.0은 모든 서명 알고리즘을 폐기할 수 있다.",
        translation=sentence,
        sentence=sentence,
        quote=sentence,
    )
    result = automatic_approval_checks(
        SimpleNamespace(title="SPIRE 1.17.0", body=details["fact_claims"][0]["claim"]), details,
    )
    assert result["status"] == "BLOCKED"
    assert "bilingual_concept_alignment_failed" in result["claim_results"][0]["failure_codes"]


@pytest.mark.parametrize(
    "changes",
    [
        {"quote": "This quote does not exist."},
        {"translation": "SPIRE 1.17.0 does not retire a signing algorithm."},
        {"translation": "Kubernetes 1.17.0 may retire a signing algorithm."},
        {"translation": "SPIRE 1.18.0 may retire a signing algorithm."},
        {"translation": "SPIRE 1.17.0 may retire a signing algorithm only after approval."},
        {"translation": "The support status is unknown."},
    ],
)
def test_cross_language_claim_blocks_quote_translation_identifier_or_condition_mismatch(changes):
    sentence = "SPIRE 1.17.0 may retire a signing algorithm."
    values = {
        "claim": "SPIRE 1.17.0은 서명 알고리즘을 폐기할 수 있다.",
        "translation": sentence,
        "sentence": sentence,
        "quote": sentence,
    }
    values.update(changes)
    details = _claim_details(**values)
    result = automatic_approval_checks(
        SimpleNamespace(title="SPIRE 기술 검증", body="SPIRE 기술 검증에 관한 설명이다."), details,
    )
    assert result["status"] == "BLOCKED"
    assert result["claim_results"][0]["supported"] is False


def test_revalidation_uses_stored_generation_evidence_only_for_unchanged_manuscript(db_session_factory):
    sentence = "SPIRE 1.17.0 may retire a signing algorithm."
    output = {
        "title": "SPIRE 1.17.0 서명 알고리즘 검증 가이드",
        "seo_description": "SPIRE 서명 알고리즘의 전환 조건과 검증 방법을 공식 원문을 기반으로 자세히 설명한다.",
        "category": "보안",
        "tags": ["보안", "SPIRE", "서명", "검증", "알고리즘"],
        "body_markdown": "## 핵심\n\nSPIRE 1.17.0은 서명 알고리즘을 폐기할 수 있다.",
        "official_sources": ["https://example.org/official"],
        "fact_claims": [{
            "claim": "SPIRE 1.17.0은 서명 알고리즘을 폐기할 수 있다.",
            "claim_translation": sentence,
            "source_sentence": sentence,
            "source_quote": sentence,
        }],
    }
    with db_session_factory() as db:
        source = _source(db, sentence + " " + "Official technical context. " * 20)
        article = Article(
            title=output["title"], body=output["body_markdown"],
            meta_description=output["seo_description"], category=output["category"],
            tags=output["tags"], status=ArticleStatus.REVIEW_PENDING,
            validation_status="NEEDS_REVIEW", publication_status="NOT_PUBLISHED",
        )
        db.add(article)
        db.flush()
        job = GenerationJob(
            status="SUCCEEDED", source_item_id=source.id,
            evidence_snapshot=json.dumps({"official_url": source.url, "page_excerpt": source.summary or sentence + " " + "Official technical context. " * 20}),
            output=json.dumps(output),
        )
        db.add(job)
        db.add(ArticleSource(article_id=article.id, citation=f"SPIRE | {source.url}"))
        db.add(ValidationResult(article_id=article.id, result="NEEDS_REVIEW", details=json.dumps({
            "source_url": source.url,
            "source_excerpt": sentence + " " + "Official technical context. " * 20,
            "fact_claims": output["fact_claims"],
            "generation_job_id": job.id,
            "citation_issues": [],
        }, ensure_ascii=False)))
        db.flush()

        report = revalidate_edited_article(db, article)

        assert report["fact_claim_results"][0]["supported"] is True
        assert article.validation_status == "AUTOMATED_CHECKS_PASSED", report
        db.commit()

        article.body += "\n\n추가된 새 사실 주장이다."
        report = revalidate_edited_article(db, article)
        assert report["fact_claims"] == []
        assert article.validation_status == "NEEDS_REVIEW"
        assert any("달라" in issue for issue in report["fact_issues"])


def test_legacy_v041_claim_json_revalidates_without_exception_and_stays_pending(db_session_factory):
    sentence = "SPIRE 1.17.0 may retire a signing algorithm."
    legacy_claims = [{
        "claim": "SPIRE 1.17.0은 서명 알고리즘을 폐기할 수 있다.",
        "source_quote": sentence,
    }]
    output = {
        "title": "SPIRE 1.17.0 서명 알고리즘 검증 가이드",
        "seo_description": "SPIRE 서명 알고리즘의 전환 조건과 검증 방법을 공식 원문 기반으로 설명한다.",
        "category": "보안",
        "tags": ["보안", "SPIRE", "서명", "검증", "알고리즘"],
        "body_markdown": "## 핵심\n\nSPIRE 1.17.0은 서명 알고리즘을 폐기할 수 있다.",
        "official_sources": ["https://example.org/official"],
        "fact_claims": legacy_claims,
    }
    excerpt = "Background. " + sentence + " Official technical context. " * 20
    with db_session_factory() as db:
        source = _source(db, excerpt)
        article = Article(
            title=output["title"], body=output["body_markdown"],
            meta_description=output["seo_description"], category=output["category"],
            tags=output["tags"], status=ArticleStatus.REVIEW_PENDING,
            validation_status="NEEDS_REVIEW", publication_status="NOT_PUBLISHED",
        )
        db.add(article)
        db.flush()
        job = GenerationJob(
            status="SUCCEEDED", source_item_id=source.id,
            evidence_snapshot=json.dumps({"official_url": source.url, "page_excerpt": excerpt}),
            output=json.dumps(output),
        )
        db.add(job)
        db.add(ArticleSource(article_id=article.id, citation=f"SPIRE | {source.url}"))
        db.add(ValidationResult(
            article_id=article.id,
            result="NEEDS_REVIEW",
            details=json.dumps({
                "source_url": source.url,
                "source_excerpt": excerpt,
                "fact_claims": legacy_claims,
                "generation_job_id": job.id,
                "citation_issues": [],
            }, ensure_ascii=False),
        ))
        db.flush()

        report = revalidate_edited_article(db, article)

        assert article.validation_status == "NEEDS_REVIEW"
        assert report["fact_claims"] == legacy_claims
        assert report["fact_claim_results"][0]["supported"] is False
        assert "source_language_translation_missing" in report["fact_claim_results"][0]["failure_codes"]
        assert report["revalidation"]["ai_calls"] == 0


def test_revalidation_route_is_idempotent_and_queues_attended_publisher_once(
    client, db_session_factory, monkeypatch,
):
    from app.services.research import auto_approval
    from app.services.scheduler import ensure_scheduler_config

    monkeypatch.setattr(
        auto_approval, "get_settings", lambda: SimpleNamespace(auto_approval_enabled=True)
    )
    sentence = "SPIRE 1.17.0 may retire a signing algorithm."
    title = "SPIRE 1.17.0 서명 알고리즘 검증 가이드"
    body = f"## {title}\n\nSPIRE 1.17.0은 서명 알고리즘을 폐기할 수 있다."
    claims = [{
        "claim": "SPIRE 1.17.0은 서명 알고리즘을 폐기할 수 있다.",
        "body_sentence": "SPIRE 1.17.0은 서명 알고리즘을 폐기할 수 있다.",
        "claim_translation": sentence,
        "source_sentence": sentence,
        "source_quote": sentence,
    }]
    output = {
        "title": title,
        "seo_description": "SPIRE 서명 알고리즘의 전환 조건과 검증 방법을 공식 원문을 기반으로 자세히 설명한다.",
        "category": "보안",
        "tags": ["보안", "SPIRE", "서명", "검증", "알고리즘"],
        "body_markdown": body,
        "official_sources": ["https://example.org/official"],
        "fact_claims": claims,
    }
    with db_session_factory() as db:
        source = _source(db, sentence + " " + "Official technical context. " * 20)
        article = Article(
            title=title, body=body, meta_description=output["seo_description"],
            category="보안", tags=output["tags"], status=ArticleStatus.REVIEW_PENDING,
            validation_status="NEEDS_REVIEW", publication_status="NOT_PUBLISHED",
            generated_at=datetime.now(UTC),
        )
        db.add(article)
        db.flush()
        job = GenerationJob(
            status="SUCCEEDED", source_item_id=source.id,
            evidence_snapshot=json.dumps({"official_url": source.url, "page_excerpt": sentence + " " + "Official technical context. " * 20}),
            output=json.dumps(output, ensure_ascii=False),
        )
        db.add(job)
        db.add(ArticleSource(article_id=article.id, citation=f"SPIRE | {source.url}"))
        db.add(ValidationResult(
            article_id=article.id,
            result="NEEDS_REVIEW",
            details=json.dumps({
                "source_url": source.url,
                "source_excerpt": sentence + " " + "Official technical context. " * 20,
                "fact_claims": claims,
                "generation_job_id": job.id,
                "citation_issues": [],
                "quality_status": "PASSED",
                "quality_issues": [],
                "fact_issues": [],
            }, ensure_ascii=False),
        ))
        config = ensure_scheduler_config(db)
        config.publisher_auto_queue_enabled = True
        config.automatic_approval_enabled = True
        config.automatic_approval_initialized = True
        db.commit()
        article_id = article.id

    assert "저장된 근거로 재검증" in client.get(f"/articles/{article_id}/edit").text
    response = client.post(f"/articles/{article_id}/revalidate", follow_redirects=False)
    assert response.status_code == 303
    with db_session_factory() as db:
        article = db.get(Article, article_id)
        first_validation_count = len(list(db.scalars(
            select(ValidationResult).where(ValidationResult.article_id == article_id)
        )))
        first_publisher_log_count = len(list(db.scalars(
            select(PublicationLog).where(PublicationLog.article_id == article_id)
        )))
        assert article.status == ArticleStatus.APPROVED
        assert article.fact_checked_at is None
        assert article.publication_status == "PUBLISHING"
        details = json.loads(db.scalar(
            select(ValidationResult).where(ValidationResult.article_id == article_id)
            .order_by(ValidationResult.id.desc()).limit(1)
        ).details)
        assert details["revalidation"]["publisher_queue"]["status"] == "QUEUED_FOR_ATTENDED_EDITOR_INPUT"

    response = client.post(f"/articles/{article_id}/revalidate", follow_redirects=False)
    assert response.status_code == 303
    with db_session_factory() as db:
        article = db.get(Article, article_id)
        assert len(list(db.scalars(
            select(ValidationResult).where(ValidationResult.article_id == article_id)
        ))) == first_validation_count
        assert len(list(db.scalars(
            select(PublicationLog).where(PublicationLog.article_id == article_id)
        ))) == first_publisher_log_count
        assert article.publication_status == "PUBLISHING"
