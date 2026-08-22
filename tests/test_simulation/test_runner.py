import pytest

from src.domain import (
    Charger,
    ChargerFailureEvent,
    ChargerRecoveryEvent,
    ConnectorType,
    ConstraintViolation,
    ConstraintViolationCode,
    EVRequest,
    ScenarioConfig,
    ScenarioKind,
    Station,
    TravelTimeMatrix,
    ValidationResult,
)
from src.recommendation import BaselinePolicy
from src.simulation import (
    CommitCandidateResult,
    TransitionFailureCode,
    TransitionResult,
    run_all_baselines,
    run_scenario,
)
from tests.fixtures.scenarios import make_charger_failure_bundle, make_normal_demand_bundle, make_uneven_demand_bundle


def _request(request_id: str = "request-001", *, arrival: int = 0) -> EVRequest:
    return EVRequest(request_id, "origin-001", ConnectorType.CCS2, 10.0, 50.0, arrival, 100, 50)


def _config(
    *, workload: tuple[EVRequest, ...] | None = None, failures: tuple[ChargerFailureEvent, ...] = ()
) -> ScenarioConfig:
    station_a = Station("station-a", 50.0, [Charger("charger-a", ConnectorType.CCS2, 50.0)])
    station_b = Station("station-b", 50.0, [Charger("charger-b", ConnectorType.CCS2, 50.0)])
    return ScenarioConfig(
        kind=ScenarioKind.CHARGER_FAILURE if failures else ScenarioKind.NORMAL_DEMAND,
        seed=7,
        stations=(station_a, station_b),
        travel_time_matrix=TravelTimeMatrix(
            {
                "origin-001": {"station-a": 0, "station-b": 5},
                "station-a": {"station-a": 0, "station-b": 0},
                "station-b": {"station-a": 0, "station-b": 0},
            }
        ),
        workload=workload if workload is not None else (_request(),),
        charger_failure_events=failures,
    )


def _failed_commit() -> CommitCandidateResult:
    violation = ConstraintViolation(ConstraintViolationCode.CONNECTOR_MISMATCH, "charger-a")
    return CommitCandidateResult(
        TransitionResult.failure(TransitionFailureCode.VALIDATION_FAILED),
        ValidationResult(False, (violation,)),
        None,
    )


def test_initial_accept_reject_and_empty_recommendation_are_distinct(monkeypatch: pytest.MonkeyPatch) -> None:
    config = _config()

    accepted = run_scenario(config, BaselinePolicy.NEAREST_STATION, 1, 1.0)
    rejected = run_scenario(config, BaselinePolicy.NEAREST_STATION, 1, 0.0)
    monkeypatch.setattr("src.simulation.runner.recommend_top_k", lambda *args: ())
    unserved = run_scenario(config, BaselinePolicy.NEAREST_STATION, 1, 1.0)

    assert accepted.outcomes[0].final_status == "SERVED"
    assert len(accepted.outcomes[0].plan_history) == 1
    assert rejected.outcomes[0].final_status == "REJECTED"
    assert rejected.outcomes[0].plan_history == ()
    assert unserved.outcomes[0].final_status == "UNSERVED"


def test_every_initial_request_consumes_one_rng_draw_even_when_no_option(monkeypatch: pytest.MonkeyPatch) -> None:
    draws: list[float] = []

    class RecordingRandom:
        def __init__(self, seed: int) -> None:
            assert seed == 7

        def random(self) -> float:
            draws.append(0.5)
            return 0.5

    requests = (_request("request-b"), _request("request-a"))
    monkeypatch.setattr("src.simulation.runner.Random", RecordingRandom)
    monkeypatch.setattr("src.simulation.runner.recommend_top_k", lambda *args: ())

    result = run_scenario(_config(workload=requests), BaselinePolicy.NEAREST_STATION, 1, 1.0)

    assert draws == [0.5, 0.5]
    assert [outcome.request_id for outcome in result.outcomes] == ["request-a", "request-b"]


def test_initial_commit_failure_after_exact_option_is_runtime_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("src.simulation.runner.commit_candidate", lambda *args: _failed_commit())

    with pytest.raises(RuntimeError, match="feasible recommendation"):
        run_scenario(_config(), BaselinePolicy.NEAREST_STATION, 1, 1.0)


def test_runner_commits_the_exact_recommended_candidate(monkeypatch: pytest.MonkeyPatch) -> None:
    from src.simulation.runner import commit_candidate as real_commit_candidate
    from src.simulation.runner import recommend_top_k as real_recommend_top_k

    recommended_candidates = []
    committed_candidates = []

    def record_recommendation(*args: object) -> tuple[object, ...]:
        options = real_recommend_top_k(*args)
        recommended_candidates.append(options[0].candidate_plan)
        return options

    def record_commit(*args: object) -> CommitCandidateResult:
        committed_candidates.append(args[1])
        return real_commit_candidate(*args)

    monkeypatch.setattr("src.simulation.runner.recommend_top_k", record_recommendation)
    monkeypatch.setattr("src.simulation.runner.commit_candidate", record_commit)

    run_scenario(_config(), BaselinePolicy.NEAREST_STATION, 1, 1.0)

    assert committed_candidates == recommended_candidates


def test_recovery_preserves_superseded_history_and_auto_accepts_without_rng(monkeypatch: pytest.MonkeyPatch) -> None:
    config = _config(failures=(ChargerFailureEvent("station-a", "charger-a", 1),))
    draws: list[float] = []

    class RecordingRandom:
        def __init__(self, seed: int) -> None:
            assert seed == 7

        def random(self) -> float:
            draws.append(0.0)
            return 0.0

    monkeypatch.setattr("src.simulation.runner.Random", RecordingRandom)
    result = run_scenario(config, BaselinePolicy.NEAREST_STATION, 1, 1.0)

    outcome = result.outcomes[0]
    assert outcome.final_status == "SERVED"
    assert outcome.replan_count == 1
    assert len(outcome.plan_history) == 2
    assert outcome.plan_history[0].station_id == "station-a"
    assert outcome.plan_history[1].station_id == "station-b"
    assert outcome.total_wait_minutes == 0
    assert result.metrics.hard_constraint_violations == 0
    assert draws == [0.0]


def test_fault_replan_uses_only_the_energy_remaining_after_delivered_power(monkeypatch: pytest.MonkeyPatch) -> None:
    config = _config(failures=(ChargerFailureEvent("station-a", "charger-a", 6),))
    from src.simulation.runner import recommend_top_k as real_recommend_top_k

    recovery_demands: list[float] = []

    def record_recovery_demand(state: object, request: EVRequest, *args: object) -> tuple[object, ...]:
        if request.origin_id == "station-a":
            recovery_demands.append(request.required_energy_kwh)
        return real_recommend_top_k(state, request, *args)

    monkeypatch.setattr("src.simulation.runner.recommend_top_k", record_recovery_demand)

    result = run_scenario(config, BaselinePolicy.NEAREST_STATION, 1, 1.0)

    assert result.outcomes[0].final_status == "SERVED"
    assert recovery_demands == [pytest.approx(5.0)]


def test_recovery_commit_failure_after_exact_option_is_runtime_error(monkeypatch: pytest.MonkeyPatch) -> None:
    config = _config(failures=(ChargerFailureEvent("station-a", "charger-a", 1),))
    from src.simulation.runner import commit_candidate as real_commit_candidate

    calls = 0

    def fail_replacement(*args: object) -> CommitCandidateResult:
        nonlocal calls
        calls += 1
        return real_commit_candidate(*args) if calls == 1 else _failed_commit()

    monkeypatch.setattr("src.simulation.runner.commit_candidate", fail_replacement)

    with pytest.raises(RuntimeError, match="feasible recommendation"):
        run_scenario(config, BaselinePolicy.NEAREST_STATION, 1, 1.0)


def test_empty_recovery_recommendation_is_an_unserved_business_outcome(monkeypatch: pytest.MonkeyPatch) -> None:
    config = _config(failures=(ChargerFailureEvent("station-a", "charger-a", 1),))
    from src.simulation.runner import recommend_top_k as real_recommend_top_k

    calls = 0

    def empty_recovery(*args: object) -> tuple[object, ...]:
        nonlocal calls
        calls += 1
        return real_recommend_top_k(*args) if calls == 1 else ()

    monkeypatch.setattr("src.simulation.runner.recommend_top_k", empty_recovery)

    result = run_scenario(config, BaselinePolicy.NEAREST_STATION, 1, 1.0)

    assert result.outcomes[0].final_status == "UNSERVED"
    assert len(result.outcomes[0].plan_history) == 1


def test_failure_precedes_arrival_at_the_same_minute() -> None:
    config = _config(failures=(ChargerFailureEvent("station-a", "charger-a", 0),))

    result = run_scenario(config, BaselinePolicy.NEAREST_STATION, 1, 1.0)

    assert result.outcomes[0].final_status == "SERVED"
    assert result.outcomes[0].plan_history[0].station_id == "station-b"


def test_recovery_restores_the_same_charger_for_later_arrivals() -> None:
    original = _config(
        workload=(_request(arrival=2),),
        failures=(ChargerFailureEvent("station-a", "charger-a", 0),),
    )
    config = ScenarioConfig(
        kind=original.kind,
        seed=original.seed,
        stations=original.stations,
        travel_time_matrix=original.travel_time_matrix,
        workload=original.workload,
        charger_failure_events=original.charger_failure_events,
        charger_recovery_events=(ChargerRecoveryEvent("station-a", "charger-a", 1),),
    )

    result = run_scenario(config, BaselinePolicy.NEAREST_STATION, 1, 1.0)

    assert result.outcomes[0].final_status == "SERVED"
    assert result.outcomes[0].plan_history[0].station_id == "station-a"


def test_same_minute_failures_are_fully_recovered_in_canonical_sequence(monkeypatch: pytest.MonkeyPatch) -> None:
    station = Station(
        "station-a",
        100.0,
        [Charger("charger-b", ConnectorType.CCS2, 50.0), Charger("charger-a", ConnectorType.CCS2, 50.0)],
    )
    config = ScenarioConfig(
        kind=ScenarioKind.CHARGER_FAILURE,
        seed=7,
        stations=(station,),
        travel_time_matrix=TravelTimeMatrix({"station-a": {"station-a": 0}}),
        workload=(),
        charger_failure_events=(
            ChargerFailureEvent("station-a", "charger-b", 0),
            ChargerFailureEvent("station-a", "charger-a", 0),
        ),
    )
    trace: list[str] = []

    def record_failure(state: object, event: ChargerFailureEvent) -> TransitionResult:
        trace.append(f"failure:{event.charger_id}")
        return TransitionResult.success(affected_request_ids=(event.charger_id,))

    def record_recovery(*args: object) -> None:
        trace.append(f"recovery:{args[3]}")

    monkeypatch.setattr("src.simulation.runner.apply_charger_failure", record_failure)
    monkeypatch.setattr("src.simulation.runner._recover_request", record_recovery)

    run_scenario(config, BaselinePolicy.NEAREST_STATION, 1, 1.0)

    assert trace == [
        "failure:charger-a",
        "recovery:charger-a",
        "failure:charger-b",
        "recovery:charger-b",
    ]


def test_preflight_is_complete_and_does_not_mutate_config() -> None:
    config = _config(failures=(ChargerFailureEvent("station-a", "charger-a", 1),))
    broken = ScenarioConfig(
        kind=config.kind,
        seed=config.seed,
        stations=config.stations,
        travel_time_matrix=TravelTimeMatrix({"origin-001": {"station-a": 0, "station-b": 5}}),
        workload=config.workload,
        charger_failure_events=config.charger_failure_events,
    )
    before_routes = broken.travel_time_matrix.minutes_by_origin
    before_statuses = tuple(charger.status for station in broken.stations for charger in station.chargers)

    with pytest.raises(ValueError, match="route coverage"):
        run_scenario(broken, BaselinePolicy.NEAREST_STATION, 1, 1.0)

    assert broken.travel_time_matrix.minutes_by_origin == before_routes
    assert tuple(charger.status for station in broken.stations for charger in station.chargers) == before_statuses


def test_run_all_baselines_isolated_and_uses_canonical_order() -> None:
    config = _config(failures=(ChargerFailureEvent("station-a", "charger-a", 1),))
    before_statuses = tuple(charger.status for station in config.stations for charger in station.chargers)

    results = run_all_baselines(config, 1, 1.0)

    assert [result.policy for result in results] == [
        BaselinePolicy.NEAREST_STATION,
        BaselinePolicy.LEAST_LOADED,
        BaselinePolicy.EARLIEST_COMPLETION,
    ]
    assert tuple(charger.status for station in config.stations for charger in station.chargers) == before_statuses
    assert config.stations[0].chargers[0].status == "AVAILABLE"


@pytest.mark.parametrize(
    "bundle_factory",
    [make_normal_demand_bundle, make_uneven_demand_bundle, make_charger_failure_bundle],
)
def test_all_scenario_fixtures_run_all_policies_deterministically(bundle_factory: object) -> None:
    bundle = bundle_factory()

    first = run_all_baselines(bundle.scenario_config, 2, 1.0)
    repeated = run_all_baselines(bundle.scenario_config, 2, 1.0)

    assert bundle.seed == 42
    assert bundle.scenario_config.workload
    assert first == repeated
    assert len(first) == 3
    for result in first:
        assert any(outcome.final_status == "SERVED" for outcome in result.outcomes)
        assert any(outcome.plan_history for outcome in result.outcomes)
        assert result.metrics.hard_constraint_violations == 0
