from dataclasses import FrozenInstanceError

import pytest

from src.domain import (
    AcceptedPlan,
    ConstraintViolation,
    ConstraintViolationCode,
    ScenarioKind,
    ValidationResult,
)
from src.evaluation import (
    RequestFinalStatus,
    RequestOutcome,
    ScenarioMetrics,
    ScenarioResult,
    calculate_scenario_metrics,
)
from src.recommendation import BaselinePolicy


def _plan(request_id: str = "request-001") -> AcceptedPlan:
    return AcceptedPlan(request_id, "station-001", "charger-001", 0, 10, 50.0)


def _outcome(
    status: RequestFinalStatus,
    *,
    request_id: str = "request-001",
    wait: int = 0,
    history: tuple[AcceptedPlan, ...] = (),
) -> RequestOutcome:
    return RequestOutcome(request_id, status, wait, 0, history)


def test_metrics_average_wait_counts_only_final_served_requests() -> None:
    outcomes = (
        _outcome(RequestFinalStatus.SERVED, request_id="served-a", wait=4, history=(_plan("served-a"),)),
        _outcome(RequestFinalStatus.SERVED, request_id="served-b", wait=8, history=(_plan("served-b"),)),
        _outcome(RequestFinalStatus.REJECTED, request_id="rejected", wait=99),
        _outcome(RequestFinalStatus.UNSERVED, request_id="unserved", wait=99),
    )

    metrics = calculate_scenario_metrics(outcomes, ())

    assert metrics.average_wait_minutes == 6.0
    assert metrics.unserved_rejected_rate == 0.5
    assert metrics.hard_constraint_violations == 0


def test_metrics_handles_zero_served_and_zero_workload() -> None:
    no_served = (_outcome(RequestFinalStatus.UNSERVED, request_id="unserved"),)

    assert calculate_scenario_metrics(no_served, ()).average_wait_minutes == 0.0
    assert calculate_scenario_metrics((), ()) == ScenarioMetrics(0.0, 0.0, 0)


def test_metrics_count_only_explicit_applied_validation_evidence() -> None:
    invalid_result = ValidationResult(
        False,
        (ConstraintViolation(ConstraintViolationCode.CONNECTOR_MISMATCH, "charger-001"),),
    )
    served = (_outcome(RequestFinalStatus.SERVED, history=(_plan(),)),)

    assert calculate_scenario_metrics(served, ()).hard_constraint_violations == 0
    assert calculate_scenario_metrics(served, (invalid_result,)).hard_constraint_violations == 1


def test_request_outcome_is_immutable_and_keeps_plan_history_as_tuple() -> None:
    outcome = _outcome(RequestFinalStatus.SERVED, history=(_plan(),))

    assert isinstance(outcome.plan_history, tuple)
    with pytest.raises(FrozenInstanceError):
        outcome.total_wait_minutes = 1  # type: ignore[misc]


def test_scenario_result_and_outcomes_are_immutable() -> None:
    outcome = _outcome(RequestFinalStatus.SERVED, history=(_plan(),))
    result = ScenarioResult(
        ScenarioKind.NORMAL_DEMAND,
        BaselinePolicy.NEAREST_STATION,
        7,
        1,
        1.0,
        (outcome,),
        ScenarioMetrics(0.0, 0.0, 0),
    )

    assert isinstance(result.outcomes, tuple)
    with pytest.raises(FrozenInstanceError):
        result.k = 2  # type: ignore[misc]
