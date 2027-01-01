"""Conservative extraction and normalization for factual identifiers."""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal, InvalidOperation

_URL = re.compile(r"https?://[^\s<>\])]+", re.IGNORECASE)
_MARKDOWN_LINK = re.compile(r"\[([^\]]*)\]\(\s*<?[^\s)>]+>?[^)]*\)")
_NUMERIC_DATE = re.compile(
    r"(?<!\d)(20\d{2})([-/.])(\d{1,2})(?:\2(\d{1,2}))?(?![\d./-])"
)
_KOREAN_DATE = re.compile(
    r"(?<!\d)(?:(?P<year>20\d{2})\s*\ub144\s*)?"
    r"(?P<month>\d{1,2})\s*\uc6d4\s*(?P<day>\d{1,2})\s*\uc77c"
)
_MONTH_DATE = re.compile(
    r"(?<![A-Za-z])(?:(January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)"
    r"\s+(\d{1,2})(?:st|nd|rd|th)?[,]?\s+(20\d{2})|"
    r"(\d{1,2})(?:st|nd|rd|th)?\s+(January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[,]?\s+(20\d{2}))(?![A-Za-z])",
    re.IGNORECASE,
)
_MONTH_DAY = re.compile(
    r"(?<![A-Za-z])(?P<month>January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)"
    r"\s+(?P<day>\d{1,2})(?:st|nd|rd|th)?(?![A-Za-z0-9])",
    re.IGNORECASE,
)
_VERSION_OR_CVE = re.compile(
    r"CVE-\d{4}-\d{4,7}|(?<![A-Za-z0-9.])v?\d+(?:\.\d+){1,3}(?![A-Za-z0-9]|\.\d)",
    re.IGNORECASE,
)
_QUANTITY = re.compile(
    r"(?<![A-Za-z0-9.])(?P<approx>(?:approximately|about|roughly|around)\s*|~|\uc57d\s*)?"
    r"(?P<number>\d[\d,]*(?:\.\d+)?)\s*-?\s*"
    r"(?P<unit>billion|millions?|trillions?|thousands?|months?|hours?|minutes?|seconds?|years?|"
    r"automations?|commits?|pushes|percent|milliseconds?|nodes?|MB|GB|TB|%|"
    r"\uac1c\uc6d4|\uc2dc\uac04|\ubd84|\ucd08|\ub144|\uc5b5|\ub9cc|\uac1c|\uac74|\ud68c|\uba85)"
    r"(?![A-Za-z])",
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


def _month_day_year(source: str, match: re.Match[str]) -> str | None:
    # Month/day-only English dates inherit a year only when their paragraph has
    # exactly one explicit year. Sentence splitting is unsafe here because the
    # year may occur earlier in the same source sentence (and decimals contain
    # periods); paragraph scope keeps the inference narrow.
    boundary = re.compile(r"\n\s*\n")
    previous = list(boundary.finditer(source, 0, match.start()))
    sentence_start = previous[-1].end() if previous else 0
    following = boundary.search(source, match.end())
    sentence_end = following.start() if following else len(source)
    years = set(re.findall(r"(?<!\d)(20\d{2})(?!\d)", source[sentence_start:sentence_end]))
    return next(iter(years)) if len(years) == 1 else None


def _quantity_record(match: re.Match[str]) -> dict[str, str | bool]:
    raw_unit = match.group("unit").casefold()
    try:
        value = Decimal(match.group("number").replace(",", ""))
        if raw_unit in {"billion", "billions"}:
            value *= Decimal(1_000_000_000)
            unit = "absolute_count"
        elif raw_unit in {"million", "millions"}:
            value *= Decimal(1_000_000)
            unit = "absolute_count"
        elif raw_unit in {"trillion", "trillions"}:
            value *= Decimal(1_000_000_000_000)
            unit = "absolute_count"
        elif raw_unit in {"thousand", "thousands"}:
            value *= Decimal(1_000)
            unit = "absolute_count"
        elif raw_unit == "\uc5b5":
            value *= Decimal(100_000_000)
            unit = "absolute_count"
        elif raw_unit == "\ub9cc":
            value *= Decimal(10_000)
            unit = "absolute_count"
        elif raw_unit in {"month", "months", "\uac1c\uc6d4"}:
            unit = "duration_month"
        elif raw_unit in {"hour", "hours", "\uc2dc\uac04"}:
            unit = "duration_hour"
        elif raw_unit in {"minute", "minutes", "\ubd84"}:
            unit = "duration_minute"
        elif raw_unit in {"second", "seconds", "\ucd08"}:
            unit = "duration_second"
        elif raw_unit in {"year", "years", "\ub144"}:
            unit = "duration_year"
        elif raw_unit in {"%", "percent"}:
            unit = "percent"
        elif raw_unit in {"ms", "millisecond", "milliseconds"}:
            unit = "duration_millisecond"
        elif raw_unit in {"mb", "gb", "tb"}:
            unit = raw_unit
        else:
            unit = "count"
        return {
            "kind": "quantity",
            "value": f"{format(value.normalize(), 'f')}|{unit}",
            "raw": match.group(0).strip(),
            "valid": True,
            "approximate": bool(match.group("approx")),
        }
    except (InvalidOperation, ValueError):
        return {
            "kind": "quantity", "value": "", "raw": match.group(0).strip(),
            "valid": False, "approximate": bool(match.group("approx")),
        }


def extract_identifiers(text: str) -> list[dict[str, str | bool]]:
    """Extract dates, versions, CVEs and unit-aware quantities, excluding URLs."""
    source = without_markdown_urls(text)
    records: list[dict[str, str | bool]] = []
    spans: list[tuple[int, int]] = []

    for match in _NUMERIC_DATE.finditer(source):
        year, month, day = match.group(1), match.group(3), match.group(4)
        records.append(_date_record(year, month, day, match.group(0)))
        spans.append(match.span())

    for match in _KOREAN_DATE.finditer(source):
        if any(match.start() < end and match.end() > start for start, end in spans):
            continue
        if match.group("year"):
            records.append(_date_record(match.group("year"), match.group("month"), match.group("day"), match.group(0)))
            spans.append(match.span())

    for match in _MONTH_DATE.finditer(source):
        if any(match.start() < end and match.end() > start for start, end in spans):
            continue
        if match.group(1) is not None:
            month, day, year = match.group(1), match.group(2), match.group(3)
        else:
            day, month, year = match.group(4), match.group(5), match.group(6)
        records.append(_date_record(year, str(_MONTH_NUMBERS[month.casefold()]), day, match.group(0)))
        spans.append(match.span())

    for match in _MONTH_DAY.finditer(source):
        if any(match.start() < end and match.end() > start for start, end in spans):
            continue
        year = _month_day_year(source, match)
        if year is not None:
            month = str(_MONTH_NUMBERS[match.group("month").casefold()])
            records.append(_date_record(year, month, match.group("day"), match.group(0)))
            spans.append(match.span())

    masked = list(source)
    for start, end in spans:
        masked[start:end] = " " * (end - start)
    masked_text = "".join(masked)
    for match in _QUANTITY.finditer(masked_text):
        records.append(_quantity_record(match))
        for index in range(match.start(), match.end()):
            masked[index] = " "
    masked_text = "".join(masked)
    for match in _VERSION_OR_CVE.finditer(masked_text):
        raw = match.group(0).strip()
        kind = "cve" if raw.upper().startswith("CVE-") else "number"
        records.append({"kind": kind, "value": raw.casefold(), "raw": raw, "valid": True})
    return records


def identifier_supported(claim_records: list[dict], evidence_records: list[dict]) -> tuple[bool, list[str]]:
    """Require valid dates, identifiers, values, units, and estimate status to match."""
    available = {
        (item["kind"], item["value"], bool(item.get("approximate")))
        for item in evidence_records
        if item.get("valid")
    }
    errors: list[str] = []
    for item in claim_records:
        if not item.get("valid"):
            errors.append(f"invalid_identifier:{item.get('raw', '')}")
        elif (
            item.get("kind"), item.get("value"), bool(item.get("approximate"))
        ) not in available:
            errors.append(f"unconfirmed_identifier:{item.get('raw', '')}")
    return not errors, errors
