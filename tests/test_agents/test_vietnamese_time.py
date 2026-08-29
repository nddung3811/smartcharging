from datetime import datetime
from unittest.mock import AsyncMock

import pytest
from langchain_core.messages import HumanMessage

from src.agents.nodes import charging_request
from src.agents.schemas import ChargingRequestExtraction
from src.agents.vietnamese_time import normalize_vietnamese_deadline
from src.core.timezone import APP_TIMEZONE


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("xe VF 7 Plus pin 18%, trước 5 rưỡi chiều", (2026, 8, 29, 17, 30)),
        ("cần 11 kWh trước 5 giờ chiều nay", (2026, 8, 29, 17, 0)),
        ("10 giờ sáng mai", (2026, 8, 30, 10, 0)),
        ("sạc trước 5h chiều nay", (2026, 8, 29, 17, 0)),
        ("5 giờ chiều nay", (2026, 8, 29, 17, 0)),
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


def test_past_today_deadline_is_not_rolled_to_tomorrow() -> None:
    assert normalize_vietnamese_deadline(
        "trước 5 giờ chiều nay",
        now=datetime(2026, 8, 29, 18, tzinfo=APP_TIMEZONE),
    ) is None


@pytest.mark.asyncio
async def test_request_node_uses_structured_time_not_vehicle_or_energy_numbers(monkeypatch) -> None:
    monkeypatch.setattr(charging_request, "local_now", lambda: datetime(2026, 8, 29, 9, tzinfo=APP_TIMEZONE))
    monkeypatch.setattr(charging_request, "_manual_location_update", AsyncMock(return_value=None))
    monkeypatch.setattr(charging_request, "planned_arguments", lambda *_: None)
    monkeypatch.setattr(charging_request, "_structured", AsyncMock(return_value=ChargingRequestExtraction()))

    update = await charging_request.extract_charging_request_node({
        "messages": [HumanMessage(content="xe VF 7 Plus pin 18%, trước 5 rưỡi chiều")],
        "extracted_data": {"current_soc": 18},
    })

    assert update["extracted_data"]["departure_time"].hour == 17
    assert update["extracted_data"]["departure_time"].minute == 30
