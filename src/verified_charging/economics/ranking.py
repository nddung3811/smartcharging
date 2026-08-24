"""Opt-in M5.2 ranking over exact canonical M3 verified offers."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import replace
from decimal import Decimal
from typing import TYPE_CHECKING

from src.verified_charging.economics.evaluator import evaluate_operating_cost
from src.verified_charging.economics.models import (
    CostComponentStatus,
    CostUnavailableReason,
    DemandChargeInput,
    EconomicallyRankedOffer,
    EconomicComparisonContext,
    EconomicComparisonScope,
    EconomicInputProvenance,
    EconomicOfferComparisonStatus,
    EconomicOfferEvidence,
    EconomicRankingResult,
    EconomicRankingStatus,
    EconomicRankingUnavailableReason,
    OperatingCostEvaluation,
    TariffSchedule,
)

if TYPE_CHECKING:
    from src.verified_charging.network_offers.contracts import StationOffer


class EconomicRankingInputError(ValueError):
    """Input is not an exact canonical VERIFIED_FEASIBLE comparison set."""


def rank_verified_offers_by_cost(
    canonical_offers: Iterable[StationOffer],
    *,
    tariffs_by_station: Mapping[str, TariffSchedule],
    context: EconomicComparisonContext,
    demand_charges_by_station: Mapping[str, DemandChargeInput] | None = None,
) -> EconomicRankingResult:
    """Attach evidence and rank only when the complete supplied set is comparable."""
    offers = tuple(canonical_offers)
    _validate_context(context)
    _validate_canonical_offers(offers)

    ranked_offers = tuple(
        EconomicallyRankedOffer(
            offer,
            _evaluate_offer(
                offer,
                canonical_rank,
                tariffs_by_station,
                demand_charges_by_station,
                context,
            ),
        )
        for canonical_rank, offer in enumerate(offers, start=1)
    )

    if len(ranked_offers) < 2:
        return EconomicRankingResult(
            EconomicRankingStatus.NOT_APPLICABLE,
            False,
            context,
            len(ranked_offers),
            ranked_offers,
            (EconomicRankingUnavailableReason.INSUFFICIENT_ALTERNATIVES,),
        )

    unavailable_reasons = _unavailable_reasons(ranked_offers)
    if unavailable_reasons:
        return EconomicRankingResult(
            EconomicRankingStatus.UNAVAILABLE,
            False,
            context,
            len(ranked_offers),
            ranked_offers,
            unavailable_reasons,
        )

    economically_ordered = tuple(sorted(ranked_offers, key=_ranking_key))
    with_economic_rank = tuple(
        replace(item, evidence=replace(item.evidence, economic_rank=rank))
        for rank, item in enumerate(economically_ordered, start=1)
    )
    return EconomicRankingResult(
        EconomicRankingStatus.APPLIED,
        True,
        context,
        len(with_economic_rank),
        with_economic_rank,
        (),
    )


def _validate_context(context: EconomicComparisonContext) -> None:
    if context.scope is not EconomicComparisonScope.CALLER_SUPPLIED_VERIFIED_OFFERS:
        raise EconomicRankingInputError("unsupported economic comparison scope")


def _validate_canonical_offers(offers: tuple[StationOffer, ...]) -> None:
    station_ids: set[str] = set()
    request_ids: set[str] = set()
    for offer in offers:
        if offer.status.value != "VERIFIED_FEASIBLE":
            raise EconomicRankingInputError("economic ranking accepts only VERIFIED_FEASIBLE offers")
        if offer.verification_status.value != "PASS":
            raise EconomicRankingInputError("verified offer must retain verifier PASS evidence")
        if offer.candidate_assignment is None or not offer.candidate_charging_slices:
            raise EconomicRankingInputError("verified offer must contain its exact canonical allocation")
        if offer.station_id in station_ids:
            raise EconomicRankingInputError("economic comparison station IDs must be unique")
        station_ids.add(offer.station_id)
        request_ids.add(offer.candidate_assignment.request_id)
        if offer.candidate_assignment.station_id != offer.station_id:
            raise EconomicRankingInputError("candidate assignment station must match offer station")
        if any(
            charging_slice.station_id != offer.station_id
            or charging_slice.request_id != offer.candidate_assignment.request_id
            for charging_slice in offer.candidate_charging_slices
        ):
            raise EconomicRankingInputError("candidate charging slices must match the exact offer allocation")
    if len(request_ids) > 1:
        raise EconomicRankingInputError("economic comparison offers must belong to one request")


def _evaluate_offer(
    offer: StationOffer,
    canonical_rank: int,
    tariffs_by_station: Mapping[str, TariffSchedule],
    demand_charges_by_station: Mapping[str, DemandChargeInput] | None,
    context: EconomicComparisonContext,
) -> EconomicOfferEvidence:
    tariff = tariffs_by_station.get(offer.station_id)
    demand_charge = None if demand_charges_by_station is None else demand_charges_by_station.get(offer.station_id)
    if tariff is not None and tariff.currency != context.currency:
        return _unavailable_evidence(
            offer,
            canonical_rank,
            EconomicRankingUnavailableReason.CURRENCY_MISMATCH,
            input_provenance=_input_provenance(tariff, demand_charge),
        )
    if demand_charge is not None and demand_charge.currency != context.currency:
        return _unavailable_evidence(
            offer,
            canonical_rank,
            EconomicRankingUnavailableReason.CURRENCY_MISMATCH,
            input_provenance=_input_provenance(tariff, demand_charge),
        )
    if tariff is None:
        evaluation = evaluate_operating_cost(
            offer.candidate_charging_slices,
            tariff=None,
            demand_charge=demand_charge,
        )
        return _unavailable_evidence(
            offer,
            canonical_rank,
            EconomicRankingUnavailableReason.TARIFF_NOT_SUPPLIED,
            evaluation,
        )
    if demand_charges_by_station is not None and demand_charge is None:
        evaluation = evaluate_operating_cost(
            offer.candidate_charging_slices,
            tariff=tariff,
            demand_charge=None,
        )
        if evaluation.status is not CostComponentStatus.EVALUATED:
            return _unavailable_evidence(
                offer,
                canonical_rank,
                _ranking_reason(evaluation.unavailable_reason, evaluation.energy.unavailable_reason),
                evaluation,
            )
        return _unavailable_evidence(
            offer,
            canonical_rank,
            EconomicRankingUnavailableReason.DEMAND_COEFFICIENT_NOT_SUPPLIED,
            evaluation,
        )

    evaluation = evaluate_operating_cost(
        offer.candidate_charging_slices,
        tariff=tariff,
        demand_charge=demand_charge,
    )
    if evaluation.status is not CostComponentStatus.EVALUATED:
        return _unavailable_evidence(
            offer,
            canonical_rank,
            _ranking_reason(evaluation.unavailable_reason, evaluation.energy.unavailable_reason),
            evaluation,
        )
    if evaluation.currency != context.currency or evaluation.total_cost is None:
        return _unavailable_evidence(
            offer,
            canonical_rank,
            EconomicRankingUnavailableReason.CURRENCY_MISMATCH,
            evaluation,
        )
    return EconomicOfferEvidence(
        offer.station_id,
        canonical_rank,
        None,
        EconomicOfferComparisonStatus.COMPARABLE,
        evaluation.total_cost,
        evaluation.currency,
        evaluation,
        evaluation.input_provenance,
        None,
    )


def _unavailable_evidence(
    offer: StationOffer,
    canonical_rank: int,
    reason: EconomicRankingUnavailableReason,
    evaluation: OperatingCostEvaluation | None = None,
    input_provenance: tuple[EconomicInputProvenance, ...] = (),
) -> EconomicOfferEvidence:
    provenance = input_provenance if evaluation is None else evaluation.input_provenance
    return EconomicOfferEvidence(
        offer.station_id,
        canonical_rank,
        None,
        EconomicOfferComparisonStatus.UNAVAILABLE,
        None,
        None,
        evaluation,
        provenance,
        reason,
    )


def _input_provenance(
    tariff: TariffSchedule | None,
    demand_charge: DemandChargeInput | None,
) -> tuple[EconomicInputProvenance, ...]:
    values: list[EconomicInputProvenance] = []
    if tariff is not None:
        values.append(tariff.provenance)
    if demand_charge is not None and demand_charge.provenance not in values:
        values.append(demand_charge.provenance)
    return tuple(values)


def _ranking_reason(
    result_reason: CostUnavailableReason | None,
    energy_reason: CostUnavailableReason | None,
) -> EconomicRankingUnavailableReason:
    reason = energy_reason or result_reason
    mapping = {
        CostUnavailableReason.TARIFF_NOT_SUPPLIED: EconomicRankingUnavailableReason.TARIFF_NOT_SUPPLIED,
        CostUnavailableReason.TARIFF_COVERAGE_GAP: EconomicRankingUnavailableReason.TARIFF_COVERAGE_GAP,
        CostUnavailableReason.DEMAND_COEFFICIENT_NOT_SUPPLIED: (
            EconomicRankingUnavailableReason.DEMAND_COEFFICIENT_NOT_SUPPLIED
        ),
        CostUnavailableReason.ENERGY_COST_UNAVAILABLE: EconomicRankingUnavailableReason.ENERGY_COST_UNAVAILABLE,
    }
    if reason is None:
        return EconomicRankingUnavailableReason.ENERGY_COST_UNAVAILABLE
    return mapping[reason]


def _unavailable_reasons(
    offers: tuple[EconomicallyRankedOffer, ...],
) -> tuple[EconomicRankingUnavailableReason, ...]:
    reasons: list[EconomicRankingUnavailableReason] = []
    for item in offers:
        reason = item.evidence.unavailable_reason
        if reason is not None and reason not in reasons:
            reasons.append(reason)
    return tuple(reasons)


def _ranking_key(item: EconomicallyRankedOffer) -> tuple[Decimal, int]:
    total_cost = item.evidence.total_cost
    if total_cost is None:
        raise RuntimeError("comparable offer must contain Decimal total_cost")
    return total_cost, item.evidence.canonical_rank
