from __future__ import annotations

from copy import deepcopy

import pytest

from src.verified_charging.domain.charging import Charger, ChargerStatus, ConnectorType, Station
from src.verified_charging.optimization.contracts import ChargingSlice, SessionAssignment
from src.verified_charging.runtime.models import (
    GuaranteeStatus,
    PlanSource,
    ReferencePlan,
    RollingOptimizationConfig,
    RuntimeObservation,
    RuntimePhase,
    RuntimeSession,
    ServiceStatus,
    StationRuntimeState,
)
from src.verified_charging.runtime.transitions import (
    ChargerFaulted,
    ChargerRecovered,
    RuntimeObserved,
    SessionAdmitted,
    SessionRequalificationRequested,
    VehicleConnected,
    VehicleDeparted,
    VehicleRelocated,
    apply_message,
)


def _reference(request_id: str = "r", charger_id: str = "c1") -> ReferencePlan:
    return ReferencePlan(
        (SessionAssignment(request_id, "s", charger_id, 0),),
        (ChargingSlice(request_id, "s", charger_id, 0, 15, 20.0),),
    )


def _state(
    *,
    phase: RuntimePhase = RuntimePhase.WAITING,
    service: ServiceStatus = ServiceStatus.PROTECTED,
    charger_id: str | None = None,
    remaining: float = 5.0,
    reference: ReferencePlan | None = None,
) -> StationRuntimeState:
    station = Station(
        "s",
        100.0,
        [
            Charger("c1", ConnectorType.CCS2, 60.0),
            Charger("c2", ConnectorType.CCS2, 60.0),
        ],
    )
    session = RuntimeSession(
        "r",
        "s",
        ConnectorType.CCS2,
        0,
        60,
        None,
        remaining,
        60.0,
        phase,
        service,
        charger_id,
    )
    return StationRuntimeState(
        0,
        station,
        (session,),
        reference or ReferencePlan.empty(),
        PlanSource.OPTIMIZED if reference else PlanSource.NONE,
        GuaranteeStatus.FULL if reference else GuaranteeStatus.NONE,
        (),
        0,
        RollingOptimizationConfig(15, 60),
    )


def _obs(minute: int, remaining: float = 5.0) -> RuntimeObservation:
    return RuntimeObservation(minute, {"r": remaining})


def test_observation_advances_derives_complete_and_snapshots_reference() -> None:
    state = _state(
        phase=RuntimePhase.CONNECTED_CHARGING,
        charger_id="c1",
        reference=_reference(),
    )
    result = apply_message(state, RuntimeObserved(10, 1, _obs(10, 0.0)))
    assert result.applied and result.state.current_minute == 10
    assert result.state.sessions[0].phase is RuntimePhase.CONNECTED_COMPLETE
    assert result.state.reference_plan == ReferencePlan.empty()
    assert result.prior_reference == _reference()


def test_sequence_observation_and_rejection_are_atomic() -> None:
    state = _state()
    before = deepcopy(state)
    gap = apply_message(state, RuntimeObserved(1, 2, _obs(1)))
    mismatch = apply_message(state, RuntimeObserved(1, 1, _obs(2)))
    missing = apply_message(state, RuntimeObserved(1, 1, RuntimeObservation(1, {})))
    assert not gap.applied and gap.code.value == "SEQUENCE_GAP"
    assert not mismatch.applied and mismatch.code.value == "OBSERVATION_MISMATCH"
    assert not missing.applied and missing.code.value == "INVALID_SESSION_DATA"
    assert gap.state == mismatch.state == missing.state == before


@pytest.mark.parametrize("remaining", [float("nan"), float("inf"), float("-inf"), -1.0, True])
def test_non_finite_or_invalid_observation_energy_cannot_commit(remaining: float) -> None:
    state = _state()
    result = apply_message(state, RuntimeObserved(1, 1, _obs(1, remaining)))
    assert not result.applied
    assert result.code.value == "INVALID_SESSION_DATA"
    assert result.state == state


@pytest.mark.parametrize(
    ("occurred_minute", "sequence", "observed_minute"),
    [(True, 1, 1), (1.5, 1, 1), (1, True, 1), (1, 1.5, 1), (1, 1, True), (1, 1, 1.5)],
)
def test_non_integer_runtime_time_or_sequence_cannot_commit(
    occurred_minute: object,
    sequence: object,
    observed_minute: object,
) -> None:
    state = _state()
    result = apply_message(
        state,
        RuntimeObserved(  # type: ignore[arg-type]
            occurred_minute,
            sequence,
            RuntimeObservation(observed_minute, {"r": 5.0}),  # type: ignore[arg-type]
        ),
    )

    assert not result.applied
    assert result.code.value == "INVALID_SESSION_DATA"
    assert result.state == state


def test_zero_energy_cannot_be_retimestamped_into_an_invalid_waiting_session() -> None:
    state = _state()
    observed = apply_message(state, RuntimeObserved(1, 1, _obs(1, 0.0)))
    connected = apply_message(state, VehicleConnected(1, 1, _obs(1, 0.0), "r", "c1"))
    assert not observed.applied and observed.code.value == "INVALID_SESSION_DATA"
    assert not connected.applied and connected.code.value == "INVALID_SESSION_DATA"
    assert observed.state == connected.state == state


def test_fault_uses_authoritative_completion_before_fault_transition() -> None:
    state = _state(phase=RuntimePhase.CONNECTED_CHARGING, charger_id="c1")
    result = apply_message(state, ChargerFaulted(10, 1, _obs(10, 0.0), "s", "c1"))
    assert result.applied
    assert result.state.sessions[0].phase is RuntimePhase.CONNECTED_COMPLETE
    assert result.state.station.chargers[0].status is ChargerStatus.FAULTED


def test_admission_and_connection_to_actual_charger() -> None:
    base = _state()
    state = StationRuntimeState(
        0,
        base.station,
        (),
        ReferencePlan.empty(),
        PlanSource.NONE,
        GuaranteeStatus.NONE,
        (),
        0,
        RollingOptimizationConfig(15, 60),
    )
    session = RuntimeSession(
        "new",
        "s",
        ConnectorType.CCS2,
        0,
        60,
        None,
        5.0,
        60.0,
        RuntimePhase.WAITING,
        ServiceStatus.PROTECTED,
        None,
    )
    admitted = apply_message(state, SessionAdmitted(0, 1, RuntimeObservation(0, {}), session))
    assert admitted.applied and admitted.state.sessions[0].charger_id is None
    connected = apply_message(
        admitted.state,
        VehicleConnected(1, 2, RuntimeObservation(1, {"new": 5.0}), "new", "c2"),
    )
    assert connected.applied and connected.state.sessions[0].charger_id == "c2"


def test_invalid_event_after_observation_does_not_commit_measurement() -> None:
    state = _state(reference=_reference())
    result = apply_message(state, VehicleConnected(10, 1, _obs(10, 1.0), "r", "missing"))
    assert not result.applied
    assert result.state == state
    assert result.state.sessions[0].remaining_energy_kwh == 5.0
    assert result.state.reference_plan == _reference()


def test_departure_persists_outcome_and_removes_session() -> None:
    state = _state(phase=RuntimePhase.CONNECTED_CHARGING, charger_id="c1")
    result = apply_message(state, VehicleDeparted(5, 1, _obs(5), "r"))
    assert result.applied and result.state.sessions == ()
    assert result.termination_outcome is not None
    assert result.termination_outcome.reason.value == "DEPARTED_BEFORE_TARGET"
    assert result.state.termination_outcomes[-1] == result.termination_outcome


def test_fault_recover_and_relocate_remain_disrupted() -> None:
    state = _state(phase=RuntimePhase.CONNECTED_CHARGING, charger_id="c1")
    faulted = apply_message(state, ChargerFaulted(1, 1, _obs(1), "s", "c1")).state
    assert faulted.sessions[0].phase is RuntimePhase.BLOCKED_BY_FAULT
    moved = apply_message(faulted, VehicleRelocated(2, 2, _obs(2), "r", "c1", "c2"))
    assert moved.applied and moved.state.sessions[0].phase is RuntimePhase.CONNECTED_CHARGING
    assert moved.state.sessions[0].service_status is ServiceStatus.DISRUPTED
    assert moved.requalification_request_id == "r"


def test_requalification_request_does_not_promote_service_status() -> None:
    state = _state(
        phase=RuntimePhase.CONNECTED_CHARGING,
        service=ServiceStatus.DISRUPTED,
        charger_id="c1",
    )
    result = apply_message(state, SessionRequalificationRequested(1, 1, _obs(1), "r"))
    assert result.applied and result.state.sessions[0].service_status is ServiceStatus.DISRUPTED
    assert result.requalification_request_id == "r"


def test_recovery_restores_connection_but_not_protection() -> None:
    state = _state(phase=RuntimePhase.CONNECTED_CHARGING, charger_id="c1")
    faulted = apply_message(state, ChargerFaulted(1, 1, _obs(1), "s", "c1")).state
    recovered = apply_message(faulted, ChargerRecovered(2, 2, _obs(2), "s", "c1"))
    assert recovered.applied
    assert recovered.state.station.chargers[0].status is ChargerStatus.AVAILABLE
    assert recovered.state.sessions[0].phase is RuntimePhase.CONNECTED_CHARGING
    assert recovered.state.sessions[0].service_status is ServiceStatus.DISRUPTED
    assert recovered.requalification_request_id == "r"


def test_same_minute_stream_is_sequential_and_deterministic() -> None:
    initial = _state(phase=RuntimePhase.CONNECTED_CHARGING, charger_id="c1")
    stream = (
        RuntimeObserved(20, 1, _obs(20)),
        ChargerFaulted(20, 2, _obs(20), "s", "c1"),
        VehicleDeparted(20, 3, _obs(20), "r"),
    )

    def replay() -> tuple[tuple[object, ...], StationRuntimeState]:
        current = initial
        results: list[object] = []
        for message in stream:
            result = apply_message(current, message)
            assert result.applied
            current = result.state
            results.append(result)
        return tuple(results), current

    results, state = replay()
    replay_results, replay_state = replay()
    assert state.current_minute == 20 and state.last_event_sequence == 3
    assert state.sessions == () and state.termination_outcomes
    assert results == replay_results and state == replay_state
