"""Finite deterministic workflow and retry decisions for M4.1."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from src.verified_charging.agents.m4.contracts import GroundedConstraint


class WorkflowFailureKind(StrEnum):
    TRANSIENT_TOOL_FAILURE = "TRANSIENT_TOOL_FAILURE"
    MALFORMED_TOOL_RESULT = "MALFORMED_TOOL_RESULT"
    PROVEN_INFEASIBLE = "PROVEN_INFEASIBLE"
    UNRESOLVED = "UNRESOLVED"


class WorkflowOutcomeKind(StrEnum):
    RETRY_SCHEDULED = "RETRY_SCHEDULED"
    EXHAUSTED = "EXHAUSTED"
    SAFE_FAILURE = "SAFE_FAILURE"
    HUMAN_ESCALATION = "HUMAN_ESCALATION"


@dataclass(frozen=True, slots=True)
class OperationFingerprint:
    operation_name: str
    hard_constraints: tuple[GroundedConstraint, ...]


@dataclass(frozen=True, slots=True)
class WorkflowBudget:
    max_attempts: int

    def __post_init__(self) -> None:
        if self.max_attempts <= 0:
            raise ValueError("workflow max_attempts must be positive")


@dataclass(frozen=True, slots=True)
class WorkflowOutcome:
    kind: WorkflowOutcomeKind
    reason: str


@dataclass(frozen=True, slots=True)
class RetryPolicy:
    retryable_failures: frozenset[WorkflowFailureKind]

    def decide(
        self,
        budget: WorkflowBudget,
        attempts_already_made: int,
        failure: WorkflowFailureKind,
        original: OperationFingerprint,
        retry: OperationFingerprint,
    ) -> WorkflowOutcome:
        if failure is WorkflowFailureKind.PROVEN_INFEASIBLE:
            return WorkflowOutcome(WorkflowOutcomeKind.SAFE_FAILURE, "proven infeasibility is not retryable")
        if original != retry:
            return WorkflowOutcome(WorkflowOutcomeKind.SAFE_FAILURE, "retry changed operation or hard constraints")
        if failure not in self.retryable_failures:
            return WorkflowOutcome(WorkflowOutcomeKind.HUMAN_ESCALATION, "failure is not allowlisted for retry")
        if attempts_already_made >= budget.max_attempts:
            return WorkflowOutcome(WorkflowOutcomeKind.EXHAUSTED, "finite workflow attempt budget exhausted")
        return WorkflowOutcome(WorkflowOutcomeKind.RETRY_SCHEDULED, "same operation retry is allowlisted")
