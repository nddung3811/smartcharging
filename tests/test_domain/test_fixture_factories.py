from dataclasses import replace

import pytest

from src.domain import ChargerFailureEvent, ScenarioConfig, ScenarioKind, TravelTimeMatrix
from tests.fixtures import (
    DEFAULT_CHARGERS_PER_STATION,
    DEFAULT_REQUEST_COUNT,
    DEFAULT_SEED,
    DEFAULT_STATION_COUNT,
    make_charger_failure_bundle,
    make_fixture_bundle,
    make_uneven_demand_bundle,
)


def test_travel_time_matrix_is_immutable_and_looks_up_minutes() -> None:
    matrix = TravelTimeMatrix({"origin-001": {"station-001": 12}})
    assert matrix.minutes_between("origin-001", "station-001") == 12
    with pytest.raises(TypeError):
        matrix.minutes_by_origin["origin-001"]["station-001"] = 13


def test_default_fixture_bundle_has_the_approved_scale() -> None:
    bundle = make_fixture_bundle()
    assert bundle.seed == DEFAULT_SEED
    assert len(bundle.stations) == DEFAULT_STATION_COUNT
    assert all(len(station.chargers) == DEFAULT_CHARGERS_PER_STATION for station in bundle.stations)
    assert len(bundle.workload) == DEFAULT_REQUEST_COUNT


def test_same_seed_and_scale_produce_the_same_materialized_workload() -> None:
    first = make_fixture_bundle(seed=7, station_count=4, chargers_per_station=1, request_count=8)
    second = make_fixture_bundle(seed=7, station_count=4, chargers_per_station=1, request_count=8)
    assert first.workload == second.workload
    assert first.scenario_config.travel_time_matrix == second.scenario_config.travel_time_matrix


def test_fixture_scale_is_configurable() -> None:
    bundle = make_fixture_bundle(station_count=2, chargers_per_station=3, request_count=4)
    assert len(bundle.stations) == 2
    assert all(len(station.chargers) == 3 for station in bundle.stations)
    assert len(bundle.workload) == 4


def test_uneven_and_failure_bundles_materialize_their_scenarios() -> None:
    uneven_bundle = make_uneven_demand_bundle()
    failure_bundle = make_charger_failure_bundle()
    assert uneven_bundle.scenario_config.kind is ScenarioKind.UNEVEN_DEMAND
    assert {request.origin_id for request in uneven_bundle.workload} == {"origin-001"}
    assert failure_bundle.scenario_config.kind is ScenarioKind.CHARGER_FAILURE
    assert len(failure_bundle.scenario_config.charger_failure_events) == 1


def test_non_failure_scenario_rejects_failure_events() -> None:
    event = ChargerFailureEvent("station-001", "charger-001-01", occurred_minute=30)
    bundle = make_fixture_bundle()
    with pytest.raises(ValueError, match="charger-failure"):
        type(bundle.scenario_config)(
            ScenarioKind.NORMAL_DEMAND,
            bundle.seed,
            bundle.stations,
            bundle.scenario_config.travel_time_matrix,
            bundle.workload,
            (event,),
        )


def test_scenario_config_rejects_duplicate_request_ids() -> None:
    bundle = make_fixture_bundle(request_count=1)

    with pytest.raises(ValueError, match="request ids"):
        ScenarioConfig(
            kind=ScenarioKind.NORMAL_DEMAND,
            seed=bundle.seed,
            stations=bundle.stations,
            travel_time_matrix=bundle.scenario_config.travel_time_matrix,
            workload=(bundle.workload[0], bundle.workload[0]),
        )


def test_scenario_config_requires_workload_origins_in_travel_time_matrix() -> None:
    bundle = make_fixture_bundle(request_count=1)
    missing_origin_request = replace(bundle.workload[0], origin_id="origin-missing")

    with pytest.raises(ValueError, match="workload origins"):
        ScenarioConfig(
            kind=ScenarioKind.NORMAL_DEMAND,
            seed=bundle.seed,
            stations=bundle.stations,
            travel_time_matrix=bundle.scenario_config.travel_time_matrix,
            workload=(missing_origin_request,),
        )


def test_scenario_config_requires_matrix_entries_for_every_station() -> None:
    bundle = make_fixture_bundle(station_count=2, request_count=1)
    incomplete_matrix = TravelTimeMatrix({"origin-001": {bundle.stations[0].id: 10}})

    with pytest.raises(ValueError, match="every station"):
        ScenarioConfig(
            kind=ScenarioKind.NORMAL_DEMAND,
            seed=bundle.seed,
            stations=bundle.stations,
            travel_time_matrix=incomplete_matrix,
            workload=(replace(bundle.workload[0], origin_id="origin-001"),),
        )


@pytest.mark.parametrize(
    ("event", "error_match"),
    [
        (ChargerFailureEvent("station-missing", "charger-001-01", occurred_minute=30), "station_id"),
        (ChargerFailureEvent("station-001", "charger-missing", occurred_minute=30), "charger_id"),
    ],
)
def test_charger_failure_scenario_requires_existing_event_references(
    event: ChargerFailureEvent, error_match: str
) -> None:
    bundle = make_fixture_bundle()

    with pytest.raises(ValueError, match=error_match):
        ScenarioConfig(
            kind=ScenarioKind.CHARGER_FAILURE,
            seed=bundle.seed,
            stations=bundle.stations,
            travel_time_matrix=bundle.scenario_config.travel_time_matrix,
            workload=bundle.workload,
            charger_failure_events=(event,),
        )


def test_charger_failure_scenario_requires_a_failure_event() -> None:
    bundle = make_fixture_bundle()

    with pytest.raises(ValueError, match="must contain"):
        ScenarioConfig(
            kind=ScenarioKind.CHARGER_FAILURE,
            seed=bundle.seed,
            stations=bundle.stations,
            travel_time_matrix=bundle.scenario_config.travel_time_matrix,
            workload=bundle.workload,
        )
