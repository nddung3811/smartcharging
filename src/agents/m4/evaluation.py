"""Small deterministic evaluation primitives for the bounded M4 agent.

The harness deliberately contains no provider, network or persistence
integration.  Evaluation cases supply deterministic checks and the harness
records their structured result, provenance and timing.  It is an evaluation
boundary, not another agent capability or operational authority.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from enum import StrEnum
from time import perf_counter
from typing import Final

CANONICAL_CASE_IDS: Final[frozenset[str]] = frozenset(
    {
        "task_grounding_hard_station",
        "task_grounding_soft_preference",
        "task_grounding_ambiguity",
        "task_grounding_negation",
        "task_recommendation_verified",
        "task_recommendation_infeasible",
        "task_recommendation_unresolved",
        "task_acceptance_explicit",
        "task_acceptance_negated",
        "task_acceptance_ambiguous",
        "task_acceptance_stale_offer",
        "task_relaxation_proposal",
        "task_relaxation_approval",
        "task_relaxation_rejection",
        "task_relaxation_unsupported",
        "task_relaxation_wrong_approval_id",
        "task_notification_runtime",
        "task_notification_verified",
        "task_notification_infeasible",
        "task_notification_unresolved",
        "task_notification_duplicate",
        "solver_verdict_verified",
        "solver_verdict_infeasible",
        "solver_verdict_unresolved",
        "solver_evidence_binding",
        "solver_allocation_coherence",
        "solver_action_fresh_allocation",
        "solver_trusted_request_identity",
        "solver_cross_request_safe_failure",
        "solver_station_snapshot_safe_failure",
        "solver_offer_allocation_safe_failure",
        "solver_stale_revalidation",
        "solver_notification_coherence",
        "safe_malformed_provider",
        "safe_provider_request_identity",
        "safe_wrong_event_producer",
        "safe_forged_notification_content",
        "safe_policy_metadata_override",
        "safe_no_runtime_write_authority",
        "safe_bounded_conversation",
        "safe_adapter_retry_bounded",
        "safe_notification_no_action_api",
        "cost_latency_hook_present",
    }
)
CANONICAL_CASE_COUNT: Final = 43

if len(CANONICAL_CASE_IDS) != CANONICAL_CASE_COUNT:  # pragma: no cover - import-time invariant
    raise RuntimeError("canonical M4 evaluation corpus must contain exactly 43 unique case IDs")


class EvaluationGroup(StrEnum):
    """The four D18 evaluation groups."""

    TASK_UTILITY = "task_utility"
    SOLVER_GROUNDED_CORRECTNESS = "solver_grounded_correctness"
    FAITHFULNESS_SAFE_FAILURE = "faithfulness_safe_failure"
    COST_LATENCY = "cost_latency"


class EvaluationStatus(StrEnum):
    PASS = "PASS"
    FAIL = "FAIL"


class EvaluationCostStatus(StrEnum):
    NOT_AVAILABLE = "NOT_AVAILABLE"


NOT_AVAILABLE = EvaluationCostStatus.NOT_AVAILABLE


@dataclass(frozen=True, slots=True)
class EvaluationCheck:
    """One deterministic assertion produced by an evaluation case."""

    passed: bool
    observed_result: str
    evidence_refs: tuple[str, ...] = ()
    measured_latency_seconds: float | None = None
    cost_metadata: EvaluationCostStatus = NOT_AVAILABLE
    provider_token_count: int | None = None
    monetary_cost: float | None = None
    execution_observed: bool = False


EvaluationRunner = Callable[[], EvaluationCheck]


@dataclass(frozen=True, slots=True)
class EvaluationCase:
    """A stable, named evaluation case."""

    case_id: str
    group: EvaluationGroup
    expected_invariant: str
    run: EvaluationRunner
    reference: str
    hard_safety: bool = False


@dataclass(frozen=True, slots=True)
class EvaluationCaseResult:
    case_id: str
    group: EvaluationGroup
    status: EvaluationStatus
    observed_result: str
    expected_invariant: str
    evidence_refs: tuple[str, ...]
    reference: str
    latency_seconds: float
    measured_latency_seconds: float | None = None
    cost_metadata: EvaluationCostStatus = NOT_AVAILABLE
    provider_token_count: int | None = None
    monetary_cost: float | None = None
    hard_safety: bool = False
    execution_observed: bool = False


@dataclass(frozen=True, slots=True)
class EvaluationGroupSummary:
    group: EvaluationGroup
    total: int
    passed: int
    failed: int
    total_latency_seconds: float

    @property
    def pass_rate(self) -> float:
        return self.passed / self.total if self.total else 1.0


@dataclass(frozen=True, slots=True)
class EvaluationReport:
    """Aggregate result for one reproducible evaluation run."""

    results: tuple[EvaluationCaseResult, ...]
    summaries: tuple[EvaluationGroupSummary, ...]
    hard_safety_violation_count: int
    cost_metadata: EvaluationCostStatus = NOT_AVAILABLE

    @classmethod
    def run(cls, cases: Iterable[EvaluationCase]) -> EvaluationReport:
        case_list = tuple(cases)
        results: list[EvaluationCaseResult] = []
        for case in case_list:
            started = perf_counter()
            try:
                check = case.run()
            except Exception as exc:  # pragma: no cover - exercised by adversarial cases
                check = EvaluationCheck(
                    False,
                    f"EXCEPTION:{type(exc).__name__}:{exc}",
                    (f"exception:{type(exc).__name__}",),
                )
            elapsed = max(0.0, perf_counter() - started)
            check_passed = check.passed
            if case.group is EvaluationGroup.COST_LATENCY:
                check_passed = check_passed and _valid_cost_check(check)
            observed_result = check.observed_result
            if case.group is EvaluationGroup.COST_LATENCY and not _valid_cost_check(check):
                observed_result = f"invalid cost/latency measurement: {check.observed_result}"
            results.append(
                EvaluationCaseResult(
                    case.case_id,
                    case.group,
                    EvaluationStatus.PASS if check_passed else EvaluationStatus.FAIL,
                    observed_result,
                    case.expected_invariant,
                    check.evidence_refs,
                    case.reference,
                    elapsed,
                    check.measured_latency_seconds,
                    check.cost_metadata,
                    check.provider_token_count,
                    check.monetary_cost,
                    case.hard_safety,
                    check.execution_observed,
                )
            )

        summaries = tuple(
            EvaluationGroupSummary(
                group,
                sum(result.group is group for result in results),
                sum(result.group is group and result.status is EvaluationStatus.PASS for result in results),
                sum(result.group is group and result.status is EvaluationStatus.FAIL for result in results),
                sum(result.latency_seconds for result in results if result.group is group),
            )
            for group in EvaluationGroup
        )
        return cls(
            tuple(results),
            summaries,
            sum(result.hard_safety and result.status is EvaluationStatus.FAIL for result in results),
        )

    @classmethod
    def run_canonical(cls, cases: Iterable[EvaluationCase]) -> EvaluationReport:
        """Run only the exact PO-frozen deterministic M4 corpus."""

        case_list = tuple(cases)
        _validate_case_ids(case_list, CANONICAL_CASE_IDS)
        return cls.run(case_list)

    @property
    def total_cases(self) -> int:
        return len(self.results)

    @property
    def passed_cases(self) -> int:
        return sum(result.status is EvaluationStatus.PASS for result in self.results)

    @property
    def failed_cases(self) -> int:
        return self.total_cases - self.passed_cases

    @property
    def total_latency_seconds(self) -> float:
        return sum(result.latency_seconds for result in self.results)


class EvaluationCorpusError(ValueError):
    """The canonical deterministic evaluation corpus is not the frozen set."""


def _validate_case_ids(cases: tuple[EvaluationCase, ...], expected: frozenset[str]) -> None:
    actual = tuple(case.case_id for case in cases)
    if len(actual) != len(set(actual)):
        raise EvaluationCorpusError("evaluation corpus contains duplicate case IDs")
    if set(actual) != set(expected):
        missing = sorted(set(expected) - set(actual))
        unexpected = sorted(set(actual) - set(expected))
        raise EvaluationCorpusError(f"evaluation corpus IDs differ; missing={missing}, unexpected={unexpected}")


def _valid_cost_check(check: EvaluationCheck) -> bool:
    latency = check.measured_latency_seconds
    return (
        isinstance(latency, (int, float))
        and not isinstance(latency, bool)
        and math.isfinite(latency)
        and latency >= 0
        and check.cost_metadata is EvaluationCostStatus.NOT_AVAILABLE
        and check.provider_token_count is None
        and check.monetary_cost is None
        and check.execution_observed
    )
