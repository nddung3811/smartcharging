"""Opt-in economic ranking over complete canonical M3.3 initial offers."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING

from src.verified_charging.economics.models import EconomicComparisonContext, EconomicRankingResult, TariffSchedule
from src.verified_charging.economics.ranking import rank_verified_offers_by_cost
from src.verified_charging.network_offers.coordinator import StationEvaluator, recommend_initial_network

if TYPE_CHECKING:
    from src.verified_charging.network_offers.contracts import (
        InitialNetworkRequest,
        NetworkRecommendationResult,
        NetworkSnapshotInput,
        StationOffer,
    )


@dataclass(frozen=True, slots=True)
class CostAwareNetworkRecommendationResult:
    """M5-owned evidence around an unchanged, nonbinding M3.3 recommendation."""

    canonical_result: NetworkRecommendationResult
    economic_ranking: EconomicRankingResult
    offers: tuple[StationOffer, ...]


def recommend_initial_network_cost_aware(
    snapshot: NetworkSnapshotInput,
    request: InitialNetworkRequest,
    k: int,
    *,
    tariffs_by_station: Mapping[str, TariffSchedule],
    expected_currency: str,
    _evaluator: StationEvaluator | None = None,
) -> CostAwareNetworkRecommendationResult:
    """Rank all canonical verified alternatives by cost only when comparable.

    The M3.3 rolling evaluator remains the physical/runtime authority.  This
    wrapper deliberately evaluates the full eligible set before applying top-k,
    so M5 never calls a truncated comparison set a network-wide economic rank.
    """
    if not expected_currency:
        raise ValueError("expected currency must not be empty")
    if isinstance(k, bool) or not isinstance(k, int) or k <= 0:
        # Preserve the legacy input error and its before-evaluation boundary.
        recommend_initial_network(snapshot, request, k, _evaluator=_evaluator)
        raise AssertionError("legacy k validation must raise")

    full_result = recommend_initial_network(
        snapshot,
        request,
        max(1, len(snapshot.stations)),
        _evaluator=_evaluator,
    )
    ranking = rank_verified_offers_by_cost(
        full_result.offers,
        tariffs_by_station=tariffs_by_station,
        context=EconomicComparisonContext(expected_currency, request.policy.value),
    )
    economic_or_canonical = tuple(item.offer for item in ranking.offers)
    canonical_result = full_result.__class__(full_result.offers[:k], full_result.diagnostics, full_result.result_reason)
    return CostAwareNetworkRecommendationResult(canonical_result, ranking, economic_or_canonical[:k])
