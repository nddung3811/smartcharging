from __future__ import annotations

from copy import deepcopy
from decimal import Decimal

from src.verified_charging.domain.charging import Charger, ConnectorType, Station
from src.verified_charging.economics import (
    EconomicInputProvenance,
    EconomicRankingStatus,
    TariffSchedule,
    TariffWindow,
    recommend_initial_network_cost_aware,
)
from src.verified_charging.network_offers.contracts import (
    EligibleStation,
    InitialNetworkRequest,
    NetworkPolicy,
    NetworkSnapshotInput,
    OfferProofStage,
    OfferReason,
    OfferSolverMetadata,
    OfferStatus,
    StationOffer,
    StationTravelTime,
)
from src.verified_charging.network_offers.coordinator import recommend_initial_network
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


def _state(station_id: str) -> StationRuntimeState:
    return StationRuntimeState(
        0,
        Station(station_id, 100.0, [Charger(f"{station_id}-c", ConnectorType.CCS2, 60.0)]),
        (),
        ReferencePlan.empty(),
        PlanSource.NONE,
        GuaranteeStatus.NONE,
        (),
        0,
        RollingOptimizationConfig(15, 60),
    )


def _request(stations: tuple[str, ...]) -> InitialNetworkRequest:
    return InitialNetworkRequest(
        "candidate",
        0,
        "origin",
        ConnectorType.CCS2,
        5.0,
        50.0,
        60,
        None,
        None,
        NetworkPolicy.EARLIEST_COMPLETION,
        tuple(StationTravelTime(station_id, index + 1) for index, station_id in enumerate(stations)),
        5.0,
    )


def _offer(station_id: str, travel: int, status: OfferStatus = OfferStatus.VERIFIED_FEASIBLE) -> StationOffer:
    feasible = status is OfferStatus.VERIFIED_FEASIBLE
    charger_id = f"{station_id}-c"
    assignment = SessionAssignment("candidate", station_id, charger_id, travel) if feasible else None
    slices = (ChargingSlice("candidate", station_id, charger_id, travel, travel + 15, 20.0),) if feasible else ()
    reason = (
        OfferReason.CANDIDATE_PROVEN_INFEASIBLE
        if status is OfferStatus.PROVEN_INFEASIBLE
        else OfferReason.TIME_LIMIT_UNRESOLVED
    )
    optimization_status = (
        OptimizationStatus.OPTIMAL
        if feasible
        else OptimizationStatus.INFEASIBLE
        if status is OfferStatus.PROVEN_INFEASIBLE
        else OptimizationStatus.TIME_LIMIT
    )
    verification = VerificationStatus.PASS if feasible else VerificationStatus.NOT_RUN
    proof = OfferProofStage.CANONICAL_SOLUTION if feasible else OfferProofStage.CANDIDATE_SERVICE
    return StationOffer(
        station_id,
        status,
        None if feasible else reason,
        travel,
        travel,
        assignment,
        slices,
        charger_id if feasible else None,
        travel if feasible else None,
        travel + 15 if feasible else None,
        optimization_status,
        verification,
        proof,
        OfferSolverMetadata("fixture", proof, 1, 5.0),
    )


def _evaluator(offers: dict[str, StationOffer]):
    def evaluate(eligible: EligibleStation, _request: InitialNetworkRequest) -> StationOffer:
        return offers[eligible.state.station.id]

    return evaluate


def _tariff(price: str, currency: str = "TEST") -> TariffSchedule:
    return TariffSchedule(currency, (TariffWindow(0, 120, Decimal(price)),), EconomicInputProvenance.PURE_SYNTHETIC)


def _run(offers: dict[str, StationOffer], tariffs: dict[str, TariffSchedule], *, k: int = 2):
    stations = tuple(offers)
    return recommend_initial_network_cost_aware(
        NetworkSnapshotInput(0, tuple(_state(station_id) for station_id in stations)),
        _request(stations),
        k,
        tariffs_by_station=tariffs,
        expected_currency="TEST",
        _evaluator=_evaluator(offers),
    )


def test_legacy_network_entry_remains_unchanged_without_economics() -> None:
    offers = {"A": _offer("A", 1), "B": _offer("B", 2)}
    snapshot = NetworkSnapshotInput(0, (_state("A"), _state("B")))
    request = _request(("A", "B"))
    before = recommend_initial_network(snapshot, request, 2, _evaluator=_evaluator(offers))
    economic = _run(offers, {"A": _tariff("2"), "B": _tariff("1")})
    after = recommend_initial_network(snapshot, request, 2, _evaluator=_evaluator(offers))
    assert before == after == economic.canonical_result


def test_cheaper_verified_offer_ranks_first_and_remains_nonbinding() -> None:
    offers = {"A": _offer("A", 1), "B": _offer("B", 2)}
    result = _run(offers, {"A": _tariff("2"), "B": _tariff("1")})
    assert result.economic_ranking.status is EconomicRankingStatus.APPLIED
    assert [item.station_id for item in result.offers] == ["B", "A"]
    assert result.offers[0] is offers["B"]


def test_infeasible_and_unresolved_stations_never_enter_economic_ranking() -> None:
    offers = {
        "A": _offer("A", 1),
        "B": _offer("B", 2, OfferStatus.PROVEN_INFEASIBLE),
        "C": _offer("C", 3, OfferStatus.UNRESOLVED),
    }
    result = _run(offers, {"A": _tariff("10"), "B": _tariff("0"), "C": _tariff("0")}, k=3)
    assert [item.station_id for item in result.offers] == ["A"]
    assert result.economic_ranking.status is EconomicRankingStatus.NOT_APPLICABLE
    assert [item.station_id for item in result.canonical_result.diagnostics] == ["A", "B", "C"]


def test_missing_or_incomparable_tariffs_preserve_canonical_order() -> None:
    offers = {"A": _offer("A", 1), "B": _offer("B", 2)}
    missing = _run(offers, {"A": _tariff("1")})
    mismatch = _run(offers, {"A": _tariff("1"), "B": _tariff("1", "OTHER")})
    assert missing.economic_ranking.status is EconomicRankingStatus.UNAVAILABLE
    assert mismatch.economic_ranking.status is EconomicRankingStatus.UNAVAILABLE
    assert [item.station_id for item in missing.offers] == ["A", "B"]
    assert [item.station_id for item in mismatch.offers] == ["A", "B"]


def test_equal_cost_keeps_canonical_rank_and_snapshot_is_not_mutated() -> None:
    offers = {"A": _offer("A", 1), "B": _offer("B", 2)}
    snapshot = NetworkSnapshotInput(0, (_state("A"), _state("B")))
    before = deepcopy(snapshot)
    result = recommend_initial_network_cost_aware(
        snapshot,
        _request(("A", "B")),
        2,
        tariffs_by_station={"A": _tariff("1"), "B": _tariff("1")},
        expected_currency="TEST",
        _evaluator=_evaluator(offers),
    )
    assert [item.station_id for item in result.offers] == ["A", "B"]
    assert snapshot == before
