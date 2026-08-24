"""Atomic in-memory M1.2 state transitions."""

from src.verified_charging.domain import (
    AcceptedPlan,
    ChargerFailureEvent,
    ChargerRecoveryEvent,
    ChargerStatus,
    EVRequest,
    NetworkState,
)
from src.verified_charging.simulation.models import (
    CommitCandidateResult,
    ReplanPreparationResult,
    TransitionFailureCode,
    TransitionResult,
)
from src.verified_charging.validation import CandidatePlan, validate_candidate_plan


def enqueue_request(state: NetworkState, request: EVRequest) -> TransitionResult:
    """Add a new request to the queue unless its identity already exists."""
    if _request_id_exists(state, request.id):
        return TransitionResult.failure(TransitionFailureCode.DUPLICATE_REQUEST)

    replacement_queue = [*state.queued_requests, request]
    state.queued_requests = replacement_queue
    return TransitionResult.success()


def advance_clock(state: NetworkState, new_minute: int) -> TransitionResult:
    """Advance the simulation clock monotonically; equal time is a no-op."""
    if new_minute < state.current_minute:
        return TransitionResult.failure(TransitionFailureCode.CLOCK_REGRESSION)

    state.current_minute = new_minute
    return TransitionResult.success()


def apply_charger_failure(state: NetworkState, event: ChargerFailureEvent) -> TransitionResult:
    """Mark one charger faulted and report its still-affected request IDs."""
    station = state.stations.get(event.station_id)
    if station is None:
        return TransitionResult.failure(TransitionFailureCode.STATION_NOT_FOUND)

    charger = next((item for item in station.chargers if item.id == event.charger_id), None)
    if charger is None:
        return TransitionResult.failure(TransitionFailureCode.CHARGER_NOT_FOUND)

    if event.occurred_minute < state.current_minute:
        return TransitionResult.failure(TransitionFailureCode.EVENT_IN_PAST)

    affected_request_ids = tuple(
        plan.request_id
        for plan in sorted(
            (
                plan
                for plan in state.committed_plans
                if plan.station_id == event.station_id
                and plan.charger_id == event.charger_id
                and plan.end_minute > event.occurred_minute
            ),
            key=lambda plan: (plan.start_minute, plan.end_minute, plan.request_id),
        )
    )

    charger.status = ChargerStatus.FAULTED
    state.current_minute = event.occurred_minute
    return TransitionResult.success(affected_request_ids=affected_request_ids)


def apply_charger_recovery(state: NetworkState, event: ChargerRecoveryEvent) -> TransitionResult:
    """Restore a charger only after its deterministic fault interval has started."""
    station = state.stations.get(event.station_id)
    if station is None:
        return TransitionResult.failure(TransitionFailureCode.STATION_NOT_FOUND)
    charger = next((item for item in station.chargers if item.id == event.charger_id), None)
    if charger is None:
        return TransitionResult.failure(TransitionFailureCode.CHARGER_NOT_FOUND)
    if event.occurred_minute < state.current_minute:
        return TransitionResult.failure(TransitionFailureCode.EVENT_IN_PAST)
    if charger.status is not ChargerStatus.FAULTED:
        return TransitionResult.failure(TransitionFailureCode.CHARGER_NOT_FAULTED)

    charger.status = ChargerStatus.AVAILABLE
    state.current_minute = event.occurred_minute
    return TransitionResult.success()


def commit_candidate(state: NetworkState, candidate: CandidatePlan) -> CommitCandidateResult:
    """Validate and atomically commit a queued request's candidate allocation."""
    request = _find_request(state, candidate.request_id)
    if request is None:
        return _commit_failure(TransitionFailureCode.REQUEST_NOT_FOUND)

    station = state.stations.get(candidate.station_id)
    if station is None:
        return _commit_failure(TransitionFailureCode.STATION_NOT_FOUND)

    charger = next((item for item in station.chargers if item.id == candidate.charger_id), None)
    if charger is None:
        return _commit_failure(TransitionFailureCode.CHARGER_NOT_FOUND)

    if not _is_queued_only(state, request.id):
        return _commit_failure(TransitionFailureCode.REQUEST_NOT_QUEUED)

    if candidate.start_minute < state.current_minute:
        return _commit_failure(TransitionFailureCode.CANDIDATE_IN_PAST)

    if candidate.start_minute < request.arrival_minute:
        return _commit_failure(TransitionFailureCode.CANDIDATE_BEFORE_ARRIVAL)

    validation_result = validate_candidate_plan(state, candidate, request, station, charger)
    if not validation_result.is_valid:
        return CommitCandidateResult(
            transition_result=TransitionResult.failure(TransitionFailureCode.VALIDATION_FAILED),
            validation_result=validation_result,
            accepted_plan=None,
        )

    accepted_plan = AcceptedPlan(
        request_id=candidate.request_id,
        station_id=candidate.station_id,
        charger_id=candidate.charger_id,
        start_minute=candidate.start_minute,
        end_minute=candidate.end_minute,
        allocated_power_kw=candidate.allocated_power_kw,
    )
    replacement_queue = [item for item in state.queued_requests if item.id != request.id]
    replacement_active = [*state.active_requests, request]
    replacement_plans = [*state.committed_plans, accepted_plan]

    state.queued_requests = replacement_queue
    state.active_requests = replacement_active
    state.committed_plans = replacement_plans
    return CommitCandidateResult(
        transition_result=TransitionResult.success(),
        validation_result=validation_result,
        accepted_plan=accepted_plan,
    )


def prepare_replan(state: NetworkState, recovery_request: EVRequest) -> ReplanPreparationResult:
    """Atomically supersede one active plan and queue its recovery request."""
    active_requests = tuple(request for request in state.active_requests if request.id == recovery_request.id)
    if not active_requests:
        return ReplanPreparationResult(TransitionResult.failure(TransitionFailureCode.REQUEST_NOT_FOUND), None)

    committed_plans = tuple(plan for plan in state.committed_plans if plan.request_id == recovery_request.id)
    queued_requests = tuple(request for request in state.queued_requests if request.id == recovery_request.id)
    if len(active_requests) != 1 or len(committed_plans) != 1 or queued_requests:
        return ReplanPreparationResult(
            TransitionResult.failure(TransitionFailureCode.RECOVERY_LIFECYCLE_INVALID),
            None,
        )

    superseded_plan = committed_plans[0]
    replacement_plans = [plan for plan in state.committed_plans if plan is not superseded_plan]
    replacement_active = [request for request in state.active_requests if request.id != recovery_request.id]
    replacement_queue = [*state.queued_requests, recovery_request]

    state.committed_plans = replacement_plans
    state.active_requests = replacement_active
    state.queued_requests = replacement_queue
    return ReplanPreparationResult(TransitionResult.success(), superseded_plan)


def finalize_queued_request(state: NetworkState, request_id: str) -> TransitionResult:
    """Remove one queued request after a final rejected or unserved outcome."""
    if not any(request.id == request_id for request in state.queued_requests):
        return TransitionResult.failure(TransitionFailureCode.REQUEST_NOT_QUEUED)

    replacement_queue = [request for request in state.queued_requests if request.id != request_id]
    state.queued_requests = replacement_queue
    return TransitionResult.success()


def _request_id_exists(state: NetworkState, request_id: str) -> bool:
    return any(request.id == request_id for request in [*state.queued_requests, *state.active_requests]) or any(
        plan.request_id == request_id for plan in state.committed_plans
    )


def _find_request(state: NetworkState, request_id: str) -> EVRequest | None:
    return next(
        (request for request in [*state.queued_requests, *state.active_requests] if request.id == request_id),
        None,
    )


def _is_queued_only(state: NetworkState, request_id: str) -> bool:
    return (
        sum(request.id == request_id for request in state.queued_requests) == 1
        and not any(request.id == request_id for request in state.active_requests)
        and not any(plan.request_id == request_id for plan in state.committed_plans)
    )


def _commit_failure(code: TransitionFailureCode) -> CommitCandidateResult:
    return CommitCandidateResult(
        transition_result=TransitionResult.failure(code),
        validation_result=None,
        accepted_plan=None,
    )
