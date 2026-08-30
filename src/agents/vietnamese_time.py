"""Deterministic parsing for a deliberately small Vietnamese deadline grammar."""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime, time, timedelta

from src.core.timezone import ensure_app_timezone

_TIME = re.compile(
    r"(?:truoc\s+)?(?P<hour>\d{1,2})\s*(?:(?P<marker>h|gio)(?:\s*(?P<half>ruoi))?|(?P<half_only>ruoi))"
    r"\s*(?P<period>sang|chieu|dem)?\s*(?P<day>hom\s+nay|ngay\s+mai|mai|nay)?\b"
)


def _fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text.casefold()).replace("đ", "d")
    return "".join(char for char in decomposed if unicodedata.category(char) != "Mn")


def normalize_vietnamese_deadline(text: str, *, now: datetime) -> datetime | None:
    """Normalize only a structured, explicit time expression in Vietnam time."""
    normalized = " ".join(_fold(text).split())
    reference = ensure_app_timezone(now)
    match = _TIME.search(normalized)
    if match is None:
        if "sang mai" in normalized:
            return datetime.combine(reference.date() + timedelta(days=1), time(8), reference.tzinfo)
        return None

    hour = int(match.group("hour"))
    minute = 30 if (match.group("half") or match.group("half_only")) else 0
    period = match.group("period")
    if period == "chieu" and hour < 12:
        hour += 12
    elif period == "dem":
        if hour == 12:
            hour, minute = 23, 59
        elif hour < 12:
            hour += 12
    if hour > 23:
        return None
    day_token = (match.group("day") or "").replace(" ", "")
    day = reference.date() + timedelta(days=1 if day_token in {"mai", "ngaymai"} else 0)
    candidate = datetime.combine(day, time(hour, minute), reference.tzinfo)
    return candidate if candidate > reference else None
