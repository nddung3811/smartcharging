from __future__ import annotations

from copy import deepcopy
from dataclasses import replace

import pytest

from src.verified_charging.domain.charging import Charger, ChargerStatus, ConnectorType, Station
from src.verified_charging.network_offers.contracts import (
    EligibleStation,
    InitialNetworkRequest,
    NetworkOfferInputError,
    NetworkPolicy,
    NetworkResultReason,
    NetworkSnapshotInput,
    OfferProofStage,
    OfferReason,
    OfferSolverMetadata,
    OfferStatus,
    RerouteNetworkRequest,
    StationOffer,
    StationTravelTime,
)
from src.verified_charging.network_offers.coordinator import StationEvaluator, recommend_disrupted_session_reroute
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
    RollingOptimizationConfig,
    RuntimePhase,
    RuntimeSession,
    ServiceStatus,
    StationRuntimeState,
)

CURRENT = 10
DEADLINE = 100
REQUEST_ID = "reroute-request"
SOURCE_ID = "A"


def _session(
    station_id: str,
    *,
    request_id: str = REQUEST_ID,
    service: ServiceStatus = ServiceStatus.DISRUPTED,
    remaining: float = 7.5,
    deadline: int = DEADLINE,
    connector: ConnectorType = ConnectorType.CHADEMO,
    max_power: float = 44.0,
) -> RuntimeSession:
    disrupted = service is ServiceStatus.DISRUPTED
    return RuntimeSession(
        request_id,
        station_id,
        connector,
        0,
        deadline,
        120,
        remaining,
        max_power,
        RuntimePhase.BLOCKED_BY_FAULT if disrupted else RuntimePhase.CONNECTED_CHARGING,
        service,
        f"{station_id}-occupied",
    )


def _state(
    station_id: str,
    *,
    current: int = CURRENT,
    sessions: tuple[RuntimeSession, ...] = (),
    with_reference: bool = False,
) -> StationRuntimeState:
    occupied_status = (
        ChargerStatus.FAULTED
        if any(item.phase is RuntimePhase.BLOCKED_BY_FAULT for item in sessions)
        else ChargerStatus.AVAILABLE
    )
    station = Station(
        station_id,
        100.0,
        [
            Charger(f"{station_id}-occupied", ConnectorType.CHADEMO, 60.0, occupied_status),
            Charger(f"{station_id}-target", ConnectorType.CHADEMO, 60.0),
        ],
    )
    reference = ReferencePlan.empty()
    if with_reference:
        reference = ReferencePlan(
            (SessionAssignment(REQUEST_ID, station_id, f"{station_id}-occupied", current),),
            (ChargingSlice(REQUEST_ID, station_id, f"{station_id}-occupied", current, current + 15, 30.0),),
        )
    return StationRuntimeState(
        current,
        station,
        sessions,
        reference,
        PlanSource.OPTIMIZED if with_reference else PlanSource.NONE,
        GuaranteeStatus.FULL if with_reference else GuaranteeStatus.NONE,
        (),
        17 if station_id == SOURCE_ID else 4,
        RollingOptimizationConfig(15, 90),
    )


def _snapshot(
    *,
    source_service: ServiceStatus = ServiceStatus.DISRUPTED,
    order: tuple[str, ...] = ("C", "A", "B"),
    current: int = CURRENT,
    source_session: RuntimeSession | None = None,
) -> NetworkSnapshotInput:
    source = source_session or _session(SOURCE_ID, service=source_service)
    states = {
        SOURCE_ID: _state(SOURCE_ID, current=current, sessions=(source,), with_reference=True),
        "B": _state("B", current=current),
        "C": _state("C", current=current),
        "D": _state("D", current=current),
    }
    return NetworkSnapshotInput(current, tuple(states[station_id] for station_id in order))


def _request(
    *,
    source_station_id: str = SOURCE_ID,
    allowed: tuple[str, ...] | None = None,
    preferred: str | None = None,
    policy: NetworkPolicy = NetworkPolicy.EARLIEST_COMPLETION,
    travel: dict[str, int] | None = None,
) -> RerouteNetworkRequest:
    travel_by_id = {"B": 8, "C": 5} if travel is None else travel
    return RerouteNetworkRequest(
        REQUEST_ID,
        source_station_id,
        allowed,
        preferred,
        policy,
        tuple(StationTravelTime(station_id, minutes) for station_id, minutes in travel_by_id.items()),
        5.0,
    )


def _offer(
    eligible: EligibleStation,
    request: InitialNetworkRequest,
    *,
    completion: int | None = None,
    status: OfferStatus = OfferStatus.VERIFIED_FEASIBLE,
    reason: OfferReason | None = None,
) -> StationOffer:
    feasible = status is OfferStatus.VERIFIED_FEASIBLE
    station_id = eligible.state.station.id
    completion = completion if completion is not None else eligible.arrival_minute + 15
    charger_id = f"{station_id}-target"
    proof = (
        OfferProofStage.CANONICAL_SOLUTION
        if feasible
        else OfferProofStage.CANDIDATE_SERVICE
        if status is OfferStatus.PROVEN_INFEASIBLE
        else OfferProofStage.PROTECTED_FEASIBILITY
    )
    optimization = (
        OptimizationStatus.OPTIMAL
        if feasible
        else OptimizationStatus.INFEASIBLE
        if status is OfferStatus.PROVEN_INFEASIBLE
        else OptimizationStatus.TIME_LIMIT
    )
    assignment = (
        SessionAssignment(request.request_id, station_id, charger_id, eligible.arrival_minute) if feasible else None
    )
    slices = (
        (
            ChargingSlice(
                request.request_id,
                station_id,
                charger_id,
                eligible.arrival_minute,
                completion,
                30.0,
            ),
        )
        if feasible
        else ()
    )
    return StationOffer(
        station_id,
        status,
        reason,
        eligible.travel_minutes,
        eligible.arrival_minute,
        assignment,
        slices,
        charger_id if feasible else None,
        eligible.arrival_minute if feasible else None,
        completion if feasible else None,
        optimization,
        VerificationStatus.PASS if feasible else VerificationStatus.NOT_RUN,
        proof,
        OfferSolverMetadata("fixture", proof, 1, request.per_station_solve_limit_seconds),
    )


def _evaluator(
    calls: list[str],
    captured: list[tuple[EligibleStation, InitialNetworkRequest]] | None = None,
    outcomes: dict[str, tuple[OfferStatus, OfferReason | None, int | None]] | None = None,
) -> StationEvaluator:
    def evaluate(eligible: EligibleStation, request: InitialNetworkRequest) -> StationOffer:
        station_id = eligible.state.station.id
        calls.append(station_id)
        if captured is not None:
            captured.append((eligible, request))
        status, reason, completion = (outcomes or {}).get(
            station_id,
            (OfferStatus.VERIFIED_FEASIBLE, None, eligible.arrival_minute + 15),
        )
        return _offer(eligible, request, status=status, reason=reason, completion=completion)

    return evaluate


def _forbidden(_eligible: EligibleStation, _request: InitialNetworkRequest) -> StationOffer:
    raise AssertionError("target evaluator must not be called")


def test_a_valid_reroute_excludes_source_evaluates_all_and_returns_normal_top_k() -> None:
    calls: list[str] = []
    outcomes = {
        "B": (OfferStatus.VERIFIED_FEASIBLE, None, 40),
        "C": (OfferStatus.VERIFIED_FEASIBLE, None, 30),
    }
    result = recommend_disrupted_session_reroute(
        _snapshot(), _request(), 1, _evaluator=_evaluator(calls, outcomes=outcomes)
    )
    assert calls == ["B", "C"]
    assert [item.station_id for item in result.offers] == ["C"]
    assert [item.station_id for item in result.diagnostics] == ["B", "C"]
    assert result.result_reason is None


def test_b_source_not_disrupted_is_invalid_before_target_evaluation() -> None:
    with pytest.raises(NetworkOfferInputError, match="DISRUPTED"):
        recommend_disrupted_session_reroute(
            _snapshot(source_service=ServiceStatus.PROTECTED), _request(), 2, _evaluator=_forbidden
        )


def test_c_absent_request_is_invalid_before_target_evaluation() -> None:
    snapshot = NetworkSnapshotInput(CURRENT, (_state("A"), _state("B")))
    with pytest.raises(NetworkOfferInputError, match="exactly once"):
        recommend_disrupted_session_reroute(snapshot, _request(), 1, _evaluator=_forbidden)


def test_d_duplicated_request_is_invalid_before_target_evaluation() -> None:
    snapshot = NetworkSnapshotInput(
        CURRENT,
        (
            _state("A", sessions=(_session("A"),)),
            _state("B", sessions=(_session("B"),)),
        ),
    )
    with pytest.raises(NetworkOfferInputError, match="unique network-wide"):
        recommend_disrupted_session_reroute(snapshot, _request(), 1, _evaluator=_forbidden)


def test_e_wrong_source_is_invalid_before_target_evaluation() -> None:
    with pytest.raises(NetworkOfferInputError, match="source_station_id"):
        recommend_disrupted_session_reroute(
            _snapshot(order=("A", "B")), _request(source_station_id="B"), 1, _evaluator=_forbidden
        )


def test_f_target_already_containing_request_is_invalid_whole_request() -> None:
    snapshot = NetworkSnapshotInput(
        CURRENT,
        (
            _state("A", sessions=(_session("A"),)),
            _state("B", sessions=(_session("B", service=ServiceStatus.PROTECTED),)),
        ),
    )
    with pytest.raises(NetworkOfferInputError):
        recommend_disrupted_session_reroute(snapshot, _request(), 1, _evaluator=_forbidden)


def test_g_only_source_allowed_returns_exact_network_no_target_without_evaluation() -> None:
    result = recommend_disrupted_session_reroute(
        _snapshot(order=("A", "B")),
        _request(allowed=("A",), travel={}),
        1,
        _evaluator=_forbidden,
    )
    assert result.offers == ()
    assert result.diagnostics == ()
    assert result.result_reason is NetworkResultReason.NO_ELIGIBLE_TARGET_STATION


def test_h_source_plus_one_target_allowed_evaluates_only_target() -> None:
    calls: list[str] = []
    result = recommend_disrupted_session_reroute(
        _snapshot(),
        _request(allowed=("A", "B"), travel={"B": 8}),
        2,
        _evaluator=_evaluator(calls),
    )
    assert calls == ["B"]
    assert [item.station_id for item in result.offers] == ["B"]
    assert [item.station_id for item in result.diagnostics] == ["B"]


def test_i_source_is_excluded_even_if_preferred_or_hypothetically_best() -> None:
    calls: list[str] = []
    result = recommend_disrupted_session_reroute(
        _snapshot(),
        _request(preferred="A", travel={"A": 0, "B": 8, "C": 5}),
        3,
        _evaluator=_evaluator(calls),
    )
    assert calls == ["B", "C"]
    assert "A" not in {item.station_id for item in (*result.offers, *result.diagnostics)}


def test_preferred_station_policy_rejects_source_after_source_exclusion() -> None:
    with pytest.raises(NetworkOfferInputError, match="must be evaluated"):
        recommend_disrupted_session_reroute(
            _snapshot(),
            _request(preferred="A", policy=NetworkPolicy.PREFERRED_STATION),
            1,
            _evaluator=_forbidden,
        )


def test_j_k_l_m_candidate_uses_authoritative_source_data_current_time_and_travel() -> None:
    source_session = _session(
        "A",
        remaining=13.25,
        deadline=87,
        connector=ConnectorType.CHADEMO,
        max_power=33.0,
    )
    captured: list[tuple[EligibleStation, InitialNetworkRequest]] = []
    calls: list[str] = []
    recommend_disrupted_session_reroute(
        _snapshot(order=("A", "B"), source_session=source_session),
        _request(allowed=("A", "B"), travel={"B": 9}),
        1,
        _evaluator=_evaluator(calls, captured),
    )
    eligible, candidate = captured[0]
    assert candidate.request_id == source_session.request_id
    assert candidate.required_energy_kwh == source_session.remaining_energy_kwh == 13.25
    assert candidate.connector_type is source_session.connector_type
    assert candidate.max_power_kw == source_session.max_power_kw == 33.0
    assert candidate.energy_deadline_minute == source_session.energy_deadline_minute == 87
    assert candidate.origin_id == SOURCE_ID
    assert candidate.request_minute == CURRENT
    assert eligible.travel_minutes == 9
    assert eligible.arrival_minute == CURRENT + 9
    offer = _offer(eligible, candidate)
    assert offer.candidate_assignment is not None
    assert offer.candidate_assignment.occupancy_start_minute == eligible.arrival_minute


def test_n_o_verified_offer_causes_no_physical_transition_or_runtime_mutation() -> None:
    snapshot = _snapshot(order=("A", "B"))
    before = deepcopy(snapshot)
    source_before = snapshot.stations[0]
    target_before = snapshot.stations[1]
    result = recommend_disrupted_session_reroute(snapshot, _request(allowed=("A", "B"), travel={"B": 5}), 1)
    assert result.offers and result.offers[0].station_id == "B"
    assert snapshot == before
    assert snapshot.stations[0].sessions == source_before.sessions
    assert snapshot.stations[0].station.chargers == source_before.station.chargers
    assert snapshot.stations[0].reference_plan == source_before.reference_plan
    assert snapshot.stations[0].last_event_sequence == source_before.last_event_sequence
    assert snapshot.stations[0].current_minute == source_before.current_minute
    assert snapshot.stations[0].termination_outcomes == source_before.termination_outcomes
    assert snapshot.stations[1] == target_before


def test_p_mixed_target_results_preserve_all_diagnostics_and_only_verified_offer() -> None:
    calls: list[str] = []
    outcomes = {
        "B": (OfferStatus.VERIFIED_FEASIBLE, None, 30),
        "C": (OfferStatus.UNRESOLVED, OfferReason.TIME_LIMIT_UNRESOLVED, None),
        "D": (OfferStatus.PROVEN_INFEASIBLE, OfferReason.CANDIDATE_PROVEN_INFEASIBLE, None),
    }
    result = recommend_disrupted_session_reroute(
        _snapshot(order=("D", "A", "C", "B")),
        _request(travel={"B": 8, "C": 5, "D": 12}),
        2,
        _evaluator=_evaluator(calls, outcomes=outcomes),
    )
    assert calls == ["B", "C", "D"]
    assert [item.station_id for item in result.offers] == ["B"]
    assert [item.status for item in result.diagnostics] == [
        OfferStatus.VERIFIED_FEASIBLE,
        OfferStatus.UNRESOLVED,
        OfferStatus.PROVEN_INFEASIBLE,
    ]
    assert result.result_reason is None


def test_q_zero_verified_with_targets_keeps_diagnostics_and_no_network_reason() -> None:
    outcomes = {
        "B": (OfferStatus.PROVEN_INFEASIBLE, OfferReason.CANDIDATE_PROVEN_INFEASIBLE, None),
        "C": (OfferStatus.UNRESOLVED, OfferReason.TIME_LIMIT_UNRESOLVED, None),
    }
    result = recommend_disrupted_session_reroute(
        _snapshot(), _request(), 2, _evaluator=_evaluator([], outcomes=outcomes)
    )
    assert result.offers == ()
    assert [item.station_id for item in result.diagnostics] == ["B", "C"]
    assert result.result_reason is None


def test_r_reroute_reuses_exact_preferred_ranking_and_top_k_behavior() -> None:
    outcomes = {
        "B": (OfferStatus.VERIFIED_FEASIBLE, None, 25),
        "C": (OfferStatus.VERIFIED_FEASIBLE, None, 40),
        "D": (OfferStatus.VERIFIED_FEASIBLE, None, 20),
    }
    result = recommend_disrupted_session_reroute(
        _snapshot(order=("D", "C", "A", "B")),
        _request(
            preferred="C",
            policy=NetworkPolicy.PREFERRED_STATION,
            travel={"B": 8, "C": 5, "D": 12},
        ),
        2,
        _evaluator=_evaluator([], outcomes=outcomes),
    )
    assert [item.station_id for item in result.offers] == ["C", "D"]
    assert [item.station_id for item in result.diagnostics] == ["B", "C", "D"]


def test_offer_is_non_binding_and_new_snapshot_is_reevaluated_for_stale_acceptance_boundary() -> None:
    calls: list[str] = []
    captured: list[tuple[EligibleStation, InitialNetworkRequest]] = []
    evaluator = _evaluator(calls, captured)
    first = _snapshot(order=("A", "B"))
    recommend_disrupted_session_reroute(first, _request(allowed=("A", "B"), travel={"B": 5}), 1, _evaluator=evaluator)

    second_states = tuple(replace(state, current_minute=CURRENT + 1) for state in first.stations)
    second = NetworkSnapshotInput(CURRENT + 1, second_states)
    recommend_disrupted_session_reroute(second, _request(allowed=("A", "B"), travel={"B": 6}), 1, _evaluator=evaluator)
    assert calls == ["B", "B"]
    assert [item[1].request_minute for item in captured] == [CURRENT, CURRENT + 1]
    assert [item[0].arrival_minute for item in captured] == [CURRENT + 5, CURRENT + 1 + 6]


def test_unexpected_evaluator_failure_propagates_instead_of_becoming_no_target() -> None:
    def broken(_eligible: EligibleStation, _request: InitialNetworkRequest) -> StationOffer:
        raise RuntimeError("programming failure")

    with pytest.raises(RuntimeError, match="programming failure"):
        recommend_disrupted_session_reroute(_snapshot(), _request(), 1, _evaluator=broken)
