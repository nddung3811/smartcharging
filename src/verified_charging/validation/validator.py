"""Pure deterministic hard-constraint validation for M1.2 candidates."""

from src.verified_charging.domain import (
    Charger,
    ChargerStatus,
    ConstraintViolation,
    ConstraintViolationCode,
    EVRequest,
    NetworkState,
    Station,
    ValidationResult,
)
from src.verified_charging.validation.models import CandidatePlan


def validate_candidate_plan(
    state: NetworkState,
    candidate: CandidatePlan,
    request: EVRequest,
    station: Station,
    charger: Charger,
) -> ValidationResult:
    """Return every applicable physical violation in canonical M1.2 order.

    Callers resolve all references and lifecycle preconditions before invoking
    this pure function.
    """
    violations: list[ConstraintViolation] = []

    if request.required_connector_type is not charger.connector_type:
        violations.append(ConstraintViolation(ConstraintViolationCode.CONNECTOR_MISMATCH, candidate.charger_id))

    if charger.status is ChargerStatus.FAULTED or _charger_has_overlap(state, candidate):
        violations.append(ConstraintViolation(ConstraintViolationCode.CHARGER_UNAVAILABLE, candidate.charger_id))

    if candidate.allocated_power_kw > min(charger.max_power_kw, request.max_charge_power_kw):
        violations.append(ConstraintViolation(ConstraintViolationCode.POWER_LIMIT_EXCEEDED, candidate.charger_id))

    if _peak_concurrent_power_kw(state, candidate) > station.site_power_cap_kw:
        violations.append(ConstraintViolation(ConstraintViolationCode.SITE_POWER_CAP_EXCEEDED, candidate.station_id))

    return ValidationResult(is_valid=not violations, violations=tuple(violations))


def _charger_has_overlap(state: NetworkState, candidate: CandidatePlan) -> bool:
    return any(
        plan.station_id == candidate.station_id
        and plan.charger_id == candidate.charger_id
        and _overlaps(candidate.start_minute, candidate.end_minute, plan.start_minute, plan.end_minute)
        for plan in state.committed_plans
    )


def _peak_concurrent_power_kw(state: NetworkState, candidate: CandidatePlan) -> float:
    relevant_plans = [
        plan
        for plan in state.committed_plans
        if plan.station_id == candidate.station_id
        and _overlaps(candidate.start_minute, candidate.end_minute, plan.start_minute, plan.end_minute)
    ]
    boundaries = {candidate.start_minute, candidate.end_minute}
    for plan in relevant_plans:
        boundaries.add(max(candidate.start_minute, plan.start_minute))
        boundaries.add(min(candidate.end_minute, plan.end_minute))

    peak = 0.0
    ordered_boundaries = sorted(boundaries)
    for segment_start, segment_end in zip(ordered_boundaries, ordered_boundaries[1:]):
        if segment_start == segment_end:
            continue
        concurrent_power = candidate.allocated_power_kw + sum(
            plan.allocated_power_kw for plan in relevant_plans if plan.start_minute <= segment_start < plan.end_minute
        )
        peak = max(peak, concurrent_power)
    return peak


def _overlaps(start_a: int, end_a: int, start_b: int, end_b: int) -> bool:
    return start_a < end_b and start_b < end_a
