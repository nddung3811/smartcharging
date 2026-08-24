from copy import deepcopy
from dataclasses import FrozenInstanceError

import pytest

from src.verified_charging.domain import (
    AcceptedPlan,
    Charger,
    ChargerStatus,
    ConnectorType,
    EVRequest,
    NetworkState,
    Station,
    TravelTimeMatrix,
)
from src.verified_charging.recommendation import BaselinePolicy, RecommendationOption, recommend_top_k


def _request(*, deadline_minute: int = 300, max_wait_minutes: int = 100) -> EVRequest:
    return EVRequest("request-001", "origin-001", ConnectorType.CCS2, 10.0, 60.0, 0, deadline_minute, max_wait_minutes)


def _station(station_id: str, *, charger_status: ChargerStatus = ChargerStatus.AVAILABLE) -> Station:
    return Station(station_id, 120.0, [Charger(f"charger-{station_id}", ConnectorType.CCS2, 60.0, charger_status)])


def _state(
    stations: list[Station],
    *,
    current_minute: int = 0,
    plans: list[AcceptedPlan] | None = None,
    queued_requests: list[EVRequest] | None = None,
) -> NetworkState:
    return NetworkState(
        {station.id: station for station in stations},
        current_minute,
        queued_requests=queued_requests or [],
        committed_plans=plans or [],
    )


def _travel_times(stations: list[Station], minutes: dict[str, int]) -> TravelTimeMatrix:
    return TravelTimeMatrix({"origin-001": {station.id: minutes[station.id] for station in stations}})


def test_nearest_station_ranks_by_travel_then_station_id_and_sets_reason() -> None:
    station_b = _station("station-b")
    station_a = _station("station-a")
    state = _state([station_b, station_a])
    travel_times = _travel_times([station_b, station_a], {"station-a": 5, "station-b": 5})

    options = recommend_top_k(state, _request(), travel_times, BaselinePolicy.NEAREST_STATION, 2)

    assert [option.recommendation.station_id for option in options] == ["station-a", "station-b"]
    assert [option.recommendation.rank for option in options] == [1, 2]
    assert all(option.recommendation.reason_codes == ("TRAVEL_TIME",) for option in options)


def test_all_baselines_evaluate_the_exact_same_network_state_read_only() -> None:
    station_a = _station("station-a")
    station_b = _station("station-b")
    state = _state([station_b, station_a])
    request = _request()
    travel_times = TravelTimeMatrix({"origin-001": {"station-a": 5, "station-b": 10}})
    before = deepcopy(state)

    results = tuple(
        recommend_top_k(state, request, travel_times, policy, 2)
        for policy in (
            BaselinePolicy.NEAREST_STATION,
            BaselinePolicy.LEAST_LOADED,
            BaselinePolicy.EARLIEST_COMPLETION,
        )
    )

    assert all(options for options in results)
    assert all(option.recommendation.is_feasible for options in results for option in options)
    assert state == before


def test_least_loaded_counts_only_unexpired_committed_station_plans() -> None:
    station_a = _station("station-a")
    station_b = _station("station-b")
    queued = EVRequest("queued", "origin-001", ConnectorType.CCS2, 10.0, 60.0, 0, 300, 100)
    state = _state(
        [station_b, station_a],
        current_minute=10,
        queued_requests=[queued],
        plans=[
            AcceptedPlan("expired", station_a.id, "charger-station-a", 0, 10, 20.0),
            AcceptedPlan("future", station_a.id, "charger-station-a", 20, 30, 20.0),
            AcceptedPlan("ongoing", station_b.id, "charger-station-b", 5, 15, 20.0),
            AcceptedPlan("future-b", station_b.id, "charger-station-b", 20, 30, 20.0),
        ],
    )
    travel_times = _travel_times([station_a, station_b], {"station-a": 5, "station-b": 5})

    options = recommend_top_k(state, _request(), travel_times, BaselinePolicy.LEAST_LOADED, 2)

    assert [option.recommendation.station_id for option in options] == ["station-a", "station-b"]
    assert all(option.recommendation.reason_codes == ("CURRENT_LOAD",) for option in options)


def test_earliest_completion_ranks_by_absolute_finish_then_station_id() -> None:
    station_b = _station("station-b")
    station_a = _station("station-a")
    state = _state([station_b, station_a])
    travel_times = _travel_times([station_b, station_a], {"station-a": 10, "station-b": 10})

    options = recommend_top_k(state, _request(), travel_times, BaselinePolicy.EARLIEST_COMPLETION, 2)

    assert [option.recommendation.station_id for option in options] == ["station-a", "station-b"]
    assert all(option.recommendation.reason_codes == ("ESTIMATED_COMPLETION",) for option in options)


def test_top_k_returns_only_feasible_options_and_uses_one_based_ranks() -> None:
    station_a = _station("station-a")
    station_b = _station("station-b")
    station_c = _station("station-c", charger_status=ChargerStatus.FAULTED)
    state = _state([station_c, station_b, station_a])
    travel_times = _travel_times(
        [station_a, station_b, station_c],
        {"station-a": 1, "station-b": 2, "station-c": 3},
    )

    top_one = recommend_top_k(state, _request(), travel_times, BaselinePolicy.NEAREST_STATION, 1)
    all_feasible = recommend_top_k(state, _request(), travel_times, BaselinePolicy.NEAREST_STATION, 5)

    assert [option.recommendation.station_id for option in top_one] == ["station-a"]
    assert [option.recommendation.station_id for option in all_feasible] == ["station-a", "station-b"]
    assert [option.recommendation.rank for option in all_feasible] == [1, 2]


def test_zero_feasible_options_returns_an_immutable_empty_tuple() -> None:
    station = _station("station-a", charger_status=ChargerStatus.FAULTED)
    state = _state([station])
    travel_times = _travel_times([station], {station.id: 5})

    options = recommend_top_k(state, _request(), travel_times, BaselinePolicy.NEAREST_STATION, 1)

    assert options == ()
    assert isinstance(options, tuple)


def test_recommendation_option_is_immutable_and_matches_its_exact_candidate() -> None:
    station = _station("station-a")
    state = _state([station])
    travel_times = _travel_times([station], {station.id: 5})

    option = recommend_top_k(state, _request(), travel_times, BaselinePolicy.NEAREST_STATION, 1)[0]

    assert isinstance(option, RecommendationOption)
    assert option.recommendation.request_id == option.candidate_plan.request_id
    assert option.recommendation.station_id == option.candidate_plan.station_id
    assert option.recommendation.estimated_charge_minutes == (
        option.candidate_plan.end_minute - option.candidate_plan.start_minute
    )
    assert option.recommendation.estimated_wait_minutes == option.candidate_plan.start_minute - 5
    assert option.recommendation.estimated_finish_minute == option.candidate_plan.end_minute
    with pytest.raises(FrozenInstanceError):
        option.candidate_plan = option.candidate_plan  # type: ignore[misc]


def test_recommendation_generation_is_read_only() -> None:
    station = _station("station-a")
    state = _state([station], plans=[AcceptedPlan("other", station.id, "charger-station-a", 0, 20, 20.0)])
    before = deepcopy(state)

    recommend_top_k(state, _request(), _travel_times([station], {station.id: 5}), BaselinePolicy.NEAREST_STATION, 1)

    assert state == before


def test_public_api_keeps_an_exact_duration_candidate_feasible_at_its_deadline() -> None:
    charger = Charger("charger-station-a", ConnectorType.CCS2, 6.6)
    station = Station("station-a", 6.6, [charger])
    state = _state([station])
    request = EVRequest("request-001", "origin-001", ConnectorType.CCS2, 1.1, 6.6, 0, 10, 0)
    travel_times = _travel_times([station], {station.id: 0})

    options = recommend_top_k(state, request, travel_times, BaselinePolicy.NEAREST_STATION, 1)

    assert len(options) == 1
    option = options[0]
    assert option.candidate_plan.start_minute == 0
    assert option.candidate_plan.end_minute == 10
    assert option.recommendation.estimated_charge_minutes == 10
    assert option.recommendation.estimated_finish_minute == 10


@pytest.mark.parametrize("k", [0, -1])
def test_invalid_k_raises_value_error_without_mutating_state(k: int) -> None:
    station = _station("station-a")
    state = _state([station])
    before = deepcopy(state)

    with pytest.raises(ValueError, match="k must be positive"):
        recommend_top_k(state, _request(), _travel_times([station], {station.id: 5}), BaselinePolicy.NEAREST_STATION, k)

    assert state == before


def test_missing_travel_data_raises_value_error_not_key_error_without_mutation() -> None:
    station_a = _station("station-a")
    station_b = _station("station-b")
    state = _state([station_a, station_b])
    before = deepcopy(state)
    missing_origin = TravelTimeMatrix({"other-origin": {station_a.id: 5, station_b.id: 5}})
    missing_station = TravelTimeMatrix({"origin-001": {station_a.id: 5}})

    with pytest.raises(ValueError, match="request origin"):
        recommend_top_k(state, _request(), missing_origin, BaselinePolicy.NEAREST_STATION, 1)
    with pytest.raises(ValueError, match="every station"):
        recommend_top_k(state, _request(), missing_station, BaselinePolicy.NEAREST_STATION, 1)

    assert state == before


def test_recommendations_are_repeatable_and_independent_of_station_insertion_order() -> None:
    station_a = _station("station-a")
    station_b = _station("station-b")
    travel_times = _travel_times([station_a, station_b], {"station-a": 5, "station-b": 5})
    first_state = _state([station_b, station_a])
    second_state = _state([station_a, station_b])

    first = recommend_top_k(first_state, _request(), travel_times, BaselinePolicy.NEAREST_STATION, 2)
    repeated = recommend_top_k(first_state, _request(), travel_times, BaselinePolicy.NEAREST_STATION, 2)
    second = recommend_top_k(second_state, _request(), travel_times, BaselinePolicy.NEAREST_STATION, 2)

    assert first == repeated == second
