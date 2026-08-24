"""Deterministic, isolated M1.4 scenario orchestration."""

from dataclasses import dataclass, field
from math import isfinite
from random import Random

from src.verified_charging.domain import (
    AcceptedPlan,
    Charger,
    ChargerFailureEvent,
    ChargerRecoveryEvent,
    EVRequest,
    NetworkState,
    ScenarioConfig,
    Station,
    ValidationResult,
)
from src.verified_charging.evaluation import (
    RequestFinalStatus,
    RequestOutcome,
    ScenarioResult,
    calculate_scenario_metrics,
)
from src.verified_charging.recommendation import BaselinePolicy, RecommendationOption, recommend_top_k
from src.verified_charging.simulation.models import CommitCandidateResult, ReplanPreparationResult, TransitionResult
from src.verified_charging.simulation.transitions import (
    advance_clock,
    apply_charger_failure,
    apply_charger_recovery,
    commit_candidate,
    enqueue_request,
    finalize_queued_request,
    prepare_replan,
)


@dataclass(slots=True)
class _OutcomeProgress:
    original_request: EVRequest
    final_status: RequestFinalStatus | None = None
    total_wait_minutes: int = 0
    replan_count: int = 0
    plan_history: list[AcceptedPlan] = field(default_factory=list)


def run_scenario(
    config: ScenarioConfig,
    policy: BaselinePolicy,
    k: int,
    acceptance_probability: float,
) -> ScenarioResult:
    """Run one M1.4 scenario with an isolated state and RNG instance."""
    _preflight(config, k, acceptance_probability)
    state = _new_run_state(config)
    rng = Random(config.seed)
    progress_by_request_id = {request.id: _OutcomeProgress(original_request=request) for request in config.workload}
    applied_validation_results: list[ValidationResult] = []

    failure_events_by_minute: dict[int, list[ChargerFailureEvent]] = {}
    for event in config.charger_failure_events:
        failure_events_by_minute.setdefault(event.occurred_minute, []).append(event)
    recovery_events_by_minute: dict[int, list[ChargerRecoveryEvent]] = {}
    for event in config.charger_recovery_events:
        recovery_events_by_minute.setdefault(event.occurred_minute, []).append(event)
    workload_by_minute: dict[int, list[EVRequest]] = {}
    for request in config.workload:
        workload_by_minute.setdefault(request.arrival_minute, []).append(request)

    event_minutes = sorted(set(failure_events_by_minute).union(recovery_events_by_minute, workload_by_minute))
    for minute in event_minutes:
        for event in sorted(
            failure_events_by_minute.get(minute, ()), key=lambda item: (item.station_id, item.charger_id)
        ):
            _require_success(advance_clock(state, event.occurred_minute), "advance clock before charger failure")
            failure_result = apply_charger_failure(state, event)
            _require_success(failure_result, "apply charger failure")
            for request_id in failure_result.affected_request_ids:
                _recover_request(
                    state,
                    event.station_id,
                    event.occurred_minute,
                    request_id,
                    progress_by_request_id,
                    config,
                    policy,
                    k,
                    applied_validation_results,
                )

        for event in sorted(
            recovery_events_by_minute.get(minute, ()), key=lambda item: (item.station_id, item.charger_id)
        ):
            _require_success(advance_clock(state, event.occurred_minute), "advance clock before charger recovery")
            _require_success(apply_charger_recovery(state, event), "apply charger recovery")

        for request in sorted(workload_by_minute.get(minute, ()), key=lambda item: item.id):
            _require_success(advance_clock(state, request.arrival_minute), "advance clock before request arrival")
            _process_initial_request(
                state,
                request,
                rng.random(),
                config,
                policy,
                k,
                acceptance_probability,
                progress_by_request_id[request.id],
                applied_validation_results,
            )

    outcomes = tuple(
        _to_outcome(progress_by_request_id[request.id])
        for request in sorted(config.workload, key=lambda item: (item.arrival_minute, item.id))
    )
    metrics = calculate_scenario_metrics(outcomes, tuple(applied_validation_results))
    return ScenarioResult(
        scenario_kind=config.kind,
        policy=policy,
        seed=config.seed,
        k=k,
        acceptance_probability=acceptance_probability,
        outcomes=outcomes,
        metrics=metrics,
    )


def run_all_baselines(config: ScenarioConfig, k: int, acceptance_probability: float) -> tuple[ScenarioResult, ...]:
    """Run every approved baseline in its canonical deterministic order."""
    return tuple(
        run_scenario(config, policy, k, acceptance_probability)
        for policy in (
            BaselinePolicy.NEAREST_STATION,
            BaselinePolicy.LEAST_LOADED,
            BaselinePolicy.EARLIEST_COMPLETION,
        )
    )


def _process_initial_request(
    state: NetworkState,
    request: EVRequest,
    draw: float,
    config: ScenarioConfig,
    policy: BaselinePolicy,
    k: int,
    acceptance_probability: float,
    progress: _OutcomeProgress,
    applied_validation_results: list[ValidationResult],
) -> None:
    _require_success(enqueue_request(state, request), "enqueue initial request")
    options = recommend_top_k(state, request, config.travel_time_matrix, policy, k)
    if not options:
        _require_success(finalize_queued_request(state, request.id), "finalize unserved initial request")
        progress.final_status = RequestFinalStatus.UNSERVED
        return
    if draw >= acceptance_probability:
        _require_success(finalize_queued_request(state, request.id), "finalize rejected initial request")
        progress.final_status = RequestFinalStatus.REJECTED
        return
    _record_successful_commit(
        _commit_exact(state, options[0], "commit accepted initial recommendation"),
        options[0],
        progress,
        applied_validation_results,
        is_replan=False,
    )


def _recover_request(
    state: NetworkState,
    failed_station_id: str,
    failure_minute: int,
    request_id: str,
    progress_by_request_id: dict[str, _OutcomeProgress],
    config: ScenarioConfig,
    policy: BaselinePolicy,
    k: int,
    applied_validation_results: list[ValidationResult],
) -> None:
    progress = progress_by_request_id.get(request_id)
    if progress is None:
        raise RuntimeError("charger failure referenced a request outside the workload")
    original_request = progress.original_request
    prior_plans = tuple(plan for plan in state.committed_plans if plan.request_id == request_id)
    if len(prior_plans) != 1:
        raise RuntimeError("charger failure recovery requires exactly one committed plan")
    delivered_energy_kwh = _delivered_energy_before_failure(prior_plans[0], failure_minute)
    remaining_energy_kwh = max(original_request.required_energy_kwh - delivered_energy_kwh, 0.0)
    if remaining_energy_kwh <= 0.0:
        progress.final_status = RequestFinalStatus.SERVED
        return
    recovery_request = EVRequest(
        id=original_request.id,
        origin_id=failed_station_id,
        required_connector_type=original_request.required_connector_type,
        required_energy_kwh=remaining_energy_kwh,
        max_charge_power_kw=original_request.max_charge_power_kw,
        arrival_minute=failure_minute,
        deadline_minute=original_request.deadline_minute,
        max_wait_minutes=original_request.max_wait_minutes,
    )
    preparation = prepare_replan(state, recovery_request)
    _require_replan_success(preparation)
    options = recommend_top_k(state, recovery_request, config.travel_time_matrix, policy, k)
    if not options:
        _require_success(finalize_queued_request(state, recovery_request.id), "finalize unserved recovery request")
        progress.final_status = RequestFinalStatus.UNSERVED
        return
    _record_successful_commit(
        _commit_exact(state, options[0], "commit replacement recommendation"),
        options[0],
        progress,
        applied_validation_results,
        is_replan=True,
    )


def _commit_exact(state: NetworkState, option: RecommendationOption, operation: str) -> CommitCandidateResult:
    result = commit_candidate(state, option.candidate_plan)
    if not result.transition_result.is_success:
        raise RuntimeError(f"{operation} failed after a feasible recommendation")
    return result


def _record_successful_commit(
    result: CommitCandidateResult,
    option: RecommendationOption,
    progress: _OutcomeProgress,
    applied_validation_results: list[ValidationResult],
    *,
    is_replan: bool,
) -> None:
    if result.accepted_plan is None or result.validation_result is None:
        raise RuntimeError("successful commit result is incomplete")
    progress.plan_history.append(result.accepted_plan)
    progress.total_wait_minutes += option.recommendation.estimated_wait_minutes
    progress.final_status = RequestFinalStatus.SERVED
    if is_replan:
        progress.replan_count += 1
    applied_validation_results.append(result.validation_result)


def _to_outcome(progress: _OutcomeProgress) -> RequestOutcome:
    if progress.final_status is None:
        raise RuntimeError("workload request did not receive a final outcome")
    return RequestOutcome(
        request_id=progress.original_request.id,
        final_status=progress.final_status,
        total_wait_minutes=progress.total_wait_minutes,
        replan_count=progress.replan_count,
        plan_history=tuple(progress.plan_history),
    )


def _delivered_energy_before_failure(plan: AcceptedPlan, failure_minute: int) -> float:
    """Credit only energy from the committed allocation before the infrastructure fault."""
    delivered_minutes = max(min(failure_minute, plan.end_minute) - plan.start_minute, 0)
    return plan.allocated_power_kw * delivered_minutes / 60.0


def _preflight(config: ScenarioConfig, k: int, acceptance_probability: float) -> None:
    if k <= 0:
        raise ValueError("k must be positive")
    if not isfinite(acceptance_probability) or not 0.0 <= acceptance_probability <= 1.0:
        raise ValueError("acceptance_probability must be within [0.0, 1.0]")

    station_ids = {station.id for station in config.stations}
    required_origins = {request.origin_id for request in config.workload}
    required_origins.update(event.station_id for event in config.charger_failure_events)
    for origin_id in sorted(required_origins):
        station_minutes = config.travel_time_matrix.minutes_by_origin.get(origin_id)
        if station_minutes is None or not station_ids.issubset(station_minutes):
            raise ValueError("travel-time matrix lacks required complete route coverage")


def _new_run_state(config: ScenarioConfig) -> NetworkState:
    stations = {
        source_station.id: Station(
            id=source_station.id,
            site_power_cap_kw=source_station.site_power_cap_kw,
            chargers=[
                Charger(
                    id=source_charger.id,
                    connector_type=source_charger.connector_type,
                    max_power_kw=source_charger.max_power_kw,
                    status=source_charger.status,
                )
                for source_charger in source_station.chargers
            ],
        )
        for source_station in config.stations
    }
    return NetworkState(stations=stations, current_minute=0)


def _require_success(result: TransitionResult, operation: str) -> None:
    if not result.is_success:
        raise RuntimeError(f"{operation} failed: {result.failure_code}")


def _require_replan_success(result: ReplanPreparationResult) -> None:
    if not result.transition_result.is_success or result.superseded_plan is None:
        raise RuntimeError("prepare recovery replan failed")
