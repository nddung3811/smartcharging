from datetime import datetime

import pytest

from src.agents.vietnamese_time import normalize_vietnamese_deadline
from src.core.timezone import APP_TIMEZONE


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("5 giờ chiều nay", (2026, 8, 29, 17, 0)),
        ("5 rưỡi chiều", (2026, 8, 29, 17, 30)),
        ("trước 12 giờ đêm", (2026, 8, 29, 23, 59)),
        ("sáng mai", (2026, 8, 30, 8, 0)),
    ],
)
def test_normalizes_supported_vietnamese_deadlines(text, expected) -> None:
    result = normalize_vietnamese_deadline(
        text,
        now=datetime(2026, 8, 29, 9, 15, tzinfo=APP_TIMEZONE),
    )

    assert result is not None
    assert (result.year, result.month, result.day, result.hour, result.minute) == expected
    assert result.tzinfo == APP_TIMEZONE


def test_does_not_invent_deadline_for_ambiguous_text() -> None:
    assert normalize_vietnamese_deadline("sạc lúc thuận tiện", now=datetime.now(APP_TIMEZONE)) is None
