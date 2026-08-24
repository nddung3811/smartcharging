from copy import deepcopy

from src.verified_charging.domain import AcceptedPlan, Charger, ConnectorType, EVRequest, NetworkState, Station
from src.verified_charging.recommendation.scheduling import (
    allocated_power_kw,
    candidate_start_minutes,
    charge_minutes,
    decision_minute,
    find_best_candidate_for_station,
    station_arrival_minute,
)


def _request(
    *,
    energy_kwh: float = 10.0,
    max_power_kw: float = 60.0,
    arrival_minute: int = 0,
    deadline_minute: int = 300,
    max_wait_minutes: int = 100,
) -> EVRequest:
    return EVRequest(
        "request-001",
        "origin-001",
        ConnectorType.CCS2,
        energy_kwh,
        max_power_kw,
        arrival_minute,
        deadline_minute,
        max_wait_minutes,
    )


def _station(
    *,
    station_id: str = "station-001",
    charger_specs: tuple[tuple[str, float], ...] = (("charger-001", 60.0),),
    site_cap_kw: float = 120.0,
) -> Station:
    return Station(
        station_id,
        site_cap_kw,
        [Charger(charger_id, ConnectorType.CCS2, power_kw) for charger_id, power_kw in charger_specs],
    )


def _state(
    station: Station,
    *,
    current_minute: int = 0,
    plans: list[AcceptedPlan] | None = None,
) -> NetworkState:
    return NetworkState({station.id: station}, current_minute, committed_plans=plans or [])


def test_timeline_uses_current_or_request_arrival_and_never_negative_wait() -> None:
    station = _station()
    state = _state(station, current_minute=10)
    request = _request(arrival_minute=20)

    assert decision_minute(state, request) == 20
    assert station_arrival_minute(state, request, 7) == 27

    candidate = find_best_candidate_for_station(state, request, station, 27)

    assert candidate is not None
    assert candidate.start_minute == 27
    assert candidate.start_minute - 27 == 0


def test_duration_uses_fixed_minimum_power_and_ceil_rounding() -> None:
    request = _request(energy_kwh=10.1, max_power_kw=50.0)
    charger = Charger("charger-001", ConnectorType.CCS2, 40.0)
    station = Station("station-001", 30.0, [charger])

    assert allocated_power_kw(request, station, charger) == 30.0
    assert charge_minutes(request, 60.0) == 11
    assert charge_minutes(_request(energy_kwh=10.0), 60.0) == 10


def test_duration_exact_decimal_boundary_does_not_round_up_from_float_noise() -> None:
    assert charge_minutes(_request(energy_kwh=1.1), 6.6) == 10


def test_duration_genuinely_fractional_value_still_rounds_up() -> None:
    assert charge_minutes(_request(energy_kwh=1.0), 7.0) == 9


def test_allocated_power_can_be_limited_by_request_charger_or_station() -> None:
    station = _station(site_cap_kw=40.0)
    charger = station.chargers[0]

    assert allocated_power_kw(_request(max_power_kw=30.0), station, charger) == 30.0
    assert allocated_power_kw(_request(max_power_kw=80.0), station, Charger("other", ConnectorType.CCS2, 35.0)) == 35.0
    assert allocated_power_kw(_request(max_power_kw=80.0), station, charger) == 40.0


def test_wait_and_deadline_boundaries_control_feasibility() -> None:
    station = _station()
    blocking_plan = AcceptedPlan("other", station.id, "charger-001", 10, 15, 20.0)
    state = _state(station, plans=[blocking_plan])

    below_wait = find_best_candidate_for_station(state, _request(max_wait_minutes=6), station, 10)
    exact_wait = find_best_candidate_for_station(state, _request(max_wait_minutes=5), station, 10)
    above_wait = find_best_candidate_for_station(state, _request(max_wait_minutes=4), station, 10)
    below_deadline = find_best_candidate_for_station(state, _request(deadline_minute=26), station, 10)
    exact_deadline = find_best_candidate_for_station(state, _request(deadline_minute=25), station, 10)
    after_deadline = find_best_candidate_for_station(state, _request(deadline_minute=24), station, 10)

    assert below_wait is not None
    assert exact_wait is not None
    assert above_wait is None
    assert below_deadline is not None
    assert exact_deadline is not None
    assert after_deadline is None


def test_candidate_start_set_is_sorted_deduplicated_and_ignores_stale_ends() -> None:
    station = _station()
    state = _state(
        station,
        plans=[
            AcceptedPlan("old", station.id, "charger-001", 0, 5, 20.0),
            AcceptedPlan("later-b", station.id, "charger-001", 10, 40, 20.0),
            AcceptedPlan("later-a", station.id, "charger-001", 10, 30, 20.0),
            AcceptedPlan("duplicate", station.id, "charger-001", 20, 40, 20.0),
        ],
    )

    assert candidate_start_minutes(state, station, 10) == (10, 30, 40)


def test_same_charger_overlap_and_site_cap_conflict_search_a_later_slot() -> None:
    station = _station(charger_specs=(("charger-a", 60.0), ("charger-b", 60.0)), site_cap_kw=80.0)
    same_charger_state = _state(
        station,
        plans=[AcceptedPlan("other", station.id, "charger-a", 0, 20, 20.0)],
    )
    site_conflict_state = _state(
        station,
        plans=[AcceptedPlan("other", station.id, "charger-b", 0, 20, 40.0)],
    )
    request = _request(max_power_kw=50.0)

    same_charger_candidate = find_best_candidate_for_station(same_charger_state, request, station, 0)
    site_conflict_candidate = find_best_candidate_for_station(site_conflict_state, request, station, 0)

    assert same_charger_candidate is not None
    assert same_charger_candidate.start_minute == 0
    assert same_charger_candidate.charger_id == "charger-b"
    assert site_conflict_candidate is not None
    assert site_conflict_candidate.start_minute == 20


def test_same_charger_overlap_pushes_the_only_charger_to_its_plan_end() -> None:
    station = _station()
    state = _state(
        station,
        plans=[AcceptedPlan("other", station.id, "charger-001", 0, 20, 20.0)],
    )

    candidate = find_best_candidate_for_station(state, _request(), station, 0)

    assert candidate is not None
    assert candidate.start_minute == 20


def test_half_open_adjacency_and_future_plan_end_are_usable_start_times() -> None:
    station = _station()
    adjacency_state = _state(
        station,
        plans=[AcceptedPlan("adjacent", station.id, "charger-001", 0, 10, 20.0)],
    )
    future_state = _state(
        station,
        plans=[AcceptedPlan("future", station.id, "charger-001", 40, 100, 20.0)],
    )

    adjacent_candidate = find_best_candidate_for_station(adjacency_state, _request(), station, 10)
    future_candidate = find_best_candidate_for_station(future_state, _request(energy_kwh=50.0), station, 0)

    assert adjacent_candidate is not None
    assert adjacent_candidate.start_minute == 10
    assert future_candidate is not None
    assert future_candidate.start_minute == 100


def test_station_candidate_choice_uses_end_start_and_charger_id() -> None:
    station = _station(charger_specs=(("charger-z", 30.0), ("charger-a", 30.0), ("charger-fast", 60.0)))
    state = _state(station)

    fastest = find_best_candidate_for_station(state, _request(), station, 0)
    tie_station = _station(charger_specs=(("charger-z", 60.0), ("charger-a", 60.0)))
    tied = find_best_candidate_for_station(_state(tie_station), _request(), tie_station, 0)

    assert fastest is not None
    assert fastest.charger_id == "charger-fast"
    assert tied is not None
    assert tied.charger_id == "charger-a"


def test_scheduling_is_read_only() -> None:
    station = _station()
    state = _state(station, plans=[AcceptedPlan("other", station.id, "charger-001", 0, 20, 20.0)])
    before = deepcopy(state)

    find_best_candidate_for_station(state, _request(), station, 0)

    assert state == before
