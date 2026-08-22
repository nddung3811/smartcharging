from __future__ import annotations

import math

import pytest

from src.agents.m4.contracts import (
    ActionProposal,
    EvidenceKind,
    EvidenceRecord,
    EvidenceRef,
    OfferIdentity,
    VerifiedAllocation,
    VerifiedAllocationEvidence,
    create_action_proposal,
)
from src.domain.charging import Charger, ConnectorType, EVRequest, Station
from src.network_offers.contracts import NetworkPolicy, NetworkSnapshotInput, RerouteNetworkRequest, StationTravelTime
from src.network_offers.validation import validate_and_prepare_reroute
from src.optimization.contracts import ChargingSlice, SessionAssignment
from src.product.runtime_charging_demo import RuntimeChargingDemo
from src.runtime.models import (
    GuaranteeStatus,
    PlanSource,
    ReferencePlan,
    RollingOptimizationConfig,
    RuntimeFailureCode,
    RuntimeObservation,
    RuntimePhase,
    ServiceStatus,
    StationRuntimeState,
)


def _state(*, minute: int = 0, sequence: int = 0) -> StationRuntimeState:
    return StationRuntimeState(
        minute,
        Station("station-a", 100.0, [Charger("c1", ConnectorType.CCS2, 60.0)]),
        (),
        ReferencePlan.empty(),
        PlanSource.NONE,
        GuaranteeStatus.NONE,
        (),
        sequence,
        RollingOptimizationConfig(15, 120),
    )


def _request() -> EVRequest:
    return EVRequest("request-1", "origin", ConnectorType.CCS2, 15.0, 50.0, 0, 90, 30)


def _version(state: StationRuntimeState) -> str:
    return f"minute-{state.current_minute}|{state.station.id}:{state.last_event_sequence}"


def _proposal() -> ActionProposal:
    identity = OfferIdentity("request-1", "station-a", "offer-1")
    allocation = VerifiedAllocation(
        (SessionAssignment("request-1", "station-a", "c1", 0),),
        # This plan completion and allocated power are intentionally unlike the request.
        (ChargingSlice("request-1", "station-a", "c1", 0, 20, 20.0),),
    )
    reference = EvidenceRef("offer:station-a", EvidenceKind.VERIFIED_OPTIMIZER, "minute-0|station-a:0")
    evidence = EvidenceRecord(
        reference, verified_allocation=VerifiedAllocationEvidence(identity, allocation.fingerprint)
    )
    return create_action_proposal("proposal-1", identity, 0, "minute-0|station-a:0", allocation, (evidence,), 60, 0)


def _admitted_connected() -> RuntimeChargingDemo:
    demo = RuntimeChargingDemo(_state())
    assert demo.admit_from_action_proposal(
        _proposal(), _request(), 0, _version(demo.state), RuntimeObservation(0, {})
    ).applied
    assert demo.connect("request-1", "c1", 1, RuntimeObservation(1, {"request-1": 15.0})).applied
    return demo


def test_admission_preserves_authoritative_request_not_planned_schedule() -> None:
    demo = RuntimeChargingDemo(_state())
    assert demo.admit_from_action_proposal(
        _proposal(), _request(), 0, _version(demo.state), RuntimeObservation(0, {})
    ).applied
    session = demo.state.sessions[0]
    assert session.energy_deadline_minute == 90
    assert session.energy_deadline_minute != 20
    assert session.max_power_kw == pytest.approx(50.0)
    assert session.max_power_kw != 20.0
    assert session.remaining_energy_kwh == pytest.approx(15.0)


def test_authoritative_observation_reduces_remaining_energy() -> None:
    demo = _admitted_connected()
    assert demo.observe(RuntimeObservation(15, {"request-1": 7.0})).applied
    assert demo.state.sessions[0].remaining_energy_kwh == pytest.approx(7.0)


def test_completion_retains_physical_occupancy_until_explicit_departure() -> None:
    demo = _admitted_connected()
    assert demo.observe(RuntimeObservation(31, {"request-1": 0.0})).applied
    complete = demo.state.sessions[0]
    assert complete.phase is RuntimePhase.CONNECTED_COMPLETE
    assert complete.charger_id == "c1"
    assert demo.depart("request-1", 32, RuntimeObservation(32, {"request-1": 0.0})).applied
    assert demo.state.sessions == ()
    assert demo.state.termination_outcomes[-1].reason.value == "TARGET_COMPLETED"


def test_fault_and_reroute_handoff_use_latest_authoritative_runtime_observation() -> None:
    demo = _admitted_connected()
    assert demo.observe(RuntimeObservation(15, {"request-1": 7.0})).applied
    assert demo.fault("c1", 16, RuntimeObservation(16, {"request-1": 7.0})).applied
    disrupted = demo.state.sessions[0]
    assert disrupted.phase is RuntimePhase.BLOCKED_BY_FAULT
    assert disrupted.service_status is ServiceStatus.DISRUPTED
    target = StationRuntimeState(
        16,
        Station("station-b", 100.0, [Charger("c2", ConnectorType.CCS2, 60.0)]),
        (),
        ReferencePlan.empty(),
        PlanSource.NONE,
        GuaranteeStatus.NONE,
        (),
        0,
        RollingOptimizationConfig(15, 120),
    )
    handoff, _eligible = validate_and_prepare_reroute(
        NetworkSnapshotInput(16, (demo.state, target)),
        RerouteNetworkRequest(
            "request-1",
            "station-a",
            None,
            None,
            NetworkPolicy.EARLIEST_COMPLETION,
            (StationTravelTime("station-a", 0), StationTravelTime("station-b", 5)),
            1.0,
        ),
    )
    assert handoff.required_energy_kwh == pytest.approx(7.0)
    assert handoff.energy_deadline_minute == 90
    assert handoff.max_power_kw == pytest.approx(50.0)


def test_old_observation_cannot_be_retimestamped_for_later_fault() -> None:
    demo = _admitted_connected()
    before = demo.state
    result = demo.fault("c1", 16, RuntimeObservation(1, {"request-1": 15.0}))
    assert not result.applied
    assert result.code is RuntimeFailureCode.OBSERVATION_MISMATCH
    assert demo.state == before


@pytest.mark.parametrize("remaining", (-1.0, math.nan, math.inf, -math.inf))
def test_invalid_remaining_energy_observation_is_rejected_atomically(remaining: float) -> None:
    demo = _admitted_connected()
    before = demo.state
    result = demo.observe(RuntimeObservation(2, {"request-1": remaining}))
    assert not result.applied
    assert result.code is RuntimeFailureCode.INVALID_SESSION_DATA
    assert demo.state == before


def test_stale_action_proposal_source_version_is_rejected() -> None:
    demo = RuntimeChargingDemo(_state())
    assert demo.observe(RuntimeObservation(0, {})).applied
    before = demo.state
    result = demo.admit_from_action_proposal(
        _proposal(), _request(), 0, _version(demo.state), RuntimeObservation(0, {})
    )
    assert not result.applied
    assert result.code is RuntimeFailureCode.INVALID_SESSION_DATA
    assert demo.state == before


def test_fresh_action_proposal_admits_successfully() -> None:
    demo = RuntimeChargingDemo(_state())
    result = demo.admit_from_action_proposal(
        _proposal(), _request(), 0, _version(demo.state), RuntimeObservation(0, {})
    )
    assert result.applied


@pytest.mark.parametrize("energy", (math.inf, math.nan))
def test_non_finite_authoritative_request_energy_is_rejected_atomically(energy: float) -> None:
    demo = RuntimeChargingDemo(_state())
    request = EVRequest("request-1", "origin", ConnectorType.CCS2, 10.0, 50.0, 0, 90, 30)
    object.__setattr__(request, "required_energy_kwh", energy)
    before = demo.state
    result = demo.admit_from_action_proposal(_proposal(), request, 0, _version(demo.state), RuntimeObservation(0, {}))
    assert not result.applied
    assert result.code is RuntimeFailureCode.INVALID_SESSION_DATA
    assert demo.state == before
    assert demo.state.sessions == ()


def test_invalid_transition_is_rejected_without_mutating_runtime_state() -> None:
    demo = RuntimeChargingDemo(_state())
    result = demo.connect("missing", "c1", 1, RuntimeObservation(1, {}))
    assert not result.applied
    assert result.code is RuntimeFailureCode.UNKNOWN_REQUEST
    assert demo.state.current_minute == 0
    assert demo.state.sessions == ()
