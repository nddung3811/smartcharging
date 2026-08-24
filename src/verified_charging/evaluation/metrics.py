"""Pure deterministic KPI calculation for M1.4 outcomes."""

from src.verified_charging.domain import ValidationResult
from src.verified_charging.evaluation.models import RequestFinalStatus, RequestOutcome, ScenarioMetrics


def calculate_scenario_metrics(
    outcomes: tuple[RequestOutcome, ...], applied_validation_results: tuple[ValidationResult, ...]
) -> ScenarioMetrics:
    """Calculate M1.4 metrics from immutable outcome and applied-plan evidence."""
    served_outcomes = tuple(outcome for outcome in outcomes if outcome.final_status is RequestFinalStatus.SERVED)
    average_wait_minutes = (
        sum(outcome.total_wait_minutes for outcome in served_outcomes) / len(served_outcomes)
        if served_outcomes
        else 0.0
    )
    unserved_rejected_rate = (
        sum(outcome.final_status in (RequestFinalStatus.UNSERVED, RequestFinalStatus.REJECTED) for outcome in outcomes)
        / len(outcomes)
        if outcomes
        else 0.0
    )
    hard_constraint_violations = sum(len(result.violations) for result in applied_validation_results)
    return ScenarioMetrics(average_wait_minutes, unserved_rejected_rate, hard_constraint_violations)
