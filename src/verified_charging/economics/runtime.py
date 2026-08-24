"""Opt-in, future-only economic reoptimization over the M3.2 rolling model."""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from math import gcd, lcm

import cvxpy as cp

from src.verified_charging.economics.evaluator import evaluate_operating_cost
from src.verified_charging.economics.models import EconomicProofStatus, OperatingCostEvaluation, TariffSchedule
from src.verified_charging.optimization.contracts import OptimizationStatus, VerificationStatus
from src.verified_charging.runtime import rolling_solver as rolling
from src.verified_charging.runtime.adapter import build_rolling_view
from src.verified_charging.runtime.models import ReferencePlan, StationRuntimeState


@dataclass(frozen=True, slots=True)
class CostAwareRuntimeReoptimizationResult:
    """Read-only M5 evidence around an uninstalled M3.2 future plan."""

    rolling_result: rolling.RollingSolveResult
    economic_proof_status: EconomicProofStatus
    economic_evaluation: OperatingCostEvaluation | None
    reason: str | None


def reoptimize_runtime_cost_aware(
    state: StationRuntimeState,
    *,
    tariff_schedule: TariffSchedule | None,
    expected_currency: str,
    prior_reference: ReferencePlan | None = None,
    time_limit_seconds: float | None = None,
) -> CostAwareRuntimeReoptimizationResult:
    """Choose a lower-cost future plan without mutating runtime state.

    This intentionally does not invoke Transaction A/B or install a reference
    plan.  Callers retain the existing typed runtime transition authority.
    """
    if tariff_schedule is None or tariff_schedule.currency != expected_currency:
        return _result(
            _error("invalid economic input"), EconomicProofStatus.INVALID_INPUT, None, "phase-A validation failed"
        )
    try:
        view = build_rolling_view(state, prior_reference or state.reference_plan)
        model = rolling._build_model(view)
        feasibility = rolling._run(cp.Minimize(0), model.constraints, time_limit_seconds)
        if feasibility.status == cp.INFEASIBLE:
            return _result(_infeasible(), EconomicProofStatus.NOT_RUN, None, "protected runtime obligations infeasible")
        if feasibility.status != cp.OPTIMAL:
            return _result(
                _error(str(feasibility.status)),
                EconomicProofStatus.UNPROVEN,
                None,
                "runtime feasibility proof unavailable",
            )
        constraints = list(model.constraints)
        cost = _cost_expression(model, tariff_schedule)
        if cost is None:
            return _result(
                _error("tariff coverage gap"), EconomicProofStatus.INVALID_INPUT, None, "phase-B tariff coverage gap"
            )
        economic_stage = rolling._run(cp.Minimize(cost), constraints, time_limit_seconds)
        if economic_stage.status != cp.OPTIMAL:
            return _result(
                _error(str(economic_stage.status)), EconomicProofStatus.UNPROVEN, None, "economic proof unavailable"
            )
        # Preserve the solved cost exactly enough for solver feasibility; final
        # publication is still independently checked by M3.2's verifier.
        constraints.append(cost <= float(economic_stage.value) + 1e-7)
        completion = _completion_expression(model)
        completion_stage = rolling._run(cp.Minimize(completion), constraints, time_limit_seconds)
        if completion_stage.status != cp.OPTIMAL:
            return _result(
                _error(str(completion_stage.status)),
                EconomicProofStatus.UNPROVEN,
                None,
                "post-cost completion proof unavailable",
            )
        constraints.append(completion == round(float(completion_stage.value)))
        final = rolling._run(cp.Minimize(0), constraints, time_limit_seconds)
        if final.status != cp.OPTIMAL:
            return _result(
                _error(str(final.status)), EconomicProofStatus.UNPROVEN, None, "post-cost publication unavailable"
            )
        snapshot = rolling._snapshot(model)
        published = rolling._publish_snapshot(
            model, snapshot, rolling.RollingProofStage.PROTECTED_COMPLETION, OptimizationStatus.FEASIBLE
        )
        if published.verification_status is not VerificationStatus.PASS:
            return _result(published, EconomicProofStatus.RECONCILIATION_FAILED, None, "runtime verifier failed")
        evaluation = evaluate_operating_cost(published.charging_slices, tariff=tariff_schedule)
        if evaluation.total_cost is None:
            return _result(
                published, EconomicProofStatus.RECONCILIATION_FAILED, evaluation, "M5.1 evaluation unavailable"
            )
        # The rolling backend does not yet expose the M5.3.2 raw-incumbent and
        # numeric certificate data, so it never overclaims PROVEN_OPTIMAL.
        return _result(
            published, EconomicProofStatus.UNPROVEN, evaluation, "runtime cost selected; numeric proof unavailable"
        )
    except cp.SolverError:
        return _result(_error("solver error"), EconomicProofStatus.NOT_RUN, None, "solver error")
    except rolling._NoCompatibleChargerError:
        return _result(_infeasible(), EconomicProofStatus.NOT_RUN, None, "protected runtime obligations infeasible")
    except (KeyError, ValueError):
        return _result(
            _error("runtime economic input error"),
            EconomicProofStatus.INVALID_INPUT,
            None,
            "invalid runtime economic input",
        )


def _completion_expression(model: rolling._Model) -> cp.Expression:
    return cp.sum(
        [
            variable * model.view.canonical_segments[index].end_minute
            for (_request, index), variable in model.completion.items()
        ]
    )


def _cost_expression(model: rolling._Model, tariff: TariffSchedule) -> cp.Expression | None:
    coefficients: dict[int, Fraction] = {}
    for index, segment in enumerate(model.view.canonical_segments):
        coefficient = _coefficient(segment.start_minute, segment.end_minute, tariff)
        if coefficient is None and any(key[2] == index for key in model.power):
            return None
        coefficients[index] = coefficient or Fraction(0)
    scale = 1
    for coefficient in coefficients.values():
        scale = lcm(scale, coefficient.denominator)
    integers = {
        index: coefficient.numerator * (scale // coefficient.denominator) for index, coefficient in coefficients.items()
    }
    divisor = 0
    for value in integers.values():
        if value:
            divisor = abs(value) if divisor == 0 else gcd(divisor, abs(value))
    divisor = divisor or 1
    reduced = {index: value // divisor for index, value in integers.items()}
    if any(int(float(value)) != value for value in reduced.values()):
        return None
    return cp.sum([reduced[index] * variable for (_request, _charger, index), variable in model.power.items()])


def _coefficient(start: int, end: int, tariff: TariffSchedule) -> Fraction | None:
    cursor = start
    total = Fraction(0)
    for window in tariff.windows:
        if window.end_minute <= cursor or window.start_minute >= end:
            continue
        if window.start_minute > cursor:
            return None
        finish = min(end, window.end_minute)
        total += Fraction(finish - cursor, 60) * Fraction(window.price_per_kwh)
        cursor = finish
        if cursor == end:
            return total
    return total if cursor == end else None


def _error(reason: str) -> rolling.RollingSolveResult:
    return rolling._empty(OptimizationStatus.ERROR, reason, None)


def _infeasible() -> rolling.RollingSolveResult:
    return rolling._empty(
        OptimizationStatus.INFEASIBLE,
        "protected obligations infeasible",
        rolling.RollingProofStage.PROTECTED_FEASIBILITY,
    )


def _result(
    rolling_result: rolling.RollingSolveResult,
    status: EconomicProofStatus,
    evaluation: OperatingCostEvaluation | None,
    reason: str | None,
) -> CostAwareRuntimeReoptimizationResult:
    return CostAwareRuntimeReoptimizationResult(rolling_result, status, evaluation, reason)
