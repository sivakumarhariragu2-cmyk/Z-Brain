import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from difflib import SequenceMatcher
from typing import Optional, Tuple

_UNIT_MAP = {
    "day": "days",
    "days": "days",
    "d": "days",
    "week": "weeks",
    "weeks": "weeks",
    "wk": "weeks",
    "month": "months",
    "months": "months",
    "mo": "months",
    "year": "years",
    "years": "years",
    "yr": "years",
    "yrs": "years",
    "hour": "hours",
    "hours": "hours",
    "hr": "hours",
    "hrs": "hours",
    "minute": "minutes",
    "minutes": "minutes",
    "min": "minutes",
    "mins": "minutes",
    "%": "percent",
    "pct": "percent",
    "percent": "percent",
    "percentage": "percent",
    "$": "USD",
    "usd": "USD",
    "dollar": "USD",
    "dollars": "USD",
    "€": "EUR",
    "eur": "EUR",
    "euro": "EUR",
    "euros": "EUR",
    "₹": "INR",
    "inr": "INR",
    "rs": "INR",
    "rupee": "INR",
    "rupees": "INR",
}

_DATE_FORMATS = (
    "%Y-%m-%d",
    "%d %B %Y",
    "%B %d, %Y",
    "%d %b %Y",
    "%b %d, %Y",
    "%Y/%m/%d",
    "%d/%m/%Y",
    "%m/%d/%Y",
)


def normalize_date(raw: Optional[str]) -> Optional[date]:
    if not raw or not raw.strip():
        return None
    cleaned = re.sub(r"\s+", " ", raw.strip())
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(cleaned, fmt).date()
        except ValueError:
            continue
    return None


def normalize_unit(raw_unit: Optional[str]) -> Optional[str]:
    if not raw_unit or not raw_unit.strip():
        return None
    cleaned = raw_unit.strip()
    return _UNIT_MAP.get(cleaned.lower(), cleaned)


def normalize_value_and_unit(
    raw_value: Optional[str], raw_unit: Optional[str]
) -> Tuple[Optional[str], Optional[str]]:
    val = raw_value.strip() if raw_value and raw_value.strip() else None
    unit = normalize_unit(raw_unit)
    if val is None:
        return None, unit

    # Detect currency prefix like $50,000 or ₹1,000
    for symbol, mapped_unit in (("$", "USD"), ("€", "EUR"), ("₹", "INR")):
        if val.startswith(symbol):
            val = val[len(symbol) :].strip()
            if unit is None:
                unit = mapped_unit

    # Detect trailing % like 15%
    if val.endswith("%"):
        val = val[:-1].strip()
        if unit is None:
            unit = "percent"

    # Strip grouping commas from pure numbers while preserving exact decimal text
    candidate_num = val.replace(",", "")
    try:
        Decimal(candidate_num)
        val = candidate_num
    except InvalidOperation:
        pass

    return val, unit


def normalize_predicate(raw: Optional[str]) -> Optional[str]:
    if not raw or not raw.strip():
        return None
    s = re.sub(r"[^a-zA-Z0-9]+", "_", raw.strip().lower()).strip("_")
    return s[:200] if s else None


def normalize_text_field(raw: Optional[str], max_len: int = 500) -> Optional[str]:
    if not raw or not raw.strip():
        return None
    s = re.sub(r"\s+", " ", raw.strip())
    return s[:max_len]


def _norm_scope(scope: Optional[str]) -> str:
    return re.sub(r"\s+", " ", (scope or "").strip().lower())


def is_near_duplicate_claim(
    statement_a: str,
    scope_a: Optional[str],
    effective_date_a: Optional[date],
    subject_a: Optional[str],
    predicate_a: Optional[str],
    value_a: Optional[str],
    statement_b: str,
    scope_b: Optional[str],
    effective_date_b: Optional[date],
    subject_b: Optional[str],
    predicate_b: Optional[str],
    value_b: Optional[str],
) -> bool:
    """Detect near-duplicate claims while NEVER merging claims with different scopes or effective dates."""
    if _norm_scope(scope_a) != _norm_scope(scope_b):
        return False
    if effective_date_a != effective_date_b:
        return False

    if (
        subject_a
        and subject_b
        and predicate_a
        and predicate_b
        and subject_a.strip().lower() == subject_b.strip().lower()
        and predicate_a.strip().lower() == predicate_b.strip().lower()
        and (value_a or "").strip().lower() == (value_b or "").strip().lower()
    ):
        return True

    ratio = SequenceMatcher(
        None,
        re.sub(r"\s+", " ", statement_a.strip().lower()),
        re.sub(r"\s+", " ", statement_b.strip().lower()),
    ).ratio()
    return ratio >= 0.90
