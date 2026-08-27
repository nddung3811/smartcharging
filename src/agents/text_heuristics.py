"""Small deterministic parsers for high-confidence scalar syntax.

Semantic interpretation belongs to typed capability extractors. This module is
deliberately limited to normalization, numeric SoC replies and relative
durations that can be parsed without classifying the user's request.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any


def normalize_text(value: Any) -> str:
    decomposed = unicodedata.normalize("NFD", str(value).casefold())
    accent_free = "".join(char for char in decomposed if not unicodedata.combining(char))
    return " ".join(accent_free.replace("đ", "d").split())


SOC_ANSWER_PATTERN = re.compile(r"^\s*\d{1,3}(?:[.,]\d+)?\s*%?\s*$")
SOC_BARE_RANGE_PATTERN = re.compile(
    r"^\s*(\d{1,3})\s*%?\s*(?:-|–|—|den|toi|len)\s*"
    r"(\d{1,3})\s*%?(?:\s*[,;].*)?$"
)
RELATIVE_DEPARTURE_PATTERN = re.compile(
    r"\b(?:dung\s+|khoang\s+|co\s+|tam\s+)?(\d+(?:[.,]\d+)?)\s*"
    r"(?:tieng|gio|h)\s*(?:nua|sau)?(?:\s+(?:lay|can xe))?\b"
)


def _compact_vehicle_text(value: Any) -> str:
    return "".join(character for character in normalize_text(value) if character.isalnum())


def _explicit_soc_pair(content: str) -> tuple[int, int] | None:
    match = SOC_BARE_RANGE_PATTERN.fullmatch(normalize_text(content))
    if match is None:
        return None
    current_soc, target_soc = (int(value) for value in match.groups())
    return None if current_soc > 100 or target_soc > 100 else (current_soc, target_soc)


def _explicit_soc_values(content: str, missing_fields: Sequence[str]) -> dict[str, int]:
    pair = _explicit_soc_pair(content)
    if pair is not None:
        return {"current_soc": pair[0], "target_soc": pair[1]}
    normalized = normalize_text(content)
    if SOC_ANSWER_PATTERN.fullmatch(normalized) is None:
        return {}
    numeric = int(normalized.rstrip("%").strip().replace(",", ".").split(".")[0])
    if numeric > 100:
        return {}
    if "current_soc" in missing_fields:
        return {"current_soc": numeric}
    if "target_soc" in missing_fields:
        return {"target_soc": numeric}
    return {}


def _relative_departure_time(content: str, now: datetime) -> datetime | None:
    """Parse a bounded numeric relative pickup duration."""

    match = RELATIVE_DEPARTURE_PATTERN.search(normalize_text(content))
    if match is None:
        return None
    hours = float(match.group(1).replace(",", "."))
    if not 0 < hours <= 168:
        return None
    return now + timedelta(hours=hours)


def _explicit_charging_preference(
    content: str,
    expected_fields: Sequence[str],
) -> bool | None:
    """Resolve terse answers only while the workflow awaits a preference."""

    if not set(expected_fields).intersection({"charging_preference", "departure_time"}):
        return None
    normalized = normalize_text(content).strip(" .,!?")
    if normalized in {"ngay", "sac ngay", "luon", "sac luon", "bay gio"}:
        return True
    return None


__all__ = [name for name in globals() if name.startswith("_") and not name.startswith("__")]
