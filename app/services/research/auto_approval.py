"""Fail-closed automatic editorial gate; never writes a human fact-check timestamp."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.article import Article, ArticleStatus
from app.models.records import ArticleRevision, SchedulerConfig, ValidationResult
from app.services.article_history import record_article_history
from app.services.research.identifiers import extract_identifiers, without_markdown_urls

_EN_STOP_WORDS = {
    "a", "an", "and", "are", "as", "at", "be", "been", "being", "by", "for",
    "from", "in", "into", "is", "it", "of", "on", "or", "that", "the", "their",
    "this", "to", "was", "were", "which", "with", "out",
}
_KOREAN_CONCEPTS = (
    (re.compile(r"서명\s*알고리즘"), (("signing", "algorithm"), ("signature", "algorithm"))),
    (re.compile(r"폐기|퇴역|중단"), (("retire",), ("retired",), ("deprecate",), ("discontinue",), ("remove",))),
    (re.compile(r"지원"), (("support",), ("supported",), ("enable",))),
    (re.compile(r"취약점"), (("vulnerability",), ("vulnerabilities",))),
    (re.compile(r"인증"), (("authentication",), ("auth",), ("identity",))),
    (re.compile(r"암호화"), (("encryption",), ("encrypt",), ("encrypted",))),
    (re.compile(r"패치|수정|해결"), (("patch",), ("patched",), ("fix",), ("fixed",), ("resolve",))),
    (re.compile(r"포함"), (("include",), ("includes",), ("contain",), ("contains",))),
    (re.compile(r"발견|식별"), (("discover",), ("identify",), ("identified",), ("found",))),
    (re.compile(r"제한"), (("limit",), ("limited",), ("restrict",), ("restricted",))),
    (re.compile(r"증가"), (("increase",), ("increased",), ("rise",), ("rises",), ("scale",))),
    (re.compile(r"감소"), (("decrease",), ("decreased",), ("reduce",), ("reduced",), ("down",))),
    (re.compile(r"모든|전부|모두|전체"), (("all",), ("every",), ("entire",), ("whole",))),
    (re.compile(r"항상"), (("always",),)),
    (re.compile(r"반드시|필수"), (("must",), ("required",), ("require",))),
    (re.compile(r"일부"), (("some",), ("certain",), ("part",))),
    (re.compile(r"최대"), (("maximum",), ("max",), ("up", "to"))),
    (re.compile(r"최소"), (("minimum",), ("min",), ("at", "least"))),
    (re.compile(r"공식"), (("official",),)),
    (re.compile(r"권장"), (("recommend",), ("recommended",))),
    (re.compile(r"일반적으로"), (("generally",), ("usually",))),
    (re.compile(r"가능|할 수 있"), (("possible",), ("can",), ("may",), ("able",), ("enable",))),
    (re.compile(r"불가능|할 수 없|수 없다"), (("impossible",), ("cannot",), ("unable",))),
)
_KOREAN_CONCEPTS += (
    (re.compile(r"시작|개시"), (("begin",), ("start",))),
    (re.compile(r"측정"), (("measure",),)),
    (re.compile(r"줄이|낮추|절감"), (("reduce",), ("cut",), ("decrease",))),
    (re.compile(r"할당"), (("allocation",), ("allocate",))),
    (re.compile(r"처리량"), (("throughput",),)),
    (re.compile(r"비례"), (("proportion",), ("proportional",))),
    (re.compile(r"변경|수정"), (("change",), ("modify",))),
    (re.compile(r"쓰기 한계|한계"), (("ceiling",), ("limit",))),
    (re.compile(r"노드"), (("node",),)),
    (re.compile(r"규모 테스트"), (("scale", "test"),)),
    (re.compile(r"디코딩|디코드"), (("decode",),)),
    (re.compile(r"변환"), (("convert",),)),
    (re.compile(r"병합"), (("merge",),)),
    (re.compile(r"인코딩|인코드"), (("encode",),)),
    (re.compile(r"검증"), (("validate",), ("verification",))),
    (re.compile(r"직렬화"), (("serialize",),)),
    (re.compile(r"감시"), (("watch",), ("monitor",))),
    (re.compile(r"저장"), (("save",), ("store",))),
    (re.compile(r"경합"), (("contention",),)),
    (re.compile(r"소비"), (("consume",),)),
    (re.compile(r"힙"), (("heap",),)),
    (re.compile(r"일시적"), (("temporary",),)),
    (re.compile(r"여유"), (("headroom",),)),
    (re.compile(r"복구 경로"), (("recovery", "path"),)),
    (re.compile(r"대체 경로|fallback"), (("fallback",), ("fall", "back"))),
    (re.compile(r"트래픽"), (("traffic",),)),
    (re.compile(r"지연"), (("slowdown",), ("delay",))),
    (re.compile(r"자원"), (("resource",),)),
    (re.compile(r"메모리"), (("memory",), ("allocation",))),
)

_ENGLISH_EQUIVALENTS = {
    "began": "begin", "begins": "begin", "begun": "begin", "beginning": "begin",
    "started": "begin", "starts": "begin", "starting": "begin",
    "cut": "reduce", "cuts": "reduce", "cutting": "reduce",
    "reduced": "reduce", "reduces": "reduce", "reducing": "reduce",
    "decrease": "reduce", "decreases": "reduce", "decreased": "reduce",
    "decreasing": "reduce", "down": "reduce",
    "increase": "increase", "increases": "increase", "increased": "increase",
    "increasing": "increase", "rise": "increase", "rises": "increase",
    "rose": "increase", "rising": "increase", "lift": "increase",
    "lifts": "increase", "lifted": "increase", "lifting": "increase",
    "raise": "increase", "raises": "increase", "raised": "increase",
    "changing": "change", "changes": "change", "changed": "change",
    "scale": "scale", "scales": "scale", "scaled": "scale", "scaling": "scale",
    "enable": "enable", "enables": "enable", "enabled": "enable", "enabling": "enable",
    "unlocked": "enable", "unlocking": "enable",
    "reach": "reach", "reaches": "reach", "reached": "reach", "push": "reach",
    "triple": "triple", "tripled": "triple", "triples": "triple",
    "trip": "trip", "trips": "trip", "tripping": "trip",
    "fallback": "fallback", "fallbacks": "fallback", "falling": "fall",
    "path": "path", "paths": "path",
    "allocation": "allocation", "allocations": "allocation", "allocate": "allocation",
    "allocates": "allocation", "allocated": "allocation", "allocating": "allocation",
    "decode": "decode", "decodes": "decode", "decoded": "decode", "decoding": "decode",
    "convert": "convert", "converts": "convert", "converted": "convert", "converting": "convert",
    "merge": "merge", "merges": "merge", "merged": "merge", "merging": "merge",
    "encode": "encode", "encodes": "encode", "encoded": "encode", "encoding": "encode",
    "validate": "validate", "validates": "validate", "validated": "validate", "validating": "validate",
    "serialize": "serialize", "serializes": "serialize", "serialized": "serialize", "serializing": "serialize",
    "save": "save", "saves": "save", "saved": "save", "saving": "save",
    "store": "store", "stores": "store", "stored": "store", "storing": "store",
    "consume": "consume", "consumes": "consume", "consumed": "consume", "consuming": "consume",
    "heap": "heap", "heaps": "heap", "test": "test", "tests": "test",
    "node": "node", "nodes": "node", "delay": "delay", "delays": "delay", "delayed": "delay",
    "overall": "all", "full": "whole", "entire": "whole",
    "initiatives": "initiative", "effort": "initiative",
    "outside": "outside",
}


def _normalized_text(value: str) -> str:
    normalized = re.sub(r"\s+", " ", value or "").strip()
    # HTML text extraction can leave a space before punctuation when inline
    # nodes are joined. Remove only that layout artifact; retain all words.
    normalized = re.sub(r"\s+([,.;:!?%)\]])", r"\1", normalized)
    normalized = re.sub(r"([([{])\s+", r"\1", normalized)
    return normalized.casefold()


def _english_tokens(value: str) -> set[str]:
    normalized = (value or "").casefold().replace("×", " times ")
    normalized = re.sub(r"\bup\s+to\b", "maximum", normalized)
    normalized = re.sub(
        r"\bcommunity-wide\s+(?:push|effort)\b", "community-wide initiative", normalized
    )
    tokens = set(re.findall(r"[a-z]+(?:'[a-z]+)?|\d+(?:\.\d+)*", normalized))
    return {_ENGLISH_EQUIVALENTS.get(token, token) for token in tokens - _EN_STOP_WORDS}


def _claim_identifiers(value: str) -> set[tuple[str, str]]:
    return {
        (str(item["kind"]), str(item["value"]))
        for item in extract_identifiers(value)
        if item.get("valid")
    }


def _ordered_numeric_ranges(value: str) -> list[tuple[str, str]]:
    """Extract explicitly ordered numeric ranges without overchecking prose order."""
    source = without_markdown_urls(value)
    number = r"(\d[\d,]*(?:\.\d+)?)"
    english = re.compile(rf"\bfrom\s+{number}(?:\s*[A-Za-z%]+)?\s+to\s+{number}", re.IGNORECASE)
    korean = re.compile(rf"{number}(?:\s*[A-Za-z%]+)?\s*에서\s*{number}(?:\s*[A-Za-z%]+)?\s*(?:로|까지)")
    pairs = [match.groups() for match in english.finditer(source)]
    pairs.extend(match.groups() for match in korean.finditer(source))
    return [(start.replace(",", ""), end.replace(",", "")) for start, end in pairs]


def _invalid_identifier_present(value: str) -> bool:
    return any(not item.get("valid") for item in extract_identifiers(value))


def _negation_flags(value: str, *, korean: bool) -> set[str]:
    if korean:
        normalized = re.sub(r"(?:관계없이|상관없이)", "", value)
        return {"negated"} if re.search(
            r"않|아니|못|불가|금지|미지원|없(?:다|는|던|으며|고|지|이)|없이",
            normalized,
        ) else set()
    normalized = re.sub(r"\bnot\s+only\b", "", value.casefold())
    return {"negated"} if re.search(
        r"\b(?:not|never|no|without|cannot|can't|doesn't|don't|isn't|aren't|wasn't|weren't|won't|unsupported|excluded)\b",
        normalized,
    ) else set()


def _condition_flags(value: str, *, korean: bool) -> set[str]:
    if korean:
        normalized = re.sub(r"(?:관계없이|상관없이|조금만|약간만|잠깐만)", "", value)
        normalized = normalized.replace("때까지", "까지")
        patterns = {
            "conditional": r"경우|때|하면|해도|라면|다면|않으면",
            "after": r"이후|후에",
            "before": r"(?<!이)전(?:에|까지)",
            "until": r"까지",
            "only": r"에만|뿐|(?<!조금)만(?:\s|$)",
            "at_least": r"이상",
            "at_most": r"이하",
            "below": r"미만",
            "above": r"초과",
        }
    else:
        patterns = {
            # "while" is commonly contrastive/concurrent ("... increased,
            # while CPU fell") rather than conditional. Treating every use as
            # conditional rejects faithful Korean conjunctions such as -고.
            "conditional": r"\bif\b|\bwhen\b|\bunless\b|\bduring\b|\beven\b",
            "after": r"\bafter\b|\bfollowing\b|\bsince(?: the)? (?:last|previous|prior)\b",
            "before": r"\bbefore\b|\bprior to\b",
            "until": r"\buntil\b|\bthrough\b",
            "only": r"\bonly\b|\bsolely\b",
            "at_least": r"\bat least\b|\bminimum of\b",
            "at_most": r"\bat most\b|\bno more than\b|\bmaximum of\b",
            "below": r"\bless than\b|\bunder\b|\bbelow\b",
            "above": r"\bmore than\b|\bover\b|\babove\b",
        }
    return {flag for flag, pattern in patterns.items() if re.search(pattern, normalized if korean else value, re.IGNORECASE)}


def _condition_mismatch(claim: str, translation: str, sentence: str) -> bool:
    claim_flags = _condition_flags(claim, korean=True)

    def aligns(english: str) -> bool:
        source_flags = _condition_flags(english, korean=False)
        if claim_flags == source_flags:
            return True
        # Korean conditional endings can translate a source clause whose subject
        # is an action gerund ("Applying ...", "Hitting ...", "Running ...").
        if claim_flags - {"conditional"} == source_flags and "conditional" in claim_flags:
            return bool(re.match(
                r"\s*(?:applying|hitting|running|raising|updating|using|adding)\b",
                english,
                re.IGNORECASE,
            ))
        return False

    return not aligns(translation) or not aligns(sentence)


def _relevant_source_clauses(translation: str, quote: str) -> str:
    """Select exact quoted clauses that cover the translated claim's terms.

    A quote may contain adjacent, independently factual clauses. Only clauses
    needed to cover the translation are compared for polarity and conditions;
    all translation terms still must be present in the selected source text.
    """
    clauses = [part.strip() for part in re.split(r"(?<=[,;])\s+", quote) if part.strip()]
    translated = _english_tokens(translation)
    if not translated or len(clauses) < 2:
        return quote
    available = [_english_tokens(clause) for clause in clauses]
    if not translated <= set().union(*available):
        return quote
    remaining = set(translated)
    selected: set[int] = set()
    while remaining:
        candidates = [
            (len(remaining & tokens), -len(clauses[index]), index)
            for index, tokens in enumerate(available)
            if index not in selected and remaining & tokens
        ]
        if not candidates:
            return quote
        _, _, index = max(candidates)
        selected.add(index)
        remaining -= available[index]
    return " ".join(clauses[index] for index in sorted(selected))


def _concept_supported(korean: str, english: str, alternatives: tuple[tuple[str, ...], ...]) -> bool:
    english_tokens = _english_tokens(english)
    if any(all(token in english_tokens for token in phrase) for phrase in alternatives):
        return True

    # "serialize ... to Protobuf for etcd" is the source's storage relation;
    # requiring all three anchors avoids treating an arbitrary destination as
    # evidence for the Korean verb "store".
    words = _english_tokens(english)
    return bool(
        re.search(r"저장", korean)
        and {"serialize", "protobuf", "etcd"} <= words
        and re.search(r"\bfor\s+etcd\b", english, re.IGNORECASE)
    )


def evaluate_fact_claims(claims: object, excerpt: str) -> tuple[list[dict], bool]:
    """Evaluate exact quote provenance and conservative bilingual lexical alignment.

    This deliberately does not claim semantic entailment. Claims outside the small,
    explicit bilingual vocabulary remain blocked for manual review.
    """
    if not isinstance(claims, list) or not claims:
        return [], False
    excerpt_normalized = _normalized_text(excerpt)
    results: list[dict] = []
    for value in claims:
        claim = str(value.get("claim", "")).strip() if isinstance(value, dict) else ""
        quote = str(value.get("source_quote", "")).strip() if isinstance(value, dict) else ""
        sentence = str(value.get("source_sentence", "")).strip() if isinstance(value, dict) else ""
        translation = str(value.get("claim_translation", "")).strip() if isinstance(value, dict) else ""
        quote_normalized = _normalized_text(quote)
        sentence_normalized = _normalized_text(sentence)
        supporting_text = _relevant_source_clauses(translation, quote)
        quote_present = bool(quote_normalized and quote_normalized in excerpt_normalized)
        sentence_present = bool(sentence_normalized and sentence_normalized in excerpt_normalized)
        quote_in_sentence = bool(quote_normalized and quote_normalized in sentence_normalized)
        cross_language = bool(re.search(r"[\uac00-\ud7a3]", claim)) and not re.search(
            r"[\uac00-\ud7a3]", quote
        )
        failure_codes: list[str] = []
        if not claim:
            failure_codes.append("claim_missing")
        if not quote or not quote_present:
            failure_codes.append("quote_not_found_in_official_excerpt")
        if cross_language:
            if not sentence_present or not quote_in_sentence:
                failure_codes.append("source_sentence_or_quote_relationship_invalid")
            if not translation:
                failure_codes.append("source_language_translation_missing")
            else:
                source_tokens = _english_tokens(supporting_text)
                translated_tokens = _english_tokens(translation)
                if not translated_tokens or not translated_tokens <= source_tokens:
                    failure_codes.append("translation_contains_terms_absent_from_source_sentence")

            korean = claim
            english_texts = (translation.casefold(), supporting_text.casefold())
            for pattern, alternatives in _KOREAN_CONCEPTS:
                if pattern.search(korean) and not all(
                    _concept_supported(korean, text, alternatives)
                    for text in english_texts
                ):
                    failure_codes.append("bilingual_concept_alignment_failed")
                    break
            if not any(pattern.search(korean) for pattern, _ in _KOREAN_CONCEPTS):
                failure_codes.append("no_supported_bilingual_concept_anchor")

            claim_identifiers = _claim_identifiers(claim)
            translation_identifiers = _claim_identifiers(translation)
            source_identifiers = _claim_identifiers(supporting_text)
            if (
                _invalid_identifier_present(claim)
                or _invalid_identifier_present(translation)
                or not claim_identifiers <= source_identifiers
                or claim_identifiers != translation_identifiers
            ):
                failure_codes.append("identifier_mismatch")
            claim_ranges = _ordered_numeric_ranges(claim)
            translation_ranges = _ordered_numeric_ranges(translation)
            source_ranges = _ordered_numeric_ranges(supporting_text)
            source_range_iterator = iter(source_ranges)
            ranges_supported_in_order = all(
                any(candidate == pair for candidate in source_range_iterator)
                for pair in claim_ranges
            )
            if claim_ranges != translation_ranges or not ranges_supported_in_order:
                failure_codes.append("identifier_order_mismatch")

            if _negation_flags(claim, korean=True) != _negation_flags(translation, korean=False) or (
                _negation_flags(translation, korean=False)
                != _negation_flags(supporting_text, korean=False)
            ):
                failure_codes.append("polarity_mismatch")
            if _condition_mismatch(claim, translation, supporting_text):
                failure_codes.append("condition_mismatch")

            # Preserve product and named-entity anchors that are not a version/CVE.
            latin_anchors = {
                token.casefold()
                for token in re.findall(r"\b[A-Z][A-Z0-9_-]{1,}\b", claim)
            }
            if not latin_anchors <= _english_tokens(translation) or not latin_anchors <= _english_tokens(supporting_text):
                failure_codes.append("subject_anchor_mismatch")
            aligned = not any(code.startswith("translation_contains") for code in failure_codes)
        else:
            direct_match = bool(claim and _normalized_text(claim) in quote_normalized)
            aligned = direct_match
            if not direct_match:
                failure_codes.append("claim_not_present_in_exact_source_quote")
            if _invalid_identifier_present(claim) or not _claim_identifiers(claim) <= _claim_identifiers(quote):
                failure_codes.append("identifier_mismatch")
            same_language_korean = bool(re.search(r"[\uac00-\ud7a3]", claim))
            if _negation_flags(claim, korean=same_language_korean) != _negation_flags(
                quote, korean=same_language_korean
            ):
                failure_codes.append("polarity_mismatch")
            if _condition_flags(claim, korean=same_language_korean) != _condition_flags(
                quote, korean=same_language_korean
            ):
                failure_codes.append("condition_mismatch")

        if cross_language:
            aligned = not any(code in failure_codes for code in (
                "source_sentence_or_quote_relationship_invalid",
                "source_language_translation_missing",
                "translation_contains_terms_absent_from_source_sentence",
                "bilingual_concept_alignment_failed",
                "no_supported_bilingual_concept_anchor",
                "identifier_mismatch",
                "identifier_order_mismatch",
                "polarity_mismatch",
                "condition_mismatch",
                "subject_anchor_mismatch",
            ))
        supported = not failure_codes and quote_present and aligned
        results.append({
            "claim_present": bool(claim),
            "source_quote_present": quote_present,
            "source_sentence_present": sentence_present if cross_language else None,
            "translation_aligned": aligned if cross_language else None,
            "supported": supported,
            "failure_codes": sorted(set(failure_codes)),
        })
    return results, bool(results) and all(item["supported"] for item in results)


_STATEMENT_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_STATEMENT_URL = re.compile(r"https?://\S+", re.IGNORECASE)
_STATEMENT_INLINE_CODE = re.compile(r"`+([^`]+)`+")
_STATEMENT_SENTENCE_END = re.compile(r"(?<=[.!?。！？])(?:[ \t]+|(?=[가-힣]))")


def _article_statement_units(markdown: str) -> list[str]:
    """Extract visible prose/data units conservatively for coverage mapping.

    Headings and source-only link lines are structural. Tables and lists are
    retained as claims. Fenced code is deliberately represented as a unit so
    it cannot silently bypass the automatic gate without explicit evidence.
    """
    units: list[str] = []
    in_code = False
    code_lines: list[str] = []
    for raw_line in (markdown or "").splitlines():
        line = raw_line.strip()
        if line.startswith(("```", "~~~")):
            if in_code:
                if code_lines:
                    units.append("CODE: " + "\n".join(code_lines))
                code_lines = []
            in_code = not in_code
            continue
        if in_code:
            if line:
                code_lines.append(line)
            continue
        if not line or re.match(r"^#{1,6}\s", line) or re.fullmatch(r"[-*_]{3,}", line):
            continue
        if re.match(r"^\[?공식 출처\]?$", line, re.IGNORECASE):
            continue
        if re.fullmatch(r"(?:[-*+]\s*)?(?:https?://\S+|\[[^\]]+\]\(https?://[^)]+\))", line):
            continue
        if line.startswith("|") and re.fullmatch(r"\|?[\s:|\-]+\|?", line):
            continue
        line = re.sub(r"^\s*(?:[-*+]\s+|\d+[.)]\s+|>\s*)", "", line)
        line = _STATEMENT_LINK.sub(r"\1", line)
        line = _STATEMENT_URL.sub(" ", line)
        line = _STATEMENT_INLINE_CODE.sub(r"\1", line)
        line = re.sub(r"[*_~]", "", line)
        line = re.sub(r"\s+", " ", line).strip()
        if not line:
            continue
        if raw_line.lstrip().startswith("|"):
            cells = [cell.strip() for cell in line.strip("|").split("|") if cell.strip()]
            if cells:
                units.append(" | ".join(cells))
            continue
        units.extend(
            sentence.strip()
            for sentence in _STATEMENT_SENTENCE_END.split(line)
            if sentence.strip()
        )
    if in_code and code_lines:
        units.append("CODE: " + "\n".join(code_lines))
    return units


def article_statement_coverage(body: str, claims: object) -> tuple[bool, list[str]]:
    """Require an explicit source-evaluated claim for every visible body unit."""
    units = _article_statement_units(body)
    mapped: set[str] = set()
    if isinstance(claims, list):
        for value in claims:
            if not isinstance(value, dict):
                continue
            statement = str(value.get("body_sentence", "")).strip()
            claim = str(value.get("claim", "")).strip()
            if statement and _normalized_text(statement) == _normalized_text(claim):
                mapped.add(_normalized_text(statement))
    missing = [unit for unit in units if _normalized_text(unit) not in mapped]
    return bool(units) and not missing, missing


def automatic_approval_checks(article: Article, details: dict) -> dict:
    """Check machine evidence conservatively; never claim full semantic fact-check."""
    excerpt = details.get("source_excerpt")
    source_url = details.get("source_url")
    citations = details.get("citation_issues", [])
    base_check = details
    claims = details.get("fact_claims")
    title_body_match = bool(article.title.strip()) and re.sub(
        r"\s+", " ", article.title.casefold()
    ) in re.sub(r"\s+", " ", article.body.casefold())
    claim_results, claims_supported = evaluate_fact_claims(claims, excerpt or "")
    statement_coverage_passed, unmapped_statements = article_statement_coverage(article.body, claims)

    checks = {
        "official_source_accessed": bool(source_url and excerpt and len(excerpt.strip()) >= 80),
        "official_citation_present": bool(source_url) and not citations,
        "title_body_match": title_body_match,
        "duplicate_checks_passed": not base_check.get("quality_issues"),
        "content_validation_passed": base_check.get("quality_status") == "PASSED"
        and not base_check.get("fact_issues"),
        "fact_claims_present": bool(claim_results),
        "all_fact_claims_supported_by_structured_source_evidence": claims_supported,
        "article_statement_coverage_passed": statement_coverage_passed,
    }
    return {
        "method": "structured_bilingual_source_evidence_v2",
        "status": "PASSED" if all(checks.values()) else "BLOCKED",
        "checks": checks,
        "claim_results": claim_results,
        "unmapped_article_statements": unmapped_statements,
        "checked_at": datetime.now(UTC).isoformat(),
        "human_fact_check_recorded": False,
        "limitations": "Deterministic lexical and identifier checks are not semantic entailment or a human fact-check; unsupported translations remain for review and claim-list completeness is not guaranteed.",
    }


def apply_automatic_approval(db: Session, article: Article) -> bool:
    """Approve only when enabled and every conservative machine check passes."""
    config = db.get(SchedulerConfig, 1)
    enabled = (
        config.automatic_approval_enabled
        if config is not None and config.automatic_approval_initialized
        else get_settings().auto_approval_enabled
    )
    if not enabled:
        return False
    if article.status != ArticleStatus.REVIEW_PENDING or article.deleted_at is not None:
        return False
    validation = db.scalar(
        select(ValidationResult)
        .where(ValidationResult.article_id == article.id)
        .order_by(ValidationResult.id.desc())
        .limit(1)
    )
    if validation is None:
        return False
    try:
        details = json.loads(validation.details)
    except (TypeError, ValueError):
        return False
    result = automatic_approval_checks(article, details)
    details["automatic_approval"] = result
    validation.details = json.dumps(details, ensure_ascii=False)
    if result["status"] != "PASSED":
        return False
    article.status = ArticleStatus.APPROVED
    article.approved_at = datetime.now(UTC)
    # fact_checked_at intentionally stays NULL: this is a machine result, not a human act.
    record_article_history(db, article, "AUTO_APPROVED_AUTOMATED")
    return True


def has_automatic_approval(db: Session, article: Article) -> bool:
    if article.fact_checked_at is not None or article.status != ArticleStatus.APPROVED:
        return False
    revision = db.scalar(
        select(ArticleRevision.id)
        .where(
            ArticleRevision.article_id == article.id,
            ArticleRevision.action == "AUTO_APPROVED_AUTOMATED",
        )
        .limit(1)
    )
    if revision is None:
        return False
    validation = db.scalar(
        select(ValidationResult)
        .where(ValidationResult.article_id == article.id)
        .order_by(ValidationResult.id.desc())
        .limit(1)
    )
    if validation is None:
        return False
    try:
        return json.loads(validation.details).get("automatic_approval", {}).get("status") == "PASSED"
    except (TypeError, ValueError, AttributeError):
        return False
