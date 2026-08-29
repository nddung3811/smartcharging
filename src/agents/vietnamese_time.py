"""Deterministic normalization for the small Vietnamese deadline vocabulary we support."""

from __future__ import annotations

import re
from datetime import datetime, time, timedelta

from src.core.timezone import ensure_app_timezone


def normalize_vietnamese_deadline(text: str, *, now: datetime) -> datetime | None:
    """Return a Vietnam-local deadline only for unambiguous supported phrases."""
    normalized = " ".join(text.casefold().split())
    reference = ensure_app_timezone(now)
    day = reference.date() + timedelta(days=1 if "mai" in normalized else 0)

    if "trước 12 giờ đêm" in normalized or "truoc 12 gio dem" in normalized:
        return datetime.combine(day, time(23, 59), tzinfo=reference.tzinfo)

    if "sáng mai" in normalized or "sang mai" in normalized:
        return datetime.combine(day, time(8), tzinfo=reference.tzinfo)

    if not any(token in normalized for token in ("giờ", "gio", "rưỡi", "ruoi", "chiều", "chieu")):
        return None

    match = re.search(
        r"\b(\d{1,2})(?:\s*(?:giờ|gio))?\s*(rưỡi|ruoi)?\s*(chiều|chieu)?",
        normalized,
    )
    if match:
        hour = int(match.group(1))
        minute = 30 if match.group(2) else 0
        if match.group(3):
            hour += 12 if hour < 12 else 0
        if hour <= 23:
            return datetime.combine(day, time(hour, minute), tzinfo=reference.tzinfo)

    return None
