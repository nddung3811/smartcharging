import uuid
from dataclasses import replace
from datetime import datetime
from decimal import Decimal

from src.core.timezone import APP_TIMEZONE
from src.optimization.heuristic import HeuristicScheduler
from src.optimization.models import ChargerCandidate, OptimizationRequest
from src.optimization.tariffs import (
    NORMAL_RATE,
    OFF_PEAK_RATE,
    PEAK_RATE,
    business_tariff_windows,
)


def _request(*, immediate: bool = False) -> OptimizationRequest:
    start = datetime(2026, 8, 14, 0, 0, tzinfo=APP_TIMEZONE)
    end = datetime(2026, 8, 14, 7, 0, tzinfo=APP_TIMEZONE)
    station_id = uuid.uuid4()
    charger_id = uuid.uuid4()
    return OptimizationRequest(
        request_id=uuid.uuid4(),
        battery_capacity_kwh=Decimal("60"),
        current_soc=Decimal("50"),
        target_soc=Decimal("80"),
        charging_efficiency=Decimal("1"),
        vehicle_max_power_kw=Decimal("18"),
        earliest_start_time=start,
        departure_time=end,
        site_power_limit_kw=Decimal("18"),
        chargers=(
            ChargerCandidate(
                id=uuid.uuid4(),
                charger_id=charger_id,
                station_id=station_id,
                max_power_kw=Decimal("18"),
                connector_type="ccs2",
                station_power_limit_kw=Decimal("18"),
                charger_power_limit_kw=Decimal("18"),
            ),
        ),
        required_connector_types=frozenset({"ccs2"}),
        tariff_windows=business_tariff_windows(start, end),
        charge_immediately=immediate,
    )


def test_business_tariff_boundaries_use_operator_input_prices() -> None:
    start = datetime(2026, 8, 14, 0, 0, tzinfo=APP_TIMEZONE)
    end = datetime(2026, 8, 15, 0, 0, tzinfo=APP_TIMEZONE)

    windows = business_tariff_windows(start, end)

    assert [window.price_per_kwh for window in windows] == [
        OFF_PEAK_RATE,
        NORMAL_RATE,
        PEAK_RATE,
        NORMAL_RATE,
    ]
    assert windows[1].start.hour == 6
    assert windows[2].start.hour == 17 and windows[2].start.minute == 30
    assert windows[3].start.hour == 22 and windows[3].start.minute == 30


def test_deadline_schedule_uses_latest_slots_inside_cheapest_window() -> None:
    result = HeuristicScheduler().optimize(_request())

    assert result.planned_start_time.hour == 5
    assert result.planned_end_time.hour == 6
    assert {slot.electricity_price for slot in result.slots} == {OFF_PEAK_RATE}


def test_immediate_schedule_starts_at_earliest_available_time() -> None:
    result = HeuristicScheduler().optimize(_request(immediate=True))

    assert result.planned_start_time.hour == 0
    assert result.planned_end_time.hour == 1


def test_deadline_partial_slot_is_compressed_against_cheap_window_end() -> None:
    request = _request()
    request = replace(
        request,
        current_soc=Decimal("60"),
        target_soc=Decimal("80"),
    )

    result = HeuristicScheduler().optimize(request)

    assert result.planned_end_time.hour == 6
    assert result.planned_start_time.hour == 5
    assert result.planned_start_time.minute == 20
    assert result.slots[0].planned_power_kw == Decimal("18")


def test_fractional_energy_does_not_create_zero_duration_residual_slot() -> None:
    request = replace(
        _request(),
        battery_capacity_kwh=Decimal("87.7"),
        current_soc=Decimal("10"),
        target_soc=Decimal("90"),
    )

    result = HeuristicScheduler().optimize(request)

    assert all(slot.end > slot.start for slot in result.slots)
    assert result.expected_final_soc >= Decimal("89.999999")
