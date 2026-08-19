import uuid
from dataclasses import replace
from datetime import datetime, timedelta
from decimal import Decimal

from src.core.timezone import APP_TIMEZONE
from src.optimization.adapter import optimization_result_to_schedule_create
from src.optimization.heuristic import HeuristicScheduler
from src.optimization.models import ChargerCandidate, OptimizationRequest, TimeWindow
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
    assert result.planned_end_time.hour == 7
    assert result.slots[-1].end.hour == 6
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

    assert result.planned_end_time.hour == 7
    assert result.slots[-1].end.hour == 6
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


def test_urgent_deadline_uses_fastest_port_and_returns_maximum_partial_soc() -> None:
    start = datetime(2026, 8, 14, 0, 0, tzinfo=APP_TIMEZONE)
    end = datetime(2026, 8, 14, 0, 15, tzinfo=APP_TIMEZONE)
    station_id = uuid.uuid4()
    slow_connector = uuid.uuid4()
    fast_connector = uuid.uuid4()
    request = OptimizationRequest(
        request_id=uuid.uuid4(),
        battery_capacity_kwh=Decimal("100"),
        current_soc=Decimal("10"),
        target_soc=Decimal("100"),
        charging_efficiency=Decimal("1"),
        vehicle_max_power_kw=Decimal("250"),
        earliest_start_time=start,
        departure_time=end,
        site_power_limit_kw=Decimal("250"),
        chargers=(
            ChargerCandidate(
                id=slow_connector,
                charger_id=uuid.uuid4(),
                station_id=station_id,
                max_power_kw=Decimal("60"),
                connector_type="ccs2",
                station_power_limit_kw=Decimal("250"),
                charger_power_limit_kw=Decimal("60"),
            ),
            ChargerCandidate(
                id=fast_connector,
                charger_id=uuid.uuid4(),
                station_id=station_id,
                max_power_kw=Decimal("150"),
                connector_type="ccs2",
                station_power_limit_kw=Decimal("250"),
                charger_power_limit_kw=Decimal("150"),
            ),
        ),
        required_connector_types=frozenset({"ccs2"}),
        default_price_per_kwh=Decimal("1"),
        deadline_urgent=True,
    )

    result = HeuristicScheduler().optimize(request)

    assert result.connector_id == fast_connector
    assert result.is_partial_fulfillment is True
    assert result.allocated_grid_energy_kwh == Decimal("37.50")
    assert result.expected_final_soc == Decimal("47.50")
    assert result.planned_end_time == end


def test_urgent_deadline_uses_continuous_time_after_arrival() -> None:
    start = datetime(2026, 8, 19, 18, 53, 47, tzinfo=APP_TIMEZONE)
    end = datetime(2026, 8, 19, 19, 30, tzinfo=APP_TIMEZONE)
    arrival = start + timedelta(minutes=1, seconds=9)
    request = OptimizationRequest(
        request_id=uuid.uuid4(),
        battery_capacity_kwh=Decimal("41.9"),
        current_soc=Decimal("10"),
        target_soc=Decimal("100"),
        charging_efficiency=Decimal("0.9"),
        vehicle_max_power_kw=Decimal("60"),
        earliest_start_time=start,
        departure_time=end,
        site_power_limit_kw=Decimal("150"),
        chargers=(
            ChargerCandidate(
                id=uuid.uuid4(),
                charger_id=uuid.uuid4(),
                station_id=uuid.uuid4(),
                max_power_kw=Decimal("150"),
                connector_type="ccs2",
                station_power_limit_kw=Decimal("150"),
                charger_power_limit_kw=Decimal("150"),
                earliest_arrival_time=arrival,
            ),
        ),
        required_connector_types=frozenset({"ccs2"}),
        default_price_per_kwh=Decimal("1"),
        deadline_urgent=True,
    )

    result = HeuristicScheduler().optimize(request)

    assert result.planned_start_time == arrival
    assert len(result.slots) == 1
    assert result.slots[0].start == arrival
    assert result.slots[-1].end == end
    assert result.allocated_grid_energy_kwh > Decimal("35")
    assert result.expected_final_soc > Decimal("85")


def test_urgent_feasible_charge_uses_earliest_part_of_interval() -> None:
    request = replace(
        _request(),
        current_soc=Decimal("50"),
        target_soc=Decimal("55"),
        deadline_urgent=True,
    )

    result = HeuristicScheduler().optimize(request)

    assert result.planned_start_time == request.earliest_start_time
    assert result.slots[0].start == request.earliest_start_time
    assert result.slots[0].end == request.earliest_start_time + timedelta(minutes=10)


def test_continuous_intervals_split_only_around_unavailable_window() -> None:
    start = datetime(2026, 8, 19, 18, 0, tzinfo=APP_TIMEZONE)
    end = start + timedelta(hours=2)
    unavailable_start = start + timedelta(minutes=20)
    unavailable_end = start + timedelta(hours=1, minutes=10)
    request = OptimizationRequest(
        request_id=uuid.uuid4(),
        battery_capacity_kwh=Decimal("100"),
        current_soc=Decimal("0"),
        target_soc=Decimal("100"),
        charging_efficiency=Decimal("1"),
        vehicle_max_power_kw=Decimal("60"),
        earliest_start_time=start,
        departure_time=end,
        site_power_limit_kw=Decimal("60"),
        chargers=(
            ChargerCandidate(
                id=uuid.uuid4(),
                charger_id=uuid.uuid4(),
                station_id=uuid.uuid4(),
                max_power_kw=Decimal("60"),
                connector_type="ccs2",
                station_power_limit_kw=Decimal("60"),
                charger_power_limit_kw=Decimal("60"),
                unavailable_windows=(
                    TimeWindow(unavailable_start, unavailable_end),
                ),
            ),
        ),
        required_connector_types=frozenset({"ccs2"}),
        default_price_per_kwh=Decimal("1"),
        deadline_urgent=True,
    )

    result = HeuristicScheduler().optimize(request)

    assert [(slot.start, slot.end) for slot in result.slots] == [
        (start, unavailable_start),
        (unavailable_end, end),
    ]


def test_flexible_deadline_preserves_fast_port_when_slow_port_can_finish() -> None:
    request = replace(
        _request(),
        battery_capacity_kwh=Decimal("100"),
        current_soc=Decimal("70"),
        target_soc=Decimal("80"),
        vehicle_max_power_kw=Decimal("100"),
        chargers=(),
        default_price_per_kwh=Decimal("1"),
        tariff_windows=(),
    )
    station_id = uuid.uuid4()
    slow_connector = uuid.uuid4()
    request = replace(
        request,
        chargers=(
            ChargerCandidate(
                id=slow_connector,
                charger_id=uuid.uuid4(),
                station_id=station_id,
                max_power_kw=Decimal("10"),
                connector_type="ccs2",
                station_power_limit_kw=Decimal("100"),
                charger_power_limit_kw=Decimal("10"),
            ),
            ChargerCandidate(
                id=uuid.uuid4(),
                charger_id=uuid.uuid4(),
                station_id=station_id,
                max_power_kw=Decimal("100"),
                connector_type="ccs2",
                station_power_limit_kw=Decimal("100"),
                charger_power_limit_kw=Decimal("100"),
            ),
        ),
    )

    result = HeuristicScheduler().optimize(request)

    assert result.connector_id == slow_connector
    assert result.is_partial_fulfillment is False


def test_schedule_payload_exposes_selected_charger_and_power() -> None:
    request = _request()
    result = HeuristicScheduler().optimize(request)

    payload = optimization_result_to_schedule_create(
        result,
        recommendations=[result],
        station_names={result.station_id: "Trạm Trung Tâm"},
        connector_metadata={
            result.connector_id: {
                "charger_name": "DC 60 kW số 1",
                "charger_code": "DC60-01",
                "charger_max_power_kw": Decimal("60"),
                "connector_number": 1,
                "connector_max_power_kw": Decimal("60"),
            }
        },
        requested_target_soc=request.target_soc,
    )

    recommendation = payload.optimization_reason["station_recommendations"][0]
    assert recommendation["station_name"] == "Trạm Trung Tâm"
    assert recommendation["charger_name"] == "DC 60 kW số 1"
    assert recommendation["charger_max_power_kw"] == "60"
    assert recommendation["max_planned_power_kw"] == "18.00"


def test_urgent_schedule_payload_reports_earliest_strategy() -> None:
    request = replace(_request(), deadline_urgent=True)
    result = HeuristicScheduler().optimize(request)

    payload = optimization_result_to_schedule_create(
        result,
        deadline_urgent=True,
        requested_target_soc=request.target_soc,
    )

    assert payload.optimization_reason["tariff_strategy"] == "urgent_earliest"
