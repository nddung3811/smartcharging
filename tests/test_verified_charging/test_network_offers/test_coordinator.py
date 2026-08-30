from __future__ import annotations

from copy import deepcopy
from dataclasses import replace

import pytest

from src.verified_charging.domain.charging import Charger, ConnectorType, Station
from src.verified_charging.network_offers.contracts import (
    EligibleStation,
    InitialNetworkRequest,
    NetworkOfferInputError,
    NetworkPolicy,
    NetworkSnapshotInput,
    OfferProofStage,
    OfferReason,
    OfferSolverMetadata,
    OfferStatus,
    StationOffer,
    StationTravelTime,
    VehicleConnectorCapability,
)
from src.verified_charging.network_offers.coordinator import StationEvaluator, recommend_initial_network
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
    StationRuntimeState,
)


def _state(
    station_id: str,
    *,
    current: int = 0,
    connector_type: ConnectorType = ConnectorType.CCS2,
) -> StationRuntimeState:
    return StationRuntimeState(
        current,
        Station(station_id, 100.0, [Charger(f"{station_id}-c1", connector_type, 60.0)]),
        (),
        ReferencePlan.empty(),
        PlanSource.NONE,
        GuaranteeStatus.NONE,
        (),
        0,
        RollingOptimizationConfig(15, 60),
    )


def _request(
    stations: tuple[str, ...],
    *,
    policy: NetworkPolicy = NetworkPolicy.EARLIEST_COMPLETION,
    preferred: str | None = None,
    travel: dict[str, int] | None = None,
) -> InitialNetworkRequest:
    travel_values = travel or {station_id: index + 1 for index, station_id in enumerate(stations)}
    return InitialNetworkRequest(
        "candidate",
        0,
        "origin",
        ConnectorType.CCS2,
        5.0,
        50.0,
        60,
        None,
        preferred,
        policy,
        tuple(StationTravelTime(station_id, travel_values[station_id]) for station_id in stations),
        5.0,
    )


def _offer(
    station_id: str,
    *,
    travel: int,
    completion: int | None,
    status: OfferStatus = OfferStatus.VERIFIED_FEASIBLE,
    reason: OfferReason | None = None,
) -> StationOffer:
    feasible = status is OfferStatus.VERIFIED_FEASIBLE
    charger_id = f"{station_id}-c1"
    assignment = SessionAssignment("candidate", station_id, charger_id, travel) if feasible else None
    slices = (
        (ChargingSlice("candidate", station_id, charger_id, travel, completion or travel + 1, 20.0),)
        if feasible
        else ()
    )
    optimization = (
        OptimizationStatus.OPTIMAL
        if feasible
        else OptimizationStatus.INFEASIBLE
        if status is OfferStatus.PROVEN_INFEASIBLE
        else OptimizationStatus.TIME_LIMIT
    )
    verification = VerificationStatus.PASS if feasible else VerificationStatus.NOT_RUN
    proof = (
        OfferProofStage.CANONICAL_SOLUTION
        if feasible
        else OfferProofStage.CANDIDATE_SERVICE
        if status is OfferStatus.PROVEN_INFEASIBLE
        else OfferProofStage.PROTECTED_FEASIBILITY
    )
    return StationOffer(
        station_id,
        status,
        reason,
        travel,
        travel,
        assignment,
        slices,
        charger_id if feasible else None,
        travel if feasible else None,
        completion if feasible else None,
        optimization,
        verification,
        proof,
        OfferSolverMetadata("fixture", proof, 1, 5.0),
    )


def _fixture_evaluator(offers: dict[str, StationOffer], calls: list[str] | None = None) -> StationEvaluator:
    def evaluate(eligible: EligibleStation, _request: InitialNetworkRequest) -> StationOffer:
        if calls is not None:
            calls.append(eligible.state.station.id)
        return offers[eligible.state.station.id]

    return evaluate


def _run(
    offers: dict[str, StationOffer],
    request: InitialNetworkRequest,
    *,
    k: int = 10,
    state_order: tuple[str, ...] | None = None,
):
    order = state_order or tuple(offers)
    snapshot = NetworkSnapshotInput(0, tuple(_state(station_id) for station_id in order))
    return recommend_initial_network(snapshot, request, k, _evaluator=_fixture_evaluator(offers))


def test_all_stations_are_evaluated_in_station_id_order_before_top_k() -> None:
    offers = {
        "station-a": _offer("station-a", travel=10, completion=30),
        "station-b": _offer("station-b", travel=20, completion=25),
        "station-c": _offer("station-c", travel=15, completion=25),
    }
    calls: list[str] = []
    request = _request(tuple(offers), travel={key: value.travel_minutes for key, value in offers.items()})
    snapshot = NetworkSnapshotInput(0, (_state("station-c"), _state("station-a"), _state("station-b")))
    result = recommend_initial_network(snapshot, request, 1, _evaluator=_fixture_evaluator(offers, calls))
    assert calls == ["station-a", "station-b", "station-c"]
    assert [item.station_id for item in result.offers] == ["station-c"]
    assert [item.station_id for item in result.diagnostics] == ["station-a", "station-b", "station-c"]


def test_earliest_completion_ranking_exact_key() -> None:
    offers = {
        "A": _offer("A", travel=10, completion=30),
        "B": _offer("B", travel=20, completion=25),
        "C": _offer("C", travel=15, completion=25),
    }
    request = _request(tuple(offers), travel={key: value.travel_minutes for key, value in offers.items()})
    result = _run(offers, request)
    assert [item.station_id for item in result.offers] == ["C", "B", "A"]


def test_shortest_travel_ranking_exact_key() -> None:
    offers = {
        "A": _offer("A", travel=10, completion=30),
        "B": _offer("B", travel=5, completion=40),
        "C": _offer("C", travel=5, completion=35),
    }
    request = _request(
        tuple(offers),
        policy=NetworkPolicy.SHORTEST_TRAVEL,
        travel={key: value.travel_minutes for key, value in offers.items()},
    )
    assert [item.station_id for item in _run(offers, request).offers] == ["C", "B", "A"]


def test_multi_connector_request_returns_ac_and_dc_station_candidates() -> None:
    snapshot = NetworkSnapshotInput(
        0,
        (
            _state("ac", connector_type=ConnectorType.TYPE_2),
            _state("dc", connector_type=ConnectorType.CCS2),
        ),
    )
    request = replace(
        _request(("ac", "dc"), travel={"ac": 1, "dc": 1}),
        connector_capabilities=(
            VehicleConnectorCapability(ConnectorType.TYPE_2, 11.0),
            VehicleConnectorCapability(ConnectorType.CCS2, 50.0),
        ),
    )

    result = recommend_initial_network(snapshot, request, 5)

    assert {offer.station_id for offer in result.offers} == {"ac", "dc"}


def test_preferred_station_ranks_first_only_when_verified() -> None:
    feasible = {
        "A": _offer("A", travel=2, completion=10),
        "B": _offer("B", travel=8, completion=30),
    }
    request = _request(
        tuple(feasible),
        policy=NetworkPolicy.PREFERRED_STATION,
        preferred="B",
        travel={key: value.travel_minutes for key, value in feasible.items()},
    )
    assert [item.station_id for item in _run(feasible, request).offers] == ["B", "A"]
    infeasible = {
        **feasible,
        "B": _offer(
            "B",
            travel=8,
            completion=None,
            status=OfferStatus.PROVEN_INFEASIBLE,
            reason=OfferReason.CANDIDATE_PROVEN_INFEASIBLE,
        ),
    }
    assert [item.station_id for item in _run(infeasible, request).offers] == ["A"]


def test_station_id_is_final_tie_break() -> None:
    offers = {
        "station-b": _offer("station-b", travel=5, completion=20),
        "station-a": _offer("station-a", travel=5, completion=20),
    }
    request = _request(tuple(offers), travel={key: 5 for key in offers})
    assert [item.station_id for item in _run(offers, request).offers] == ["station-a", "station-b"]


def test_status_filter_diagnostics_and_empty_verified_result() -> None:
    mixed = {
        "A": _offer("A", travel=1, completion=15),
        "B": _offer(
            "B",
            travel=2,
            completion=None,
            status=OfferStatus.PROVEN_INFEASIBLE,
            reason=OfferReason.CANDIDATE_PROVEN_INFEASIBLE,
        ),
        "C": _offer(
            "C",
            travel=3,
            completion=None,
            status=OfferStatus.UNRESOLVED,
            reason=OfferReason.TIME_LIMIT_UNRESOLVED,
        ),
    }
    request = _request(tuple(mixed), travel={key: value.travel_minutes for key, value in mixed.items()})
    result = _run(mixed, request)
    assert [item.station_id for item in result.offers] == ["A"]
    assert [(item.station_id, item.status, item.reason_code) for item in result.diagnostics] == [
        ("A", OfferStatus.VERIFIED_FEASIBLE, None),
        ("B", OfferStatus.PROVEN_INFEASIBLE, OfferReason.CANDIDATE_PROVEN_INFEASIBLE),
        ("C", OfferStatus.UNRESOLVED, OfferReason.TIME_LIMIT_UNRESOLVED),
    ]
    assert [
        (
            item.optimization_status,
            item.verification_status,
            item.highest_proven_stage,
        )
        for item in result.diagnostics
    ] == [
        (
            OptimizationStatus.OPTIMAL,
            VerificationStatus.PASS,
            OfferProofStage.CANONICAL_SOLUTION,
        ),
        (
            OptimizationStatus.INFEASIBLE,
            VerificationStatus.NOT_RUN,
            OfferProofStage.CANDIDATE_SERVICE,
        ),
        (
            OptimizationStatus.TIME_LIMIT,
            VerificationStatus.NOT_RUN,
            OfferProofStage.PROTECTED_FEASIBILITY,
        ),
    ]
    empty = _run(
        {key: value for key, value in mixed.items() if key != "A"}, _request(("B", "C"), travel={"B": 2, "C": 3})
    )
    assert empty.offers == ()
    assert [item.station_id for item in empty.diagnostics] == ["B", "C"]
    assert empty.result_reason is None


@pytest.mark.parametrize(("k", "expected"), [(1, ["A"]), (2, ["A", "B"]), (5, ["A", "B", "C"])])
def test_top_k_and_fewer_than_k(k: int, expected: list[str]) -> None:
    offers = {
        "A": _offer("A", travel=1, completion=10),
        "B": _offer("B", travel=2, completion=20),
        "C": _offer("C", travel=3, completion=30),
    }
    request = _request(tuple(offers), travel={key: value.travel_minutes for key, value in offers.items()})
    assert [item.station_id for item in _run(offers, request, k=k).offers] == expected


def test_exact_offer_objects_pass_through_and_snapshot_is_not_mutated() -> None:
    offer = _offer("A", travel=5, completion=20)
    state = _state("A")
    snapshot = NetworkSnapshotInput(0, (state,))
    before = deepcopy(snapshot)
    request = _request(("A",), travel={"A": 5})
    result = recommend_initial_network(snapshot, request, 1, _evaluator=_fixture_evaluator({"A": offer}))
    assert result.offers[0] is offer
    assert result.offers[0].candidate_assignment is offer.candidate_assignment
    assert result.offers[0].candidate_charging_slices is offer.candidate_charging_slices
    assert snapshot == before


def test_coordinator_integrates_with_real_m3_3_1_evaluator() -> None:
    state = _state("A")
    snapshot = NetworkSnapshotInput(0, (state,))
    before = deepcopy(snapshot)
    result = recommend_initial_network(snapshot, _request(("A",), travel={"A": 5}), 1)
    assert len(result.offers) == 1
    assert result.offers[0].status is OfferStatus.VERIFIED_FEASIBLE
    assert result.diagnostics[0].verification_status is VerificationStatus.PASS
    assert snapshot == before


@pytest.mark.parametrize("invalid_k", [0, -1, True])
def test_invalid_k_fails_before_evaluator(invalid_k: int) -> None:
    snapshot = NetworkSnapshotInput(0, (_state("A"),))
    request = _request(("A",), travel={"A": 5})

    def forbidden(_eligible: EligibleStation, _request: InitialNetworkRequest) -> StationOffer:
        raise AssertionError("evaluator must not be called")

    with pytest.raises(NetworkOfferInputError):
        recommend_initial_network(snapshot, request, invalid_k, _evaluator=forbidden)


@pytest.mark.parametrize("case", ["k", "time", "allowed", "travel"])
def test_whole_request_validation_fails_before_any_evaluator_call(case: str) -> None:
    state = _state("A")
    snapshot = NetworkSnapshotInput(0, (state,))
    request = _request(("A",), travel={"A": 5})
    k = 1
    if case == "k":
        k = 0
    elif case == "time":
        snapshot = NetworkSnapshotInput(1, (state,))
    elif case == "allowed":
        request = replace(request, allowed_station_ids=("unknown",))
    else:
        request = replace(request, travel_times=())

    def forbidden(_eligible: EligibleStation, _request: InitialNetworkRequest) -> StationOffer:
        raise AssertionError("evaluator must not be called")

    with pytest.raises(NetworkOfferInputError):
        recommend_initial_network(snapshot, request, k, _evaluator=forbidden)


def test_unexpected_evaluator_exception_is_not_converted_to_empty_result() -> None:
    snapshot = NetworkSnapshotInput(0, (_state("A"),))
    request = _request(("A",), travel={"A": 5})

    def broken(_eligible: EligibleStation, _request: InitialNetworkRequest) -> StationOffer:
        raise RuntimeError("programming failure")

    with pytest.raises(RuntimeError, match="programming failure"):
        recommend_initial_network(snapshot, request, 1, _evaluator=broken)
