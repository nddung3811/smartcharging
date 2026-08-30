"""Convert a structured Vietnamese clock deadline to a duration."""

import re
from datetime import datetime, timedelta

DEADLINE = re.compile(r"(?P<hour>\d{1,2})[:h](?P<minute>\d{2})\s+(?P<day>hôm nay|ngày mai)")


def minutes_until_deadline(text: str, now: datetime) -> float:
    """Accept explicit clock times such as '07:00 ngày mai'."""
    if now.utcoffset() is None:
        raise ValueError("A timezone-aware clock is required")
    match = DEADLINE.fullmatch(text.strip().lower())
    if match is None:
        raise ValueError("Use HH:MM hôm nay or HH:MM ngày mai")
    deadline = now.replace(
        hour=int(match["hour"]), minute=int(match["minute"]), second=0, microsecond=0
    )
    if match["day"] == "ngày mai":
        deadline += timedelta(days=1)
    remaining = (deadline.timestamp() - now.timestamp()) / 60
    if remaining <= 0:
        raise ValueError("Deadline must be in the future")
    return remaining
