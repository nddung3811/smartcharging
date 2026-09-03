from __future__ import annotations

import cvxpy as cp
import pytest

import src.verified_charging.optimization.station_optimizer as optimizer_module
from src.verified_charging.domain.charging import Charger, ChargerStatus, ConnectorType, Station
from src.verified_charging.optimization import (
    CandidateRequest,
    FlexibleSession,
    OptimizationStatus,
    SessionPhase,
    StationOptimizationInput,
    optimize_station,
)
from src.verified_charging.optimization.time_grid import canonical_breakpoints
from src.verified_charging.optimization.verification import verify_publishable_result


def _station(*, faulted: bool = False) -> Station:
    return Station(
        "station-a",
        100.0,
        [
            Charger("c1", ConnectorType.CCS2, 60.0, ChargerStatus.FAULTED if faulted else ChargerStatus.AVAILABLE),
            Charger("c2", ConnectorType.CCS2, 60.0),
        ],
    )


def _candidate(energy: float = 10.0) -> CandidateRequest:
    return CandidateRequest("candidate", "station-a", ConnectorType.CCS2, 0, 60, energy, 60.0)


def test_canonical_grid_preserves_partial_boundaries() -> None:
    session = FlexibleSession(
        "existing", "station-a", ConnectorType.CCS2, 7, 53, None, 1.0, 60.0, SessionPhase.WAITING, None
    )
    input_value = StationOptimizationInput(0, 60, 15, _station(), (session,), _candidate())
    assert canonical_breakpoints(input_value) == (0, 7, 15, 30, 45, 53, 60)


def test_candidate_is_served_with_normalized_canonical_slices() -> None:
    result = optimize_station(StationOptimizationInput(0, 60, 15, _station(), (), _candidate()))
    assert result.status is OptimizationStatus.OPTIMAL
    assert result.candidate_served is True
    assert result.candidate_completion_minute == 15
    assert result.verification_status.value == "PASS"
    assert sum(
        item.allocated_power_kw * (item.end_minute - item.start_minute) / 60 for item in result.charging_slices
    ) == pytest.approx(10.0)


def test_type_2_demo_capability_is_verified_without_ccs2_mapping() -> None:
    station = Station(
        "demo-ac",
        22.0,
        [Charger("ac-1", ConnectorType.TYPE_2, 11.0)],
    )
    candidate = CandidateRequest(
        "candidate-ac",
        "demo-ac",
        ConnectorType.TYPE_2,
        0,
        60,
        5.0,
        11.0,
    )

    result = optimize_station(StationOptimizationInput(0, 60, 15, station, (), candidate))

    assert result.status is OptimizationStatus.OPTIMAL
    assert result.candidate_served is True
    assert result.verification_status.value == "PASS"
    assert station.chargers[0].connector_type is ConnectorType.TYPE_2


def test_protected_sessions_share_site_cap() -> None:
    sessions = (
        FlexibleSession("a", "station-a", ConnectorType.CCS2, 0, 60, None, 50.0, 60.0, SessionPhase.WAITING, None),
        FlexibleSession("b", "station-a", ConnectorType.CCS2, 0, 60, None, 50.0, 60.0, SessionPhase.WAITING, None),
    )
    result = optimize_station(StationOptimizationInput(0, 60, 15, _station(), sessions))
    assert result.status is OptimizationStatus.OPTIMAL
    for start, end in {(item.start_minute, item.end_minute) for item in result.charging_slices}:
        assert (
            sum(
                item.allocated_power_kw
                for item in result.charging_slices
                if (item.start_minute, item.end_minute) == (start, end)
            )
            <= 100.0 + 1e-6
        )


def test_faulted_connected_charging_is_infeasible() -> None:
    session = FlexibleSession(
        "existing", "station-a", ConnectorType.CCS2, 0, 60, None, 1.0, 60.0, SessionPhase.CONNECTED_CHARGING, "c1"
    )
    result = optimize_station(StationOptimizationInput(0, 60, 15, _station(faulted=True), (session,)))
    assert result.status is OptimizationStatus.INFEASIBLE
    assert result.charging_slices == ()


def test_connected_complete_on_faulted_charger_remains_valid_and_occupies() -> None:
    session = FlexibleSession(
        "complete", "station-a", ConnectorType.CCS2, 0, 60, None, 0.0, 60.0, SessionPhase.CONNECTED_COMPLETE, "c1"
    )
    result = optimize_station(StationOptimizationInput(0, 60, 15, _station(faulted=True), (session,)))
    assert result.status is OptimizationStatus.OPTIMAL
    assert result.assignments[0].charger_id == "c1"
    assert result.charging_slices == ()


def test_candidate_not_servable_is_proven_without_protected_infeasibility() -> None:
    result = optimize_station(StationOptimizationInput(0, 60, 15, _station(), (), _candidate(100.0)))
    assert result.status is OptimizationStatus.OPTIMAL
    assert result.candidate_served is False
    assert result.solver_metadata.highest_proven_stage is not None
    assert result.solver_metadata.highest_proven_stage.value in {"CANDIDATE_SERVICE", "CANONICAL_SOLUTION"}


def test_duplicate_connected_occupancy_is_rejected() -> None:
    sessions = (
        FlexibleSession(
            "a", "station-a", ConnectorType.CCS2, 0, 60, None, 1.0, 60.0, SessionPhase.CONNECTED_CHARGING, "c1"
        ),
        FlexibleSession(
            "b", "station-a", ConnectorType.CCS2, 0, 60, None, 1.0, 60.0, SessionPhase.CONNECTED_CHARGING, "c1"
        ),
    )
    with pytest.raises(ValueError, match="no two connected"):
        StationOptimizationInput(0, 60, 15, _station(), sessions)


def test_input_is_not_mutated_and_repeated_result_is_deterministic() -> None:
    station = _station()
    input_value = StationOptimizationInput(0, 60, 15, station, (), _candidate())
    first = optimize_station(input_value)
    second = optimize_station(input_value)
    assert first == second
    assert station.chargers[0].status is ChargerStatus.AVAILABLE


def test_canonical_assignment_prefers_stable_lowest_charger_id() -> None:
    result = optimize_station(StationOptimizationInput(0, 60, 15, _station(), (), _candidate()))
    assert result.status is OptimizationStatus.OPTIMAL
    assert result.assignments[0].charger_id == "c1"
    assert result.solver_metadata.highest_proven_stage.value == "CANONICAL_SOLUTION"


def test_verifier_rejects_corrupt_noncanonical_and_site_cap_output() -> None:
    input_value = StationOptimizationInput(0, 60, 15, _station(), (), _candidate())
    result = optimize_station(input_value)
    assignment = result.assignments[0]
    corrupt = result.charging_slices[0]
    bad_boundary = corrupt.__class__(
        corrupt.request_id, corrupt.station_id, corrupt.charger_id, 1, corrupt.end_minute, corrupt.allocated_power_kw
    )
    passed, _ = verify_publishable_result(input_value, (assignment,), (bad_boundary,), candidate_served=True)
    assert passed is False


def test_time_limit_before_candidate_service_proof_publishes_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    class _Limited:
        status = cp.USER_LIMIT
        value = None

    monkeypatch.setattr(optimizer_module, "_run", lambda *_args, **_kwargs: _Limited())
    result = optimize_station(StationOptimizationInput(0, 60, 15, _station(), (), _candidate()))
    assert result.status is OptimizationStatus.TIME_LIMIT
    assert result.candidate_served is False
    assert result.candidate_completion_minute is None
    assert result.assignments == result.charging_slices == ()
    assert result.verification_status.value == "NOT_RUN"
    assert result.solver_metadata.highest_proven_stage is None


def test_backend_solver_exception_is_a_safe_empty_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def raise_solver_error(*_args: object, **_kwargs: object) -> object:
        raise cp.SolverError("private backend failure")

    monkeypatch.setattr(optimizer_module, "_run", raise_solver_error)
    result = optimize_station(StationOptimizationInput(0, 60, 15, _station(), (), _candidate()))
    assert result.status is OptimizationStatus.ERROR
    assert result.assignments == result.charging_slices == ()
    assert result.verification_status.value == "NOT_RUN"


@pytest.mark.parametrize(
    "mutator",
    [
        lambda item: item.__class__(
            item.request_id, item.station_id, item.charger_id, item.start_minute, item.end_minute, 101.0
        ),
        lambda item: item.__class__(
            item.request_id, item.station_id, item.charger_id, item.start_minute, item.end_minute, 61.0
        ),
        lambda item: item.__class__(
            item.request_id, item.station_id, item.charger_id, item.start_minute, item.end_minute, 0.0
        ),
    ],
)
def test_verifier_rejects_corrupt_power_profiles(mutator: object) -> None:
    input_value = StationOptimizationInput(0, 60, 15, _station(), (), _candidate())
    result = optimize_station(input_value)
    corrupt = mutator(result.charging_slices[0])  # type: ignore[operator]
    passed, _ = verify_publishable_result(input_value, result.assignments, (corrupt,), candidate_served=True)
    assert passed is False


@pytest.mark.parametrize("power", [float("nan"), float("inf"), float("-inf"), True])
def test_verifier_rejects_non_finite_slice_power(power: float) -> None:
    input_value = StationOptimizationInput(0, 60, 15, _station(), (), _candidate())
    result = optimize_station(input_value)
    original = result.charging_slices[0]
    corrupt = original.__class__(
        original.request_id,
        original.station_id,
        original.charger_id,
        original.start_minute,
        original.end_minute,
        power,
    )
    passed, reason = verify_publishable_result(
        input_value,
        result.assignments,
        (corrupt,),
        candidate_served=True,
    )
    assert passed is False
    assert reason == "charging slice power must be positive"


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf"), True])
def test_optimizer_contract_rejects_non_finite_demand(value: float) -> None:
    with pytest.raises(ValueError, match="candidate energy"):
        StationOptimizationInput(0, 60, 15, _station(), (), _candidate(value))
    session = FlexibleSession(
        "existing",
        "station-a",
        ConnectorType.CCS2,
        0,
        60,
        None,
        value,
        60.0,
        SessionPhase.WAITING,
        None,
    )
    with pytest.raises(ValueError, match="remaining_energy_kwh"):
        StationOptimizationInput(0, 60, 15, _station(), (session,))


def test_connected_complete_blocks_waiting_session_through_horizon() -> None:
    station = Station("station-a", 100.0, [Charger("c1", ConnectorType.CCS2, 60.0)])
    complete = FlexibleSession(
        "complete", "station-a", ConnectorType.CCS2, 0, 60, None, 0.0, 60.0, SessionPhase.CONNECTED_COMPLETE, "c1"
    )
    waiting = FlexibleSession(
        "waiting", "station-a", ConnectorType.CCS2, 15, 60, None, 1.0, 60.0, SessionPhase.WAITING, None
    )
    result = optimize_station(StationOptimizationInput(0, 60, 15, station, (complete, waiting)))
    assert result.status is OptimizationStatus.INFEASIBLE
    assert result.assignments == ()


@pytest.mark.parametrize(
    "sessions,candidate",
    [
        (
            (FlexibleSession("x", "station-a", ConnectorType.CCS2, 0, 60, None, 1.0, 60.0, SessionPhase.WAITING, None),)
            * 2,
            None,
        ),
        (
            (
                FlexibleSession(
                    "x", "station-a", ConnectorType.CCS2, 0, 60, None, 1.0, 60.0, SessionPhase.WAITING, None
                ),
            ),
            CandidateRequest("x", "station-a", ConnectorType.CCS2, 0, 60, 10.0, 60.0),
        ),
        (
            (FlexibleSession("x", "other", ConnectorType.CCS2, 0, 60, None, 1.0, 60.0, SessionPhase.WAITING, None),),
            None,
        ),
        (
            (
                FlexibleSession(
                    "x", "station-a", ConnectorType.CCS2, 0, 60, None, 1.0, 60.0, SessionPhase.WAITING, "c1"
                ),
            ),
            None,
        ),
    ],
)
def test_input_integrity_rejects_invalid_session_shapes(
    sessions: tuple[FlexibleSession, ...], candidate: CandidateRequest | None
) -> None:
    with pytest.raises(ValueError):
        StationOptimizationInput(0, 60, 15, _station(), sessions, candidate)


def test_no_candidate_never_claims_candidate_service() -> None:
    result = optimize_station(StationOptimizationInput(0, 60, 15, _station(), ()))
    assert result.status is OptimizationStatus.OPTIMAL
    assert result.candidate_served is False
    assert result.candidate_completion_minute is None


def test_no_candidate_completes_canonical_phases_before_optimal_publish() -> None:
    waiting = FlexibleSession(
        "request", "station-a", ConnectorType.CCS2, 0, 60, None, 5.0, 60.0, SessionPhase.WAITING, None
    )
    result = optimize_station(StationOptimizationInput(0, 60, 15, _station(), (waiting,)))
    assert result.status is OptimizationStatus.OPTIMAL
    assert result.solver_metadata.highest_proven_stage.value == "CANONICAL_SOLUTION"
    assert result.assignments[0].charger_id == "c1"


def test_unservable_candidate_keeps_existing_plan_canonical() -> None:
    waiting = FlexibleSession(
        "existing", "station-a", ConnectorType.CCS2, 0, 60, None, 5.0, 60.0, SessionPhase.WAITING, None
    )
    result = optimize_station(StationOptimizationInput(0, 60, 15, _station(), (waiting,), _candidate(100.0)))
    assert result.status is OptimizationStatus.OPTIMAL
    assert result.candidate_served is False
    assert result.assignments[0].charger_id == "c1"
    assert result.solver_metadata.highest_proven_stage.value == "CANONICAL_SOLUTION"


def test_verifier_rejects_slice_spanning_multiple_canonical_segments() -> None:
    candidate = CandidateRequest("candidate", "station-a", ConnectorType.CCS2, 0, 30, 10.0, 60.0)
    input_value = StationOptimizationInput(0, 30, 15, _station(), (), candidate)
    assignment = optimizer_module.SessionAssignment("candidate", "station-a", "c1", 0)
    slice_value = optimizer_module.ChargingSlice("candidate", "station-a", "c1", 0, 30, 20.0)
    passed, reason = verify_publishable_result(input_value, (assignment,), (slice_value,), candidate_served=True)
    assert passed is False
    assert reason == "charging slice must equal exactly one canonical segment"


def test_verifier_rejects_true_same_segment_site_cap_violation() -> None:
    first = FlexibleSession("a", "station-a", ConnectorType.CCS2, 0, 15, None, 15.0, 60.0, SessionPhase.WAITING, None)
    second = FlexibleSession("b", "station-a", ConnectorType.CCS2, 0, 15, None, 15.0, 60.0, SessionPhase.WAITING, None)
    input_value = StationOptimizationInput(0, 15, 15, _station(), (first, second))
    assignments = (
        optimizer_module.SessionAssignment("a", "station-a", "c1", 0),
        optimizer_module.SessionAssignment("b", "station-a", "c2", 0),
    )
    slices = (
        optimizer_module.ChargingSlice("a", "station-a", "c1", 0, 15, 60.0),
        optimizer_module.ChargingSlice("b", "station-a", "c2", 0, 15, 60.0),
    )
    passed, reason = verify_publishable_result(input_value, assignments, slices, candidate_served=False)
    assert passed is False
    assert reason == "site power cap violated"


def test_time_grid_discards_completed_session_context_outside_horizon() -> None:
    complete = FlexibleSession(
        "complete", "station-a", ConnectorType.CCS2, -10, 90, None, 0.0, 60.0, SessionPhase.CONNECTED_COMPLETE, "c1"
    )
    points = canonical_breakpoints(StationOptimizationInput(0, 60, 15, _station(), (complete,)))
    assert points == (0, 15, 30, 45, 60)
    assert all(0 <= point <= 60 for point in points)
