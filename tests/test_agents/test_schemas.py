from datetime import datetime, timedelta

import pytest
from pydantic import ValidationError

from src.agents.schemas import (
    ChargingRequestExtraction,
    ChargingRequestUpdateExtraction,
    ScheduleQueryExtraction,
)


def test_charging_extraction_normalizes_naive_departure_to_gmt_plus_7() -> None:
    extraction = ChargingRequestExtraction(
        current_soc=35,
        target_soc=90,
        departure_time=datetime(2026, 8, 12, 7),
    )

    assert extraction.departure_time is not None
    assert extraction.departure_time.utcoffset() == timedelta(hours=7)


def test_charging_extraction_rejects_vehicle_from_conversation() -> None:
    with pytest.raises(ValidationError):
        ChargingRequestExtraction(vehicle_id="1")


def test_update_extraction_normalizes_deadline_and_ignores_choice_number() -> None:
    extraction = ChargingRequestUpdateExtraction(
        charging_request_id="2",
        target_soc=90,
        departure_time=datetime(2026, 8, 14, 7),
    )

    assert extraction.charging_request_id is None
    assert extraction.target_soc == 90
    assert extraction.departure_time is not None
    assert extraction.departure_time.utcoffset() == timedelta(hours=7)


def test_schedule_query_ignores_license_plate_in_uuid_field() -> None:
    extraction = ScheduleQueryExtraction(vehicle_id="36A-036.36")

    assert extraction.vehicle_id is None
