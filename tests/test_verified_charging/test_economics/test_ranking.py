from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from decimal import Decimal

import pytest

from src.verified_charging.domain.charging import Charger, ConnectorType, Station
from src.verified_charging.economics import (
    CostComponentStatus,
    DemandChargeInput,
    EconomicComparisonContext,
    EconomicComparisonScope,
    EconomicInputProvenance,
    EconomicOfferComparisonStatus,
    EconomicRankingInputError,
    EconomicRankingResult,
    EconomicRankingStatus,
    EconomicRankingUnavailableReason,
    TariffSchedule,
    TariffWindow,
    rank_verified_offers_by_cost,
)
from src.verified_charging.network_offers.contracts import (
    EligibleStation,
    InitialNetworkRequest,
    NetworkPolicy,
    OfferProofStage,
    OfferReason,
    OfferSolverMetadata,
    OfferStatus,
    StationOffer,
)
from src.verified_charging.network_offers.station_evaluator import evaluate_station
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

_CONTEXT = EconomicComparisonContext("TEST_CURRENCY", NetworkPolicy.EARLIEST_COMPLETION)


def _offer(
    station_id: str,
    *,
    start: int = 0,
    end: int = 60,
    power_kw: float = 60.0,
    status: OfferStatus = OfferStatus.VERIFIED_FEASIBLE,
    reason: OfferReason | None = None,
    optimization_status: OptimizationStatus | None = None,
) -> StationOffer:
    feasible = status is OfferStatus.VERIFIED_FEASIBLE
    charger_id = f"{station_id}-charger"
    assignment = SessionAssignment("candidate", station_id, charger_id, start) if feasible else None
    slices = (ChargingSlice("candidate", station_id, charger_id, start, end, power_kw),) if feasible else ()
    if optimization_status is None:
        optimization_status = (
            OptimizationStatus.OPTIMAL
            if feasible
            else OptimizationStatus.INFEASIBLE
            if status is OfferStatus.PROVEN_INFEASIBLE
            else OptimizationStatus.TIME_LIMIT
        )
    verification_status = VerificationStatus.PASS if feasible else VerificationStatus.NOT_RUN
    proof_stage = (
        OfferProofStage.CANONICAL_SOLUTION
        if feasible
        else OfferProofStage.CANDIDATE_SERVICE
        if status is OfferStatus.PROVEN_INFEASIBLE
        else OfferProofStage.PROTECTED_FEASIBILITY
    )
    return StationOffer(
        station_id=station_id,
        status=status,
        reason_code=reason,
        travel_minutes=start,
        arrival_minute=start,
        candidate_assignment=assignment,
        candidate_charging_slices=slices,
        planned_charger_id=charger_id if feasible else None,
        charging_start_minute=start if feasible else None,
        completion_minute=end if feasible else None,
        optimization_status=optimization_status,
        verification_status=verification_status,
        highest_proven_stage=proof_stage,
        solver_metadata=OfferSolverMetadata("fixture", proof_stage, 1, 5.0),
    )


def _tariff(
    price: str,
    *,
    currency: str = "TEST_CURRENCY",
    provenance: EconomicInputProvenance = EconomicInputProvenance.PURE_SYNTHETIC,
    start: int = 0,
    end: int = 24 * 60,
) -> TariffSchedule:
    return TariffSchedule(
        currency,
        (TariffWindow(start, end, Decimal(price)),),
        provenance,
    )


def _station_ids(result: EconomicRankingResult) -> list[str]:
    return [item.offer.station_id for item in result.offers]


def test_lower_decimal_total_cost_ranks_first() -> None:
    canonical = (_offer("station-a"), _offer("station-b"))
    result = rank_verified_offers_by_cost(
        canonical,
        tariffs_by_station={"station-a": _tariff("0.20"), "station-b": _tariff("0.10")},
        context=_CONTEXT,
    )

    assert result.status is EconomicRankingStatus.APPLIED
    assert result.ranking_applied is True
    assert _station_ids(result) == ["station-b", "station-a"]
    assert [item.evidence.total_cost for item in result.offers] == [Decimal("6.000"), Decimal("12.000")]
    assert [item.evidence.canonical_rank for item in result.offers] == [2, 1]
    assert [item.evidence.economic_rank for item in result.offers] == [1, 2]


def test_equal_total_cost_preserves_exact_canonical_order_without_extra_key() -> None:
    canonical = (_offer("station-z"), _offer("station-a"), _offer("station-m"))
    tariffs = {offer.station_id: _tariff("0.20") for offer in canonical}

    result = rank_verified_offers_by_cost(canonical, tariffs_by_station=tariffs, context=_CONTEXT)

    assert _station_ids(result) == ["station-z", "station-a", "station-m"]
    assert [item.evidence.canonical_rank for item in result.offers] == [1, 2, 3]
    assert [item.evidence.economic_rank for item in result.offers] == [1, 2, 3]


@pytest.mark.parametrize(
    ("offer", "expected_status"),
    [
        (
            _offer(
                "station-a",
                status=OfferStatus.PROVEN_INFEASIBLE,
                reason=OfferReason.CANDIDATE_PROVEN_INFEASIBLE,
            ),
            OfferStatus.PROVEN_INFEASIBLE,
        ),
        (
            _offer(
                "station-a",
                status=OfferStatus.UNRESOLVED,
                reason=OfferReason.TIME_LIMIT_UNRESOLVED,
                optimization_status=OptimizationStatus.TIME_LIMIT,
            ),
            OfferStatus.UNRESOLVED,
        ),
        (
            _offer(
                "station-a",
                status=OfferStatus.UNRESOLVED,
                reason=OfferReason.INVALID_SOLVER_RESULT,
                optimization_status=OptimizationStatus.INVALID_RESULT,
            ),
            OfferStatus.UNRESOLVED,
        ),
        (
            _offer(
                "station-a",
                status=OfferStatus.UNRESOLVED,
                reason=OfferReason.SOLVER_ERROR,
                optimization_status=OptimizationStatus.ERROR,
            ),
            OfferStatus.UNRESOLVED,
        ),
    ],
)
def test_non_verified_outcomes_are_rejected_without_reinterpretation(
    offer: StationOffer,
    expected_status: OfferStatus,
) -> None:
    before = deepcopy(offer)
    with pytest.raises(EconomicRankingInputError, match="only VERIFIED_FEASIBLE"):
        rank_verified_offers_by_cost(
            (offer,),
            tariffs_by_station={offer.station_id: _tariff("0.10")},
            context=_CONTEXT,
        )
    assert offer == before
    assert offer.status is expected_status


@pytest.mark.parametrize(
    "offer",
    [
        replace(_offer("station-a"), candidate_assignment=None),
        replace(_offer("station-a"), candidate_charging_slices=()),
        replace(_offer("station-a"), verification_status=VerificationStatus.FAIL),
    ],
)
def test_verified_status_without_exact_passed_allocation_is_rejected(offer: StationOffer) -> None:
    with pytest.raises(EconomicRankingInputError):
        rank_verified_offers_by_cost(
            (offer,),
            tariffs_by_station={offer.station_id: _tariff("0.10")},
            context=_CONTEXT,
        )


def test_missing_tariff_preserves_canonical_order_without_artificial_cost() -> None:
    canonical = (_offer("station-a"), _offer("station-b"))
    result = rank_verified_offers_by_cost(
        canonical,
        tariffs_by_station={"station-a": _tariff("0.20")},
        context=_CONTEXT,
    )

    assert result.status is EconomicRankingStatus.UNAVAILABLE
    assert result.ranking_applied is False
    assert _station_ids(result) == ["station-a", "station-b"]
    assert result.offers[0].evidence.total_cost == Decimal("12.000")
    assert result.offers[1].evidence.total_cost is None
    assert result.offers[1].evidence.unavailable_reason is EconomicRankingUnavailableReason.TARIFF_NOT_SUPPLIED
    assert all(item.evidence.economic_rank is None for item in result.offers)


def test_mixed_comparability_makes_whole_set_unavailable_and_preserves_order() -> None:
    canonical = (_offer("station-expensive"), _offer("station-missing"), _offer("station-cheap"))
    result = rank_verified_offers_by_cost(
        canonical,
        tariffs_by_station={
            "station-expensive": _tariff("0.30"),
            "station-cheap": _tariff("0.10"),
        },
        context=_CONTEXT,
    )

    assert _station_ids(result) == ["station-expensive", "station-missing", "station-cheap"]
    assert [item.evidence.comparison_status for item in result.offers] == [
        EconomicOfferComparisonStatus.COMPARABLE,
        EconomicOfferComparisonStatus.UNAVAILABLE,
        EconomicOfferComparisonStatus.COMPARABLE,
    ]
    assert result.ranking_applied is False
    assert all(item.evidence.economic_rank is None for item in result.offers)


def test_tariff_gap_and_currency_mismatch_are_explicit_unavailable_evidence() -> None:
    canonical = (_offer("station-a", start=30, end=60), _offer("station-b"))
    result = rank_verified_offers_by_cost(
        canonical,
        tariffs_by_station={
            "station-a": _tariff("0.10", start=0, end=30),
            "station-b": _tariff("0.10", currency="OTHER_CURRENCY"),
        },
        context=_CONTEXT,
    )

    assert result.unavailable_reasons == (
        EconomicRankingUnavailableReason.TARIFF_COVERAGE_GAP,
        EconomicRankingUnavailableReason.CURRENCY_MISMATCH,
    )
    assert _station_ids(result) == ["station-a", "station-b"]


@pytest.mark.parametrize("provenance", tuple(EconomicInputProvenance))
def test_each_input_provenance_is_preserved_without_upgrade(provenance: EconomicInputProvenance) -> None:
    canonical = (_offer("station-a"), _offer("station-b"))
    result = rank_verified_offers_by_cost(
        canonical,
        tariffs_by_station={
            "station-a": _tariff("0.10", provenance=provenance),
            "station-b": _tariff("0.20", provenance=provenance),
        },
        context=_CONTEXT,
    )

    assert all(item.evidence.input_provenance == (provenance,) for item in result.offers)


def test_optional_demand_cost_is_used_only_when_explicitly_supplied_for_all() -> None:
    canonical = (
        _offer("station-high-peak", end=60, power_kw=60.0),
        _offer("station-low-peak", end=120, power_kw=30.0),
    )
    tariffs = {offer.station_id: _tariff("0.20") for offer in canonical}
    energy_only = rank_verified_offers_by_cost(canonical, tariffs_by_station=tariffs, context=_CONTEXT)
    assert _station_ids(energy_only) == ["station-high-peak", "station-low-peak"]
    assert all(
        item.evidence.evaluation is not None
        and item.evidence.evaluation.peak.cost_status is CostComponentStatus.DISABLED
        for item in energy_only.offers
    )

    coefficient = DemandChargeInput(
        "TEST_CURRENCY",
        Decimal("1"),
        EconomicInputProvenance.PURE_SYNTHETIC,
    )
    with_demand = rank_verified_offers_by_cost(
        canonical,
        tariffs_by_station=tariffs,
        context=_CONTEXT,
        demand_charges_by_station={offer.station_id: coefficient for offer in canonical},
    )
    assert _station_ids(with_demand) == ["station-low-peak", "station-high-peak"]
    assert [item.evidence.total_cost for item in with_demand.offers] == [Decimal("42.000"), Decimal("72.000")]


def test_partial_explicit_demand_mapping_makes_whole_set_unavailable() -> None:
    canonical = (_offer("station-a"), _offer("station-b"))
    coefficient = DemandChargeInput(
        "TEST_CURRENCY",
        Decimal("1"),
        EconomicInputProvenance.PURE_SYNTHETIC,
    )
    result = rank_verified_offers_by_cost(
        canonical,
        tariffs_by_station={offer.station_id: _tariff("0.20") for offer in canonical},
        context=_CONTEXT,
        demand_charges_by_station={"station-a": coefficient},
    )

    assert result.status is EconomicRankingStatus.UNAVAILABLE
    assert _station_ids(result) == ["station-a", "station-b"]
    assert (
        result.offers[1].evidence.unavailable_reason is EconomicRankingUnavailableReason.DEMAND_COEFFICIENT_NOT_SUPPLIED
    )


def test_repeated_ranking_is_deterministic_and_does_not_mutate_inputs() -> None:
    canonical = (_offer("station-a"), _offer("station-b"))
    tariffs = {"station-a": _tariff("0.20"), "station-b": _tariff("0.10")}
    offers_before = deepcopy(canonical)
    tariffs_before = deepcopy(tariffs)

    first = rank_verified_offers_by_cost(canonical, tariffs_by_station=tariffs, context=_CONTEXT)
    second = rank_verified_offers_by_cost(canonical, tariffs_by_station=tariffs, context=_CONTEXT)

    assert first == second
    assert canonical == offers_before
    assert tariffs == tariffs_before
    assert [item.offer is canonical[item.evidence.canonical_rank - 1] for item in first.offers] == [True, True]


def test_empty_and_singleton_sets_do_not_claim_an_economic_advantage() -> None:
    empty = rank_verified_offers_by_cost((), tariffs_by_station={}, context=_CONTEXT)
    singleton_offer = _offer("station-a")
    singleton = rank_verified_offers_by_cost(
        (singleton_offer,),
        tariffs_by_station={"station-a": _tariff("0.10")},
        context=_CONTEXT,
    )

    assert empty.status is singleton.status is EconomicRankingStatus.NOT_APPLICABLE
    assert empty.context.scope is EconomicComparisonScope.CALLER_SUPPLIED_VERIFIED_OFFERS
    assert empty.comparison_size == 0 and empty.offers == ()
    assert singleton.comparison_size == 1
    assert singleton.offers[0].offer is singleton_offer
    assert singleton.offers[0].evidence.economic_rank is None


def test_real_canonical_m3_verified_offer_is_consumed_without_runtime_mutation() -> None:
    state = StationRuntimeState(
        0,
        Station("real-station", 100.0, [Charger("real-charger", ConnectorType.CCS2, 60.0)]),
        (),
        ReferencePlan.empty(),
        PlanSource.NONE,
        GuaranteeStatus.NONE,
        (),
        0,
        RollingOptimizationConfig(15, 60),
    )
    request = InitialNetworkRequest(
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
        (),
        10.0,
    )
    offer = evaluate_station(EligibleStation(state, 0, 0), request)
    state_before = deepcopy(state)
    offer_before = deepcopy(offer)

    result = rank_verified_offers_by_cost(
        (offer,),
        tariffs_by_station={"real-station": _tariff("0.20")},
        context=_CONTEXT,
    )

    assert offer.status is OfferStatus.VERIFIED_FEASIBLE
    assert result.offers[0].evidence.evaluation is not None
    assert result.offers[0].evidence.evaluation.status is CostComponentStatus.EVALUATED
    assert state == state_before
    assert offer == offer_before
