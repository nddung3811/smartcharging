"""Four-policy, same-workload comparison for the in-process E2E MVP."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from math import isfinite
from random import Random

from src.agents.m4.recommendation import RecommendationSettings
from src.agents.m4.verdict import derive_verdict
from src.domain import Charger, ChargerStatus, EVRequest, ScenarioConfig, Station
from src.evaluation import ScenarioMetrics, ScenarioResult
from src.network_offers.contracts import (
    InitialNetworkRequest,
    NetworkPolicy,
    NetworkRecommendationResult,
    NetworkSnapshotInput,
    StationTravelTime,
)
from src.network_offers.coordinator import recommend_initial_network
from src.optimization.contracts import ENERGY_TOLERANCE_KWH, ChargingSlice
from src.recommendation import BaselinePolicy
from src.runtime.models import (
    GuaranteeStatus,
    PlanSource,
    ReferencePlan,
    RollingOptimizationConfig,
    RuntimePhase,
    RuntimeSession,
    ServiceStatus,
    StationRuntimeState,
)
from src.simulation import run_all_baselines

OptimizedRecommender = Callable[
    [NetworkSnapshotInput, InitialNetworkRequest, int],
    NetworkRecommendationResult,
]


class ComparisonPolicy(StrEnum):
    NEAREST_STATION = "NEAREST_STATION"
    LEAST_LOADED = "LEAST_LOADED"
    EARLIEST_COMPLETION = "EARLIEST_COMPLETION"
    P036_OPTIMIZED = "P036_OPTIMIZED"


@dataclass(frozen=True, slots=True)
class ComparisonEvidence:
    scenario_identity: str
    seed: int
    request_ids: tuple[str, ...]
    denominator: int
    source: str
    acceptance_by_request: tuple[tuple[str, bool], ...]


@dataclass(frozen=True, slots=True)
class ComparisonResult:
    policy: ComparisonPolicy
    metrics: ScenarioMetrics
    request_statuses: tuple[tuple[str, str], ...]
    wait_minutes_by_request: tuple[tuple[str, int | None], ...]
    evidence: ComparisonEvidence


@dataclass(frozen=True, slots=True)
class ComparisonReport:
    scenario_identity: str
    results: tuple[ComparisonResult, ...]

    def __post_init__(self) -> None:
        if tuple(item.policy for item in self.results) != tuple(ComparisonPolicy):
            raise ValueError("comparison results must use the canonical four-policy order")
        if any(item.evidence.scenario_identity != self.scenario_identity for item in self.results):
            raise ValueError("comparison results must share one scenario identity")
        if len({item.evidence.denominator for item in self.results}) != 1:
            raise ValueError("comparison results must share one KPI denominator")


@dataclass(frozen=True, slots=True)
class _Obligation:
    request: EVRequest
    station_id: str
    charging_slices: tuple[ChargingSlice, ...]


def compare_scenario(
    config: ScenarioConfig,
    *,
    k: int,
    acceptance_probability: float,
    recommendation_settings: RecommendationSettings,
    rolling_config: RollingOptimizationConfig,
    recommender: OptimizedRecommender = recommend_initial_network,
) -> ComparisonReport:
    """Run the same deterministic workload through three baselines and M3 coordination."""
    if k <= 0 or not isfinite(acceptance_probability) or not 0.0 <= acceptance_probability <= 1.0:
        raise ValueError("comparison settings are invalid")
    acceptance_by_request = _acceptance_decisions(config, acceptance_probability)
    baseline_results = run_all_baselines(config, k, acceptance_probability)
    scenario_identity = f"{config.kind.value}:seed-{config.seed}:requests-{len(config.workload)}"
    request_ids = tuple(
        item.id for item in sorted(config.workload, key=lambda request: (request.arrival_minute, request.id))
    )
    evidence = ComparisonEvidence(
        scenario_identity,
        config.seed,
        request_ids,
        len(request_ids),
        "same ScenarioConfig; M1 metrics and verified M3.3 allocation evidence",
        acceptance_by_request,
    )
    _validate_baseline_acceptance(baseline_results, acceptance_by_request)
    baseline = tuple(_from_baseline(result, evidence) for result in baseline_results)
    optimized = _run_optimized(
        config,
        k,
        acceptance_probability,
        recommendation_settings,
        rolling_config,
        evidence,
        recommender,
    )
    return ComparisonReport(scenario_identity, (*baseline, optimized))


def _from_baseline(result: ScenarioResult, evidence: ComparisonEvidence) -> ComparisonResult:
    return ComparisonResult(
        ComparisonPolicy(result.policy.value),
        result.metrics,
        tuple((item.request_id, item.final_status.value) for item in result.outcomes),
        tuple((item.request_id, item.total_wait_minutes if item.plan_history else None) for item in result.outcomes),
        evidence,
    )


def _run_optimized(
    config: ScenarioConfig,
    k: int,
    acceptance_probability: float,
    settings: RecommendationSettings,
    rolling_config: RollingOptimizationConfig,
    evidence: ComparisonEvidence,
    recommender: OptimizedRecommender,
) -> ComparisonResult:
    acceptance_by_request = dict(evidence.acceptance_by_request)
    obligations: list[_Obligation] = []
    statuses: list[tuple[str, str]] = []
    waits: list[int] = []
    waits_by_request: list[tuple[str, int | None]] = []
    for request in sorted(config.workload, key=lambda item: (item.arrival_minute, item.id)):
        snapshot = _snapshot(config, request.arrival_minute, tuple(obligations), rolling_config)
        network_request = InitialNetworkRequest(
            request.id,
            snapshot.current_minute,
            request.origin_id,
            request.required_connector_type,
            request.required_energy_kwh,
            request.max_charge_power_kw,
            request.deadline_minute,
            None,
            None,
            NetworkPolicy.EARLIEST_COMPLETION,
            tuple(
                StationTravelTime(
                    station.id,
                    config.travel_time_matrix.minutes_between(request.origin_id, station.id),
                )
                for station in sorted(config.stations, key=lambda item: item.id)
            ),
            settings.per_station_solve_limit_seconds,
        )
        evaluation_k = max(k, settings.top_k, len(config.stations))
        result = recommender(snapshot, network_request, evaluation_k)
        offers = tuple(
            offer
            for offer in result.offers
            if offer.charging_start_minute is not None
            and offer.charging_start_minute - offer.arrival_minute <= request.max_wait_minutes
        )
        accepted = acceptance_by_request[request.id]
        if not offers:
            status = "MAX_WAIT_EXCEEDED" if result.offers else derive_verdict(result).value
            statuses.append((request.id, status))
            waits_by_request.append((request.id, None))
            continue
        if not accepted:
            statuses.append((request.id, "REJECTED"))
            waits_by_request.append((request.id, None))
            continue
        offer = offers[0]
        statuses.append((request.id, "VERIFIED_FEASIBLE"))
        wait = (offer.charging_start_minute or offer.arrival_minute) - offer.arrival_minute
        waits.append(wait)
        waits_by_request.append((request.id, wait))
        obligations.append(_Obligation(request, offer.station_id, offer.candidate_charging_slices))
    denominator = evidence.denominator
    served = len(waits)
    metrics = ScenarioMetrics(
        sum(waits) / served if served else 0.0,
        (denominator - served) / denominator if denominator else 0.0,
        0,
    )
    return ComparisonResult(
        ComparisonPolicy.P036_OPTIMIZED,
        metrics,
        tuple(statuses),
        tuple(waits_by_request),
        evidence,
    )


def _acceptance_decisions(
    config: ScenarioConfig,
    acceptance_probability: float,
) -> tuple[tuple[str, bool], ...]:
    """Freeze one request-ordered acceptance decision stream shared by every policy."""
    rng = Random(config.seed)
    return tuple(
        (request.id, rng.random() < acceptance_probability)
        for request in sorted(config.workload, key=lambda item: (item.arrival_minute, item.id))
    )


def _validate_baseline_acceptance(
    results: tuple[ScenarioResult, ...],
    decisions: tuple[tuple[str, bool], ...],
) -> None:
    """Prove M1's fixed seed/request stream agrees with the shared comparison decisions."""
    accepted = dict(decisions)
    for result in results:
        for outcome in result.outcomes:
            if outcome.final_status.value == "SERVED" and not accepted[outcome.request_id]:
                raise RuntimeError("baseline served a request rejected by the shared acceptance stream")
            if outcome.final_status.value == "REJECTED" and accepted[outcome.request_id]:
                raise RuntimeError("baseline rejected a request accepted by the shared acceptance stream")


def _snapshot(
    config: ScenarioConfig,
    current_minute: int,
    obligations: tuple[_Obligation, ...],
    rolling_config: RollingOptimizationConfig,
) -> NetworkSnapshotInput:
    states = tuple(
        _station_state(station.id, config, current_minute, obligations, rolling_config)
        for station in sorted(config.stations, key=lambda item: item.id)
    )
    return NetworkSnapshotInput(current_minute, states)


def _station_state(
    station_id: str,
    config: ScenarioConfig,
    current_minute: int,
    obligations: tuple[_Obligation, ...],
    rolling_config: RollingOptimizationConfig,
) -> StationRuntimeState:
    station = _station_at_minute(station_id, config, current_minute)
    sessions: list[RuntimeSession] = []
    for obligation in obligations:
        if obligation.station_id != station_id:
            continue
        remaining = sum(
            item.allocated_power_kw * (item.end_minute - max(current_minute, item.start_minute)) / 60.0
            for item in obligation.charging_slices
            if item.end_minute > current_minute
        )
        if remaining <= ENERGY_TOLERANCE_KWH:
            continue
        sessions.append(
            RuntimeSession(
                obligation.request.id,
                station_id,
                obligation.request.required_connector_type,
                current_minute,
                obligation.request.deadline_minute,
                None,
                remaining,
                obligation.request.max_charge_power_kw,
                RuntimePhase.WAITING,
                ServiceStatus.PROTECTED,
                None,
            )
        )
    return StationRuntimeState(
        current_minute,
        station,
        tuple(sessions),
        ReferencePlan.empty(),
        PlanSource.NONE,
        GuaranteeStatus.NONE,
        (),
        len(obligations),
        rolling_config,
    )


def _station_at_minute(station_id: str, config: ScenarioConfig, current_minute: int) -> Station:
    """Project the frozen physical fault/recovery timeline into an isolated M3 snapshot."""
    source = next(item for item in config.stations if item.id == station_id)
    recovered = {
        (event.station_id, event.charger_id)
        for event in config.charger_recovery_events
        if event.occurred_minute <= current_minute
    }
    faulted = {
        (event.station_id, event.charger_id)
        for event in config.charger_failure_events
        if event.occurred_minute <= current_minute
        and (event.station_id, event.charger_id) not in recovered
    }
    return Station(
        source.id,
        source.site_power_cap_kw,
        [
            Charger(
                charger.id,
                charger.connector_type,
                charger.max_power_kw,
                ChargerStatus.FAULTED if (source.id, charger.id) in faulted else charger.status,
            )
            for charger in source.chargers
        ],
    )


assert tuple(item.value for item in ComparisonPolicy) == (
    BaselinePolicy.NEAREST_STATION.value,
    BaselinePolicy.LEAST_LOADED.value,
    BaselinePolicy.EARLIEST_COMPLETION.value,
    "P036_OPTIMIZED",
)
