"""Deterministic M3.3.2 coordinator for initial network recommendations."""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

from src.verified_charging.network_offers.contracts import (
    EligibleStation,
    InitialNetworkRequest,
    NetworkOfferInputError,
    NetworkPolicy,
    NetworkRecommendationResult,
    NetworkResultReason,
    NetworkSnapshotInput,
    OfferStatus,
    RerouteNetworkRequest,
    StationDiagnostic,
    StationOffer,
)
from src.verified_charging.network_offers.station_evaluator import evaluate_station
from src.verified_charging.network_offers.validation import validate_and_prepare_reroute, validate_and_select_stations

StationEvaluator = Callable[[EligibleStation, InitialNetworkRequest], StationOffer]
_MAX_CONCURRENT_STATION_SOLVES = 2


def recommend_initial_network(
    snapshot: NetworkSnapshotInput,
    request: InitialNetworkRequest,
    k: int,
    *,
    _evaluator: StationEvaluator | None = None,
) -> NetworkRecommendationResult:
    """Evaluate every eligible station, then rank exact verified offers."""
    _validate_k(k)
    eligible_stations = validate_and_select_stations(snapshot, request)
    return _coordinate(eligible_stations, request, k, _evaluator)


def recommend_disrupted_session_reroute(
    snapshot: NetworkSnapshotInput,
    request: RerouteNetworkRequest,
    k: int,
    *,
    _evaluator: StationEvaluator | None = None,
) -> NetworkRecommendationResult:
    """Recommend verified targets for one authoritative DISRUPTED session."""
    _validate_k(k)
    evaluation_request, eligible_stations = validate_and_prepare_reroute(snapshot, request)
    if not eligible_stations:
        return NetworkRecommendationResult((), (), NetworkResultReason.NO_ELIGIBLE_TARGET_STATION)
    return _coordinate(eligible_stations, evaluation_request, k, _evaluator)


def _validate_k(k: int) -> None:
    if isinstance(k, bool) or not isinstance(k, int) or k <= 0:
        raise NetworkOfferInputError("k must be a positive integer")


def _coordinate(
    eligible_stations: tuple[EligibleStation, ...],
    request: InitialNetworkRequest,
    k: int,
    evaluator_override: StationEvaluator | None,
) -> NetworkRecommendationResult:
    evaluator = evaluator_override or evaluate_station
    if evaluator_override is None and len(eligible_stations) > 1:
        # Each production evaluation builds an independent CVXPY model and
        # reads an immutable station snapshot. HiGHS uses native worker
        # resources, so one worker per station can consume every station's
        # fixed solver budget before an incumbent is found. Keep bounded
        # parallelism; every station retains its own unchanged budget.
        with ThreadPoolExecutor(max_workers=min(len(eligible_stations), _MAX_CONCURRENT_STATION_SOLVES)) as executor:
            station_results = tuple(
                executor.map(lambda eligible: _evaluate_one(evaluator, eligible, request), eligible_stations)
            )
    else:
        station_results = tuple(_evaluate_one(evaluator, eligible, request) for eligible in eligible_stations)
    diagnostics = tuple(_diagnostic(result) for result in station_results)
    verified = tuple(result for result in station_results if result.status is OfferStatus.VERIFIED_FEASIBLE)
    ranked = _rank_verified(verified, request)
    return NetworkRecommendationResult(ranked[:k], diagnostics, None)


def _evaluate_one(
    evaluator: StationEvaluator,
    eligible: EligibleStation,
    request: InitialNetworkRequest,
) -> StationOffer:
    result = evaluator(eligible, request)
    if (
        result.station_id != eligible.state.station.id
        or result.travel_minutes != eligible.travel_minutes
        or result.arrival_minute != eligible.arrival_minute
    ):
        raise RuntimeError("station evaluator returned mismatched station identity")
    return result


def _diagnostic(offer: StationOffer) -> StationDiagnostic:
    return StationDiagnostic(
        offer.station_id,
        offer.status,
        offer.reason_code,
        offer.optimization_status,
        offer.verification_status,
        offer.highest_proven_stage,
    )


def _rank_verified(
    offers: tuple[StationOffer, ...],
    request: InitialNetworkRequest,
) -> tuple[StationOffer, ...]:
    for offer in offers:
        if offer.completion_minute is None:
            raise RuntimeError("verified station offer must have completion_minute")
    if request.policy is NetworkPolicy.EARLIEST_COMPLETION:
        return tuple(
            sorted(
                offers,
                key=lambda offer: (
                    _completion(offer),
                    offer.travel_minutes,
                    offer.station_id,
                ),
            )
        )
    if request.policy is NetworkPolicy.SHORTEST_TRAVEL:
        return tuple(
            sorted(
                offers,
                key=lambda offer: (
                    offer.travel_minutes,
                    _completion(offer),
                    offer.station_id,
                ),
            )
        )
    preferred = request.preferred_station_id
    if preferred is None:
        raise RuntimeError("validated preferred-station policy lacks preferred station")
    return tuple(
        sorted(
            offers,
            key=lambda offer: (
                0 if offer.station_id == preferred else 1,
                _completion(offer),
                offer.travel_minutes,
                offer.station_id,
            ),
        )
    )


def _completion(offer: StationOffer) -> int:
    if offer.completion_minute is None:
        raise RuntimeError("verified station offer must have completion_minute")
    return offer.completion_minute
