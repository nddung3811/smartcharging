from __future__ import annotations

import pytest

from src.verified_charging.optimization.contracts import (
    ChargingSlice,
    OptimizationStatus,
    SessionAssignment,
    VerificationStatus,
)
from src.verified_charging.runtime.models import (
    GuaranteeStatus,
    PlanSource,
    ReferencePlan,
    RuntimeObservation,
    RuntimePhase,
    ServiceStatus,
)
from src.verified_charging.runtime.orchestration import process_runtime_message, retain_safe_reference
from src.verified_charging.runtime.rolling_solver import RollingProofStage, RollingSolveResult, RollingSolverMetadata
from src.verified_charging.runtime.transitions import (
    ChargerFaulted,
    ChargerRecovered,
    RuntimeObserved,
    SessionRequalificationRequested,
)
from tests.test_verified_charging.test_runtime.test_transitions import _reference, _state


def _failure(status: OptimizationStatus):
    def solve(_view):
        return RollingSolveResult(
            status,
            (),
            (),
            (),
            None,
            None,
            VerificationStatus.NOT_RUN,
            RollingSolverMetadata(status.value, None),
        )

    return solve


def _success(view):
    session = view.protected_sessions[0]
    charger = session.locked_charger_id or "c1"
    segment = view.canonical_segments[0]
    power = session.remaining_energy_kwh * 60 / segment.duration_minutes
    return RollingSolveResult(
        OptimizationStatus.OPTIMAL,
        (SessionAssignment(session.request_id, "s", charger, view.current_minute),),
        (
            ChargingSlice(
                session.request_id,
                "s",
                charger,
                segment.start_minute,
                segment.end_minute,
                power,
            ),
        ),
        ((session.request_id, segment.end_minute),),
        0,
        0,
        VerificationStatus.PASS,
        RollingSolverMetadata("optimal", RollingProofStage.CANONICAL_SOLUTION),
    )


def test_transaction_a_fault_remains_committed_when_solver_fails() -> None:
    state = _state(
        phase=RuntimePhase.CONNECTED_CHARGING,
        charger_id="c1",
        reference=_reference(),
    )
    result = process_runtime_message(
        state,
        ChargerFaulted(1, 1, RuntimeObservation(1, {"r": 5.0}), "s", "c1"),
        solver=_failure(OptimizationStatus.TIME_LIMIT),
    )
    assert result.applied
    assert result.state.sessions[0].phase is RuntimePhase.BLOCKED_BY_FAULT
    assert result.state.sessions[0].service_status is ServiceStatus.DISRUPTED
    assert result.state.station.chargers[0].status.value == "FAULTED"


def test_verified_success_installs_reference() -> None:
    state = _state()
    result = process_runtime_message(
        state,
        RuntimeObserved(0, 1, RuntimeObservation(0, {"r": 5.0})),
        solver=_success,
    )
    assert result.state.reference_plan_source is PlanSource.OPTIMIZED
    assert result.state.reference_guarantee_status is GuaranteeStatus.FULL
    assert result.state.reference_plan.assignments


def test_requalification_promotes_only_with_verified_plan() -> None:
    state = _state(
        phase=RuntimePhase.CONNECTED_CHARGING,
        service=ServiceStatus.DISRUPTED,
        charger_id="c1",
    )
    message = SessionRequalificationRequested(1, 1, RuntimeObservation(1, {"r": 5.0}), "r")
    failed = process_runtime_message(state, message, solver=_failure(OptimizationStatus.INFEASIBLE))
    succeeded = process_runtime_message(state, message, solver=_success)
    assert failed.state.sessions[0].service_status is ServiceStatus.DISRUPTED
    assert succeeded.state.sessions[0].service_status is ServiceStatus.PROTECTED
    assert succeeded.state.reference_guarantee_status is GuaranteeStatus.FULL


def test_fallback_overcharge_drops_entire_request() -> None:
    state = _state(remaining=2.0)
    prior = ReferencePlan(
        (SessionAssignment("r", "s", "c1", 0),),
        (ChargingSlice("r", "s", "c1", 0, 15, 20.0),),
    )
    result = retain_safe_reference(state, prior, OptimizationStatus.ERROR)
    assert result.future_plan == ReferencePlan.empty()
    assert result.guarantee_status is GuaranteeStatus.NONE
    assert result.disrupted_request_ids == ("r",)


def test_fallback_full_degraded_and_none_do_not_mutate_service_status() -> None:
    state = _state(remaining=5.0)
    full = retain_safe_reference(state, _reference(), OptimizationStatus.TIME_LIMIT)
    degraded_prior = ReferencePlan(
        (SessionAssignment("r", "s", "c1", 0),),
        (ChargingSlice("r", "s", "c1", 0, 15, 10.0),),
    )
    degraded = retain_safe_reference(state, degraded_prior, OptimizationStatus.ERROR)
    none = retain_safe_reference(state, ReferencePlan.empty(), OptimizationStatus.INVALID_RESULT)
    assert full.guarantee_status is GuaranteeStatus.FULL
    assert degraded.guarantee_status is GuaranteeStatus.DEGRADED
    assert none.guarantee_status is GuaranteeStatus.NONE
    assert state.sessions[0].service_status is ServiceStatus.PROTECTED


@pytest.mark.parametrize(
    "status",
    [
        OptimizationStatus.INFEASIBLE,
        OptimizationStatus.TIME_LIMIT,
        OptimizationStatus.ERROR,
        OptimizationStatus.INVALID_RESULT,
    ],
)
def test_every_failure_status_runs_fallback(status: OptimizationStatus) -> None:
    state = _state(reference=_reference())
    result = process_runtime_message(
        state,
        RuntimeObserved(0, 1, RuntimeObservation(0, {"r": 5.0})),
        solver=_failure(status),
    )
    assert result.applied
    assert result.state.reference_plan_source is PlanSource.RETAINED_REFERENCE
    assert result.state.reference_guarantee_status is GuaranteeStatus.FULL


def test_real_solver_transaction_b_is_deterministic() -> None:
    state = _state()
    message = RuntimeObserved(0, 1, RuntimeObservation(0, {"r": 5.0}))
    first = process_runtime_message(state, message)
    second = process_runtime_message(state, message)
    assert first == second
    assert first.state.reference_plan_source is PlanSource.OPTIMIZED
    assert first.state.reference_plan.charging_slices


def test_overdue_observation_commits_transaction_a_and_falls_back_without_raise() -> None:
    state = _state(phase=RuntimePhase.CONNECTED_CHARGING, charger_id="c1")
    session = state.sessions[0].__class__(
        state.sessions[0].request_id,
        state.sessions[0].station_id,
        state.sessions[0].connector_type,
        state.sessions[0].earliest_start_minute,
        7,
        state.sessions[0].expected_departure_minute,
        5.0,
        state.sessions[0].max_power_kw,
        state.sessions[0].phase,
        state.sessions[0].service_status,
        state.sessions[0].charger_id,
    )
    state = state.__class__(
        0,
        state.station,
        (session,),
        state.reference_plan,
        state.reference_plan_source,
        state.reference_guarantee_status,
        state.termination_outcomes,
        state.last_event_sequence,
        state.rolling_config,
    )
    result = process_runtime_message(state, RuntimeObserved(7, 1, RuntimeObservation(7, {"r": 5.0})))
    assert result.applied
    assert result.state.current_minute == 7
    assert result.state.last_event_sequence == 1
    assert result.state.sessions[0].service_status is ServiceStatus.PROTECTED


def test_overdue_blocked_recovery_fails_safely_without_raise() -> None:
    state = _state(phase=RuntimePhase.BLOCKED_BY_FAULT, service=ServiceStatus.DISRUPTED, charger_id="c1")
    state.station.chargers[0].status = state.station.chargers[0].status.__class__.FAULTED
    session = state.sessions[0].__class__(
        state.sessions[0].request_id,
        state.sessions[0].station_id,
        state.sessions[0].connector_type,
        state.sessions[0].earliest_start_minute,
        7,
        state.sessions[0].expected_departure_minute,
        5.0,
        state.sessions[0].max_power_kw,
        state.sessions[0].phase,
        state.sessions[0].service_status,
        state.sessions[0].charger_id,
    )
    state = state.__class__(
        0,
        state.station,
        (session,),
        state.reference_plan,
        state.reference_plan_source,
        state.reference_guarantee_status,
        state.termination_outcomes,
        state.last_event_sequence,
        state.rolling_config,
    )
    result = process_runtime_message(
        state,
        ChargerRecovered(7, 1, RuntimeObservation(7, {"r": 5.0}), "s", "c1"),
    )
    assert result.applied
    assert result.state.current_minute == 7
    assert result.state.sessions[0].service_status is ServiceStatus.DISRUPTED


def test_transaction_b_exception_cannot_rollback_transaction_a() -> None:
    state = _state(phase=RuntimePhase.CONNECTED_CHARGING, charger_id="c1")

    def boom(_view):
        raise RuntimeError("backend exploded")

    result = process_runtime_message(
        state,
        ChargerFaulted(1, 1, RuntimeObservation(1, {"r": 5.0}), "s", "c1"),
        solver=boom,
    )
    assert result.applied
    assert result.state.station.chargers[0].status.value == "FAULTED"
    assert result.state.sessions[0].phase is RuntimePhase.BLOCKED_BY_FAULT
    assert result.state.last_event_sequence == 1
