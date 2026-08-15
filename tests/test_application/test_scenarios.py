import pytest

from src.application.errors import ApplicationInputError, ApplicationInvariantError
from src.application.scenario_inputs import (
    ChargerFailureEventInput,
    ChargerInput,
    EVRequestInput,
    ScenarioCompareInput,
    ScenarioInput,
    ScenarioRunInput,
    StationInput,
)
from src.application.scenarios import run_all_baselines_from_input, run_scenario_from_input
from src.recommendation import BaselinePolicy


def _scenario_input(
    *, kind: str = "NORMAL_DEMAND", failures: tuple[ChargerFailureEventInput, ...] = ()
) -> ScenarioInput:
    stations = (
        StationInput("station-a", 50.0, (ChargerInput("charger-a", "CCS2", 50.0, "AVAILABLE"),)),
        StationInput("station-b", 50.0, (ChargerInput("charger-b", "CCS2", 50.0, "AVAILABLE"),)),
    )
    travel_times = {
        "origin-a": {"station-a": 0, "station-b": 5},
        "station-a": {"station-a": 0, "station-b": 0},
        "station-b": {"station-a": 0, "station-b": 0},
    }
    return ScenarioInput(
        kind=kind,
        seed=42,
        stations=stations,
        travel_times=travel_times,
        workload=(EVRequestInput("request-a", "origin-a", "CCS2", 10.0, 50.0, 0, 60, 30),),
        charger_failure_events=failures,
    )


def test_run_scenario_constructs_m1_inputs_and_returns_immutable_result() -> None:
    result = run_scenario_from_input(ScenarioRunInput(_scenario_input(), BaselinePolicy.NEAREST_STATION.value, 1, 1.0))

    assert result.policy is BaselinePolicy.NEAREST_STATION
    assert result.outcomes[0].request_id == "request-a"
    assert result.outcomes[0].plan_history[0].station_id == "station-a"


def test_compare_runs_all_m1_baselines_in_canonical_order() -> None:
    results = run_all_baselines_from_input(ScenarioCompareInput(_scenario_input(), 1, 1.0))

    assert [result.policy for result in results] == [
        BaselinePolicy.NEAREST_STATION,
        BaselinePolicy.LEAST_LOADED,
        BaselinePolicy.EARLIEST_COMPLETION,
    ]


def test_construction_value_error_is_normalized_as_application_input_error() -> None:
    invalid = ScenarioInput(
        kind="NORMAL_DEMAND",
        seed=1,
        stations=(),
        travel_times={"origin-a": {"station-a": 0}},
        workload=(),
        charger_failure_events=(),
    )

    with pytest.raises(ApplicationInputError):
        run_scenario_from_input(ScenarioRunInput(invalid, BaselinePolicy.NEAREST_STATION.value, 1, 1.0))


def test_runner_value_error_is_normalized_as_application_input_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("src.application.scenarios.run_scenario", lambda *_: (_ for _ in ()).throw(ValueError()))

    with pytest.raises(ApplicationInputError):
        run_scenario_from_input(ScenarioRunInput(_scenario_input(), BaselinePolicy.NEAREST_STATION.value, 1, 1.0))


def test_runner_runtime_error_is_normalized_as_application_invariant_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("src.application.scenarios.run_scenario", lambda *_: (_ for _ in ()).throw(RuntimeError()))

    with pytest.raises(ApplicationInvariantError):
        run_scenario_from_input(ScenarioRunInput(_scenario_input(), BaselinePolicy.NEAREST_STATION.value, 1, 1.0))


def test_unexpected_runner_exception_is_not_reclassified(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("src.application.scenarios.run_scenario", lambda *_: (_ for _ in ()).throw(LookupError()))

    with pytest.raises(LookupError):
        run_scenario_from_input(ScenarioRunInput(_scenario_input(), BaselinePolicy.NEAREST_STATION.value, 1, 1.0))
