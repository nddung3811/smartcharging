"""Read-only deterministic Top-K baseline recommendation policies."""

from dataclasses import replace

from src.verified_charging.domain import (
    EVRequest,
    NetworkState,
    RecommendationReasonCode,
    StationRecommendation,
    TravelTimeMatrix,
)
from src.verified_charging.recommendation.models import BaselinePolicy, RecommendationOption
from src.verified_charging.recommendation.scheduling import find_best_candidate_for_station, station_arrival_minute


def recommend_top_k(
    state: NetworkState,
    request: EVRequest,
    travel_times: TravelTimeMatrix,
    policy: BaselinePolicy,
    k: int,
) -> tuple[RecommendationOption, ...]:
    """Return up to ``k`` feasible station options in deterministic policy order."""
    if k <= 0:
        raise ValueError("k must be positive")

    travel_minutes_by_station = _validated_travel_minutes(state, request, travel_times)
    reason_code = _reason_code_for(policy)
    options: list[RecommendationOption] = []

    for station_id in sorted(state.stations):
        station = state.stations[station_id]
        travel_minutes = travel_minutes_by_station[station_id]
        arrival_minute = station_arrival_minute(state, request, travel_minutes)
        candidate = find_best_candidate_for_station(state, request, station, arrival_minute)
        if candidate is None:
            continue

        recommendation = StationRecommendation(
            request_id=request.id,
            station_id=station.id,
            rank=1,
            estimated_travel_minutes=travel_minutes,
            estimated_wait_minutes=candidate.start_minute - arrival_minute,
            estimated_charge_minutes=candidate.end_minute - candidate.start_minute,
            estimated_finish_minute=candidate.end_minute,
            is_feasible=True,
            reason_codes=(reason_code,),
        )
        options.append(RecommendationOption(recommendation=recommendation, candidate_plan=candidate))

    ranked_options = _rank_options(state, options, policy)
    return tuple(
        RecommendationOption(
            recommendation=replace(option.recommendation, rank=rank), candidate_plan=option.candidate_plan
        )
        for rank, option in enumerate(ranked_options[:k], start=1)
    )


def station_load(state: NetworkState, station_id: str) -> int:
    """Count committed plans still relevant at the current simulation minute."""
    return sum(
        plan.station_id == station_id and plan.end_minute > state.current_minute for plan in state.committed_plans
    )


def _validated_travel_minutes(
    state: NetworkState, request: EVRequest, travel_times: TravelTimeMatrix
) -> dict[str, int]:
    origin_minutes = travel_times.minutes_by_origin.get(request.origin_id)
    if origin_minutes is None:
        raise ValueError("travel times must include the request origin")

    missing_station_ids = sorted(station_id for station_id in state.stations if station_id not in origin_minutes)
    if missing_station_ids:
        raise ValueError("travel times must include every station under consideration")

    return {station_id: origin_minutes[station_id] for station_id in state.stations}


def _reason_code_for(policy: BaselinePolicy) -> RecommendationReasonCode:
    if policy is BaselinePolicy.NEAREST_STATION:
        return RecommendationReasonCode.TRAVEL_TIME
    if policy is BaselinePolicy.LEAST_LOADED:
        return RecommendationReasonCode.CURRENT_LOAD
    if policy is BaselinePolicy.EARLIEST_COMPLETION:
        return RecommendationReasonCode.ESTIMATED_COMPLETION
    raise ValueError("policy must be an approved BaselinePolicy")


def _rank_options(
    state: NetworkState, options: list[RecommendationOption], policy: BaselinePolicy
) -> list[RecommendationOption]:
    if policy is BaselinePolicy.NEAREST_STATION:
        return sorted(
            options,
            key=lambda option: (
                option.recommendation.estimated_travel_minutes,
                option.recommendation.station_id,
            ),
        )
    if policy is BaselinePolicy.LEAST_LOADED:
        return sorted(
            options,
            key=lambda option: (
                station_load(state, option.recommendation.station_id),
                option.recommendation.station_id,
            ),
        )
    if policy is BaselinePolicy.EARLIEST_COMPLETION:
        return sorted(
            options,
            key=lambda option: (
                option.recommendation.estimated_finish_minute,
                option.recommendation.station_id,
            ),
        )
    raise ValueError("policy must be an approved BaselinePolicy")
