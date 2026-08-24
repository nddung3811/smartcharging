"""Immutable public result models for M1.4 scenario execution."""

from dataclasses import dataclass
from enum import StrEnum

from src.verified_charging.domain import AcceptedPlan, ScenarioKind
from src.verified_charging.recommendation import BaselinePolicy


class RequestFinalStatus(StrEnum):
    """Final M1.4 classification of one original workload request."""

    SERVED = "SERVED"
    REJECTED = "REJECTED"
    UNSERVED = "UNSERVED"


@dataclass(frozen=True, slots=True)
class RequestOutcome:
    request_id: str
    final_status: RequestFinalStatus
    total_wait_minutes: int
    replan_count: int
    plan_history: tuple[AcceptedPlan, ...]

    def __post_init__(self) -> None:
        if not self.request_id:
            raise ValueError("request outcome request_id must not be empty")
        if self.total_wait_minutes < 0:
            raise ValueError("request outcome total_wait_minutes must not be negative")
        if self.replan_count < 0:
            raise ValueError("request outcome replan_count must not be negative")
        if self.final_status is RequestFinalStatus.SERVED and not self.plan_history:
            raise ValueError("served request outcomes must contain a committed plan")


@dataclass(frozen=True, slots=True)
class ScenarioMetrics:
    average_wait_minutes: float
    unserved_rejected_rate: float
    hard_constraint_violations: int

    def __post_init__(self) -> None:
        if self.average_wait_minutes < 0:
            raise ValueError("average_wait_minutes must not be negative")
        if not 0.0 <= self.unserved_rejected_rate <= 1.0:
            raise ValueError("unserved_rejected_rate must be within [0.0, 1.0]")
        if self.hard_constraint_violations < 0:
            raise ValueError("hard_constraint_violations must not be negative")


@dataclass(frozen=True, slots=True)
class ScenarioResult:
    scenario_kind: ScenarioKind
    policy: BaselinePolicy
    seed: int
    k: int
    acceptance_probability: float
    outcomes: tuple[RequestOutcome, ...]
    metrics: ScenarioMetrics

    def __post_init__(self) -> None:
        if self.k <= 0:
            raise ValueError("scenario result k must be positive")
        if not 0.0 <= self.acceptance_probability <= 1.0:
            raise ValueError("scenario result acceptance_probability must be within [0.0, 1.0]")
        outcome_ids = [outcome.request_id for outcome in self.outcomes]
        if len(outcome_ids) != len(set(outcome_ids)):
            raise ValueError("scenario result outcome request ids must be unique")
