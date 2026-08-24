import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from src.optimization.constraints import (
    remaining_grid_power_kw,
    validate_optimization_request,
)
from src.optimization.models import (
    ChargerCandidate,
    ChargerLoadWindow,
    GridLoadWindow,
    OptimizationRequest,
)


def test_windows_may_overlap_across_different_stations_and_chargers() -> None:
    start = datetime(2026, 8, 13, tzinfo=UTC)
    end = start + timedelta(hours=1)
    station_a, station_b = uuid.uuid4(), uuid.uuid4()
    charger_a, charger_b = uuid.uuid4(), uuid.uuid4()
    candidates = (
        _candidate(station_a, charger_a),
        _candidate(station_b, charger_b),
    )
    request = _request(
        start,
        end,
        candidates,
        grid_windows=(
            GridLoadWindow(start, end, Decimal("10"), station_id=station_a),
            GridLoadWindow(start, end, Decimal("20"), station_id=station_b),
        ),
        charger_windows=(
            ChargerLoadWindow(start, end, charger_a, Decimal("5")),
            ChargerLoadWindow(start, end, charger_b, Decimal("7")),
        ),
    )

    validate_optimization_request(request)


def test_remaining_power_enforces_station_and_charger_aggregate_limits() -> None:
    start = datetime(2026, 8, 13, tzinfo=UTC)
    end = start + timedelta(hours=1)
    station_id, charger_id = uuid.uuid4(), uuid.uuid4()
    candidate = _candidate(station_id, charger_id)
    request = _request(
        start,
        end,
        (candidate,),
        grid_windows=(
            GridLoadWindow(
                start,
                end,
                base_load_kw=Decimal("20"),
                committed_ev_load_kw=Decimal("30"),
                station_id=station_id,
            ),
        ),
        charger_windows=(
            ChargerLoadWindow(start, end, charger_id, Decimal("40")),
        ),
    )

    # Station còn 40 kW; trụ còn 20 kW, nên giới hạn hiệu lực là 20 kW.
    assert remaining_grid_power_kw(request, candidate, start, end) == Decimal("20")


def _candidate(station_id: uuid.UUID, charger_id: uuid.UUID) -> ChargerCandidate:
    return ChargerCandidate(
        id=uuid.uuid4(),
        charger_id=charger_id,
        station_id=station_id,
        max_power_kw=Decimal("60"),
        connector_type="ccs2",
        station_power_limit_kw=Decimal("100"),
        station_reserved_power_kw=Decimal("10"),
        charger_power_limit_kw=Decimal("60"),
    )


def _request(
    start: datetime,
    end: datetime,
    candidates: tuple[ChargerCandidate, ...],
    *,
    grid_windows: tuple[GridLoadWindow, ...],
    charger_windows: tuple[ChargerLoadWindow, ...],
) -> OptimizationRequest:
    return OptimizationRequest(
        request_id=uuid.uuid4(),
        battery_capacity_kwh=Decimal("40"),
        current_soc=Decimal("20"),
        target_soc=Decimal("80"),
        charging_efficiency=Decimal("0.9"),
        vehicle_max_power_kw=Decimal("50"),
        earliest_start_time=start,
        departure_time=end,
        site_power_limit_kw=Decimal("100"),
        required_connector_types=frozenset({"ccs2"}),
        chargers=candidates,
        grid_load_windows=grid_windows,
        charger_load_windows=charger_windows,
        default_price_per_kwh=Decimal("3858"),
    )
