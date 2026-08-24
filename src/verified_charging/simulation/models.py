"""Structured results for deterministic M1.2 state transitions."""

from dataclasses import dataclass
from enum import StrEnum

from src.verified_charging.domain import AcceptedPlan, ValidationResult


class TransitionFailureCode(StrEnum):
    DUPLICATE_REQUEST = "DUPLICATE_REQUEST"
    REQUEST_NOT_FOUND = "REQUEST_NOT_FOUND"
    STATION_NOT_FOUND = "STATION_NOT_FOUND"
    CHARGER_NOT_FOUND = "CHARGER_NOT_FOUND"
    CHARGER_NOT_FAULTED = "CHARGER_NOT_FAULTED"
    CLOCK_REGRESSION = "CLOCK_REGRESSION"
    EVENT_IN_PAST = "EVENT_IN_PAST"
    REQUEST_NOT_QUEUED = "REQUEST_NOT_QUEUED"
    CANDIDATE_IN_PAST = "CANDIDATE_IN_PAST"
    CANDIDATE_BEFORE_ARRIVAL = "CANDIDATE_BEFORE_ARRIVAL"
    VALIDATION_FAILED = "VALIDATION_FAILED"
    RECOVERY_LIFECYCLE_INVALID = "RECOVERY_LIFECYCLE_INVALID"


@dataclass(frozen=True, slots=True)
class TransitionResult:
    """Outcome of a state/lifecycle operation, separate from validation."""

    is_success: bool
    failure_code: TransitionFailureCode | None = None
    affected_request_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.is_success and self.failure_code is not None:
            raise ValueError("successful transition results must not have a failure code")
        if not self.is_success and self.failure_code is None:
            raise ValueError("failed transition results must have a failure code")

    @classmethod
    def success(cls, *, affected_request_ids: tuple[str, ...] = ()) -> "TransitionResult":
        return cls(is_success=True, affected_request_ids=affected_request_ids)

    @classmethod
    def failure(cls, code: TransitionFailureCode) -> "TransitionResult":
        return cls(is_success=False, failure_code=code)


@dataclass(frozen=True, slots=True)
class CommitCandidateResult:
    """Combined lifecycle result, validation evidence, and committed plan."""

    transition_result: TransitionResult
    validation_result: ValidationResult | None
    accepted_plan: AcceptedPlan | None

    def __post_init__(self) -> None:
        if self.transition_result.is_success:
            if self.validation_result is None or not self.validation_result.is_valid:
                raise ValueError("successful commits require a valid validation result")
            if self.accepted_plan is None:
                raise ValueError("successful commits require an accepted plan")
            return

        if self.transition_result.failure_code is TransitionFailureCode.VALIDATION_FAILED:
            if self.validation_result is None or self.validation_result.is_valid:
                raise ValueError("validation failures require an invalid validation result")
            if self.accepted_plan is not None:
                raise ValueError("validation failures must not contain an accepted plan")
            return

        if self.validation_result is not None:
            raise ValueError("lifecycle failures must not contain a validation result")
        if self.accepted_plan is not None:
            raise ValueError("lifecycle failures must not contain an accepted plan")


@dataclass(frozen=True, slots=True)
class ReplanPreparationResult:
    """Outcome of atomically moving an affected request back to the queue."""

    transition_result: TransitionResult
    superseded_plan: AcceptedPlan | None

    def __post_init__(self) -> None:
        if self.transition_result.is_success and self.superseded_plan is None:
            raise ValueError("successful replan preparation requires a superseded plan")
        if not self.transition_result.is_success and self.superseded_plan is not None:
            raise ValueError("failed replan preparation must not contain a superseded plan")
