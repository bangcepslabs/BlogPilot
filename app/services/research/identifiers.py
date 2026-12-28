"""Conservative extraction and normalization for factual identifiers."""

from __future__ import annotations

import re
from datetime import date

_URL = re.compile(r"https?://[^\s<>\])]+", re.IGNORECASE)
_MARKDOWN_LINK = re.compile(r"\[([^\]]*)\]\(\s*<?[^\s)>]+>?[^)]*\)")
_NUMERIC_DATE = re.compile(
    r"(?<!\d)(20\d{2})([-/.])(\d{1,2})(?:\2(\d{1,2}))?(?![\d./-])"
)
_KOREAN_DATE = re.compile(r"(?<!\d)(20\d{2})년\s*(\d{1,2})월(?:\s*(\d{1,2})일)?")
_MONTH_DATE = re.compile(
    r"(?<![A-Za-z])(?:(January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)"
    r"\s+(\d{1,2})(?:st|nd|rd|th)?[,]?\s+(20\d{2})|"
    r"(\d{1,2})(?:st|nd|rd|th)?\s+(January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[,]?\s+(20\d{2}))(?![A-Za-z])",
    re.IGNORECASE,
)
_OTHER_IDENTIFIER = re.compile(
    r"CVE-\d{4}-\d{4,7}|(?<![A-Za-z0-9.])v?\d+(?:\.\d+){1,3}(?![A-Za-z0-9.])|"
    r"(?<!\d)\d+(?:\.\d+)?\s?(?:%|ms|milliseconds?|seconds?|minutes?|hours?|MB|GB|TB|"
    r"건|회|개|명|배|초|분|시간|일)(?![A-Za-z0-9])",
    re.IGNORECASE,
)

_MONTH_NUMBERS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7,
    "july": 7, "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10, "nov": 11, "november": 11, "dec": 12,
    "december": 12,
}


def without_markdown_urls(text: str) -> str:
    """Keep Markdown link labels while removing destinations and bare URLs."""
    return _URL.sub(" ", _MARKDOWN_LINK.sub(lambda match: match.group(1), text or ""))


def _date_record(year: str, month: str, day: str | None, raw: str) -> dict[str, str | bool]:
    try:
        if day is None:
            normalized = f"{int(year):04d}-{int(month):02d}"
            date.fromisoformat(normalized + "-01")
        else:
            normalized = date(int(year), int(month), int(day)).isoformat()
        return {"kind": "date", "value": normalized, "raw": raw, "valid": True}
    except (ValueError, OverflowError):
        return {"kind": "date", "value": "", "raw": raw, "valid": False}


def extract_identifiers(text: str) -> list[dict[str, str | bool]]:
    """Extract dates, versions, CVEs and measured quantities, excluding link URLs."""
    source = without_markdown_urls(text)
    records: list[dict[str, str | bool]] = []
    spans: list[tuple[int, int]] = []

    for pattern in (_NUMERIC_DATE, _KOREAN_DATE, _MONTH_DATE):
        for match in pattern.finditer(source):
            if any(match.start() < end and match.end() > start for start, end in spans):
                continue
            groups = match.groups()
            if pattern is _NUMERIC_DATE:
                year, month, day = groups[0], groups[2], groups[3]
            elif pattern is _KOREAN_DATE:
                year, month, day = groups
            elif groups[0] is not None:
                month, day, year = groups[0], groups[1], groups[2]
                month = str(_MONTH_NUMBERS[month.casefold()])
            else:
                day, month, year = groups[3], groups[4], groups[5]
                month = str(_MONTH_NUMBERS[month.casefold()])
            records.append(_date_record(year, month, day, match.group(0)))
            spans.append((match.start(), match.end()))

    masked = list(source)
    for start, end in spans:
        masked[start:end] = " " * (end - start)
    for match in _OTHER_IDENTIFIER.finditer("".join(masked)):
        raw = match.group(0).strip()
        cve = raw.upper().startswith("CVE-")
        kind = "cve" if cve else "number"
        records.append({"kind": kind, "value": raw.casefold(), "raw": raw, "valid": True})
    return records


def identifier_supported(claim_records: list[dict], evidence_records: list[dict]) -> tuple[bool, list[str]]:
    """Require every claim identifier to be valid and present in official evidence."""
    errors: list[str] = []
    available = {(item["kind"], item["value"]) for item in evidence_records if item.get("valid")}
    for item in claim_records:
        if not item.get("valid"):
            errors.append(f"invalid_identifier:{item.get('raw', '')}")
        elif (item.get("kind"), item.get("value")) not in available:
            errors.append(f"unconfirmed_identifier:{item.get('raw', '')}")
    return not errors, errors
