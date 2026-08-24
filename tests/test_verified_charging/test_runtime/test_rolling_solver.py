from __future__ import annotations

from copy import deepcopy
from types import SimpleNamespace

from src.verified_charging.domain.charging import Charger, ChargerStatus, ConnectorType, Station
from src.verified_charging.optimization.contracts import (
    ChargingSlice,
    OptimizationStatus,
    SessionAssignment,
    VerificationStatus,
)
from src.verified_charging.runtime.adapter import build_rolling_view
from src.verified_charging.runtime.models import (
    GuaranteeStatus,
    PlanSource,
    ReferencePlan,
    RollingOptimizationConfig,
    RuntimePhase,
    RuntimeSession,
    ServiceStatus,
    StationRuntimeState,
)
from src.verified_charging.runtime.rolling_solver import RollingProofStage, optimize_rolling_view
from src.verified_charging.runtime.rolling_verification import verify_rolling_plan


def _session(
    request_id: str,
    *,
    phase: RuntimePhase = RuntimePhase.WAITING,
    service: ServiceStatus = ServiceStatus.PROTECTED,
    charger_id: str | None = None,
    energy: float = 5.0,
    earliest: int = 0,
    deadline: int = 30,
    max_power: float = 60.0,
) -> RuntimeSession:
    return RuntimeSession(
        request_id,
        "s",
        ConnectorType.CCS2,
        earliest,
        deadline,
        None,
        energy,
        max_power,
        phase,
        service,
        charger_id,
    )


def _runtime(
    sessions: tuple[RuntimeSession, ...],
    *,
    site_cap: float = 100.0,
    reference: ReferencePlan | None = None,
    fault_c1: bool = False,
) -> StationRuntimeState:
    station = Station(
        "s",
        site_cap,
        [
            Charger(
                "c1",
                ConnectorType.CCS2,
                60.0,
                ChargerStatus.FAULTED if fault_c1 else ChargerStatus.AVAILABLE,
            ),
            Charger("c2", ConnectorType.CCS2, 60.0),
        ],
    )
    return StationRuntimeState(
        0,
        station,
        sessions,
        reference or ReferencePlan.empty(),
        PlanSource.OPTIMIZED if reference else PlanSource.NONE,
        GuaranteeStatus.FULL if reference else GuaranteeStatus.NONE,
        (),
        0,
        RollingOptimizationConfig(15, 30),
    )


def test_fixed_occupancy_blocks_other_request_but_owner_lock_can_charge() -> None:
    blocked = _session(
        "blocked",
        phase=RuntimePhase.BLOCKED_BY_FAULT,
        service=ServiceStatus.DISRUPTED,
        charger_id="c1",
    )
    waiting = _session("waiting")
    state = _runtime((blocked, waiting), fault_c1=True)
    result = optimize_rolling_view(build_rolling_view(state, ReferencePlan.empty()))
    assert result.status is OptimizationStatus.OPTIMAL
    assert result.assignments[0].request_id == "waiting"
    assert result.assignments[0].charger_id == "c2"
    assert all(item.request_id != "blocked" for item in result.charging_slices)


def test_connected_owner_lock_and_site_cap_are_hard() -> None:
    sessions = (
        _session("a", phase=RuntimePhase.CONNECTED_CHARGING, charger_id="c1", energy=15.0),
        _session("b", phase=RuntimePhase.CONNECTED_CHARGING, charger_id="c2", energy=15.0),
    )
    result = optimize_rolling_view(build_rolling_view(_runtime(sessions), ReferencePlan.empty()))
    assert result.status is OptimizationStatus.OPTIMAL
    assert {item.request_id: item.charger_id for item in result.assignments} == {"a": "c1", "b": "c2"}
    for start, end in {(item.start_minute, item.end_minute) for item in result.charging_slices}:
        assert (
            sum(
                item.allocated_power_kw
                for item in result.charging_slices
                if (item.start_minute, item.end_minute) == (start, end)
            )
            <= 100.000001
        )


def test_completion_outweighs_churn_and_reference_wins_on_tie() -> None:
    waiting = _session("r", energy=5.0)
    reference = ReferencePlan(
        (SessionAssignment("r", "s", "c2", 0),),
        (ChargingSlice("r", "s", "c2", 0, 15, 20.0),),
    )
    view = build_rolling_view(_runtime((waiting,), reference=reference), reference)
    result = optimize_rolling_view(view)
    assert result.assignments[0].charger_id == "c2"
    assert result.assignment_churn == 0
    assert result.completion_by_request == (("r", 15),)


def test_reference_assignment_changes_when_infeasible_and_counts_churn() -> None:
    blocked = _session(
        "blocked",
        phase=RuntimePhase.CONNECTED_COMPLETE,
        service=ServiceStatus.PROTECTED,
        charger_id="c2",
        energy=0.0,
    )
    waiting = _session("r")
    reference = ReferencePlan((SessionAssignment("r", "s", "c2", 0),), ())
    result = optimize_rolling_view(build_rolling_view(_runtime((blocked, waiting), reference=reference), reference))
    assert result.assignments[0].charger_id == "c1"
    assert result.assignment_churn == 1


def test_activity_churn_is_xor_not_power_magnitude() -> None:
    waiting = _session("r", energy=10.0, max_power=60.0)
    reference = ReferencePlan(
        (SessionAssignment("r", "s", "c1", 0),),
        (ChargingSlice("r", "s", "c1", 0, 15, 40.0),),
    )
    result = optimize_rolling_view(build_rolling_view(_runtime((waiting,), reference=reference), reference))
    assert result.activity_churn == 0
    assert result.charging_slices[0].allocated_power_kw == 40.0


def test_infeasible_protected_deadline_has_no_publishable_plan() -> None:
    impossible = _session("r", energy=100.0, deadline=15)
    result = optimize_rolling_view(build_rolling_view(_runtime((impossible,)), ReferencePlan.empty()))
    assert result.status is OptimizationStatus.INFEASIBLE
    assert result.assignments == result.charging_slices == ()


def test_result_is_normalized_verified_canonical_and_deterministic() -> None:
    state = _runtime((_session("b"), _session("a")))
    before = deepcopy(state)
    first = optimize_rolling_view(build_rolling_view(state, ReferencePlan.empty()))
    reordered = _runtime(tuple(reversed(state.sessions)))
    second = optimize_rolling_view(build_rolling_view(reordered, ReferencePlan.empty()))
    assert first == second
    assert first.verification_status is VerificationStatus.PASS
    assert first.solver_metadata.highest_proven_stage is RollingProofStage.CANONICAL_SOLUTION
    assert first.status is OptimizationStatus.OPTIMAL
    assert state == before


def test_independent_verifier_rejects_site_cap_corruption() -> None:
    state = _runtime(
        (
            _session("a", phase=RuntimePhase.CONNECTED_CHARGING, charger_id="c1"),
            _session("b", phase=RuntimePhase.CONNECTED_CHARGING, charger_id="c2"),
        ),
        site_cap=60.0,
    )
    view = build_rolling_view(state, ReferencePlan.empty())
    assignments = (
        SessionAssignment("a", "s", "c1", 0),
        SessionAssignment("b", "s", "c2", 0),
    )
    slices = (
        ChargingSlice("a", "s", "c1", 0, 15, 40.0),
        ChargingSlice("b", "s", "c2", 0, 15, 40.0),
    )
    valid, reason = verify_rolling_plan(view, assignments, slices, (("a", 15), ("b", 15)))
    assert not valid and reason == "site power cap exceeded"


def test_completion_priority_beats_reference_assignment_churn() -> None:
    state = _runtime((_session("r", energy=10.0),))
    state.station.chargers[1].max_power_kw = 20.0
    reference = ReferencePlan(
        (SessionAssignment("r", "s", "c2", 0),),
        (ChargingSlice("r", "s", "c2", 0, 30, 20.0),),
    )
    result = optimize_rolling_view(build_rolling_view(state, reference))
    assert result.completion_by_request == (("r", 15),)
    assert result.assignments[0].charger_id == "c1"
    assert result.assignment_churn == 1


def test_canonical_assignment_and_early_power_are_exact() -> None:
    result = optimize_rolling_view(build_rolling_view(_runtime((_session("r", energy=5.0),)), ReferencePlan.empty()))
    assert result.assignments[0].charger_id == "c1"
    assert [(item.start_minute, item.end_minute, item.allocated_power_kw) for item in result.charging_slices] == [
        (0, 15, 20.0)
    ]


def test_verifier_rejects_connected_reassignment() -> None:
    state = _runtime((_session("r", phase=RuntimePhase.CONNECTED_CHARGING, charger_id="c1"),))
    view = build_rolling_view(state, ReferencePlan.empty())
    valid, reason = verify_rolling_plan(
        view,
        (SessionAssignment("r", "s", "c2", 0),),
        (ChargingSlice("r", "s", "c2", 0, 15, 20.0),),
        (("r", 15),),
    )
    assert not valid and reason == "connected charger lock violated"


def test_no_compatible_charger_is_protected_feasibility_infeasible() -> None:
    request = _session("r")
    request = request.__class__(
        request.request_id,
        request.station_id,
        ConnectorType.CHADEMO,
        request.earliest_start_minute,
        request.energy_deadline_minute,
        request.expected_departure_minute,
        request.remaining_energy_kwh,
        request.max_power_kw,
        request.phase,
        request.service_status,
        request.charger_id,
    )
    result = optimize_rolling_view(build_rolling_view(_runtime((request,)), ReferencePlan.empty()))
    assert result.status is OptimizationStatus.INFEASIBLE
    assert result.solver_metadata.highest_proven_stage is RollingProofStage.PROTECTED_FEASIBILITY


def test_later_stage_failure_publishes_last_proven_snapshot(monkeypatch) -> None:
    import src.verified_charging.runtime.rolling_solver as rolling_solver

    state = _runtime((_session("r"),))
    view = build_rolling_view(state, ReferencePlan.empty())
    original = rolling_solver._run
    calls = 0

    def fail_activity(objective, constraints, time_limit_seconds):
        nonlocal calls
        calls += 1
        if calls == 4:
            return SimpleNamespace(status=rolling_solver.cp.USER_LIMIT, value=None)
        return original(objective, constraints, time_limit_seconds)

    monkeypatch.setattr(rolling_solver, "_run", fail_activity)
    result = rolling_solver.optimize_rolling_view(view)
    assert result.status is OptimizationStatus.FEASIBLE
    assert result.verification_status is VerificationStatus.PASS
    assert result.assignments and result.charging_slices
    assert result.solver_metadata.highest_proven_stage is RollingProofStage.ASSIGNMENT_CHURN


def test_awkward_deadlines_and_energy_are_feasible_when_physically_feasible() -> None:
    for deadline, energy in ((7, 7.0), (11, 11.0), (13, 13.0), (37, 33.0)):
        session = _session("r", energy=energy, deadline=deadline)
        result = optimize_rolling_view(build_rolling_view(_runtime((session,)), ReferencePlan.empty()))
        assert result.status is OptimizationStatus.OPTIMAL
        assert result.verification_status is VerificationStatus.PASS
