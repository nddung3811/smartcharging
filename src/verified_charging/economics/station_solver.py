"""Opt-in M5.3.2 cost objective over the isolated M3.1 station model.

This module owns economics and imports M3 private construction primitives; the
legacy M3 module deliberately has no dependency back to ``src.economics``.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from math import gcd, isfinite, lcm, nextafter

import cvxpy as cp

from src.verified_charging.economics.evaluator import evaluate_operating_cost
from src.verified_charging.economics.models import (
    CostAwareStationOptimizationInput,
    CostAwareStationOptimizationResult,
    EconomicProofStatus,
    ObjectiveOrderCertificate,
    TariffSchedule,
)
from src.verified_charging.optimization import station_optimizer as m3
from src.verified_charging.optimization.contracts import (
    NORMALIZATION_DECIMALS,
    OptimizationStatus,
    ProvenStage,
    StationOptimizationInput,
    StationOptimizationResult,
    VerificationStatus,
)

_HIGHS_SMALL_VALUE = 1e-9
_HIGHS_LARGE_VALUE = 1e15
_HIGHS_INFINITY = 1e20
_HIGHS_PRIMAL_TOLERANCE = 1e-7


@dataclass(frozen=True, slots=True)
class _CompiledObjective:
    certificate: ObjectiveOrderCertificate
    expression: cp.Expression
    coefficients: dict[int, Fraction]


def optimize_station_cost_aware(
    request: CostAwareStationOptimizationInput,
    *,
    time_limit_seconds: float | None = None,
) -> CostAwareStationOptimizationResult:
    """Optimize M3.1 lexicographically, inserting cost after service proof."""
    invalid = _phase_a(request.tariff_schedule, request.expected_currency)
    if invalid is not None:
        return _result(_economic_error("invalid economic input"), invalid, None, "phase-A validation failed")
    if m3._faulted_connected_charging(request.station_input):
        return _result(
            _empty_infeasible(), EconomicProofStatus.NOT_RUN, None, "physical infeasibility before economic stage"
        )
    try:
        model = m3._build_model(request.station_input)
        stage_zero = _run(cp.Minimize(0), model.constraints, time_limit_seconds)
        if stage_zero.status == cp.INFEASIBLE:
            return _result(
                _empty_infeasible(), EconomicProofStatus.NOT_RUN, None, "physical infeasibility before economic stage"
            )
        if stage_zero.status != cp.OPTIMAL:
            return _result(
                _safe_m3_result(request.station_input, model, stage_zero, None),
                EconomicProofStatus.UNPROVEN,
                None,
                "protected-feasibility proof unavailable",
            )

        proof = ProvenStage.PROTECTED_FEASIBILITY
        constraints = list(model.constraints)
        if model.candidate is not None:
            assert model.candidate_served is not None
            served_stage = _run(cp.Maximize(model.candidate_served), constraints, time_limit_seconds)
            if served_stage.status != cp.OPTIMAL:
                return _result(
                    _safe_m3_result(request.station_input, model, served_stage, proof),
                    EconomicProofStatus.UNPROVEN,
                    None,
                    "candidate-service proof unavailable",
                )
            proof = ProvenStage.CANDIDATE_SERVICE
            constraints.append(model.candidate_served == round(float(served_stage.value)))

        compiled_or_reason = _phase_b_compile(model, request.tariff_schedule)
        if isinstance(compiled_or_reason, EconomicProofStatus):
            return _result(
                _safe_m3_result(request.station_input, model, stage_zero, proof),
                compiled_or_reason,
                None,
                "tariff coverage or objective admission failed",
            )
        compiled = compiled_or_reason
        economic_stage = _run(cp.Minimize(compiled.expression), constraints, time_limit_seconds)
        if economic_stage.status != cp.OPTIMAL or not _complete_incumbent(model):
            return _result(
                _safe_m3_result(request.station_input, model, economic_stage, proof),
                EconomicProofStatus.UNPROVEN,
                None,
                "economic proof unavailable",
            )

        snapshot = _publish_snapshot(request, model, economic_stage, proof)
        if snapshot is None:
            return _result(
                _safe_m3_result(request.station_input, model, economic_stage, proof),
                EconomicProofStatus.RECONCILIATION_FAILED,
                compiled.certificate,
                "economic snapshot failed physical verification",
            )
        frozen = [*constraints, compiled.expression <= _freeze_upper_bound(economic_stage.value)]
        final = _finish_later_objectives(request.station_input, model, frozen, time_limit_seconds, snapshot)
        published = final or snapshot
        evaluation = evaluate_operating_cost(published.charging_slices, tariff=request.tariff_schedule)
        if evaluation.status.value != "EVALUATED":
            return _result(
                published,
                EconomicProofStatus.RECONCILIATION_FAILED,
                compiled.certificate,
                "M5.1 reconciliation unavailable",
            )
        snapshot_evaluation = evaluate_operating_cost(snapshot.charging_slices, tariff=request.tariff_schedule)
        if (
            snapshot_evaluation.total_cost is None
            or evaluation.total_cost is None
            or evaluation.total_cost > snapshot_evaluation.total_cost
        ):
            published = snapshot
            evaluation = snapshot_evaluation
        return CostAwareStationOptimizationResult(
            published, EconomicProofStatus.PROVEN_OPTIMAL, evaluation, compiled.certificate, None
        )
    except cp.SolverError:
        return _result(
            _economic_error("solver error before economic proof"),
            EconomicProofStatus.NOT_RUN,
            None,
            "solver error before economic proof",
        )
    except Exception:
        # The typed surface is deliberately fail-closed; legacy behavior remains untouched.
        return _result(
            _economic_error("economic internal error"),
            EconomicProofStatus.RECONCILIATION_FAILED,
            None,
            "economic internal error",
        )


def _phase_a(tariff: TariffSchedule | None, expected_currency: str) -> EconomicProofStatus | None:
    if tariff is None or tariff.currency != expected_currency:
        return EconomicProofStatus.INVALID_INPUT
    if tuple(tariff.windows) != tuple(sorted(tariff.windows, key=lambda item: (item.start_minute, item.end_minute))):
        return EconomicProofStatus.INVALID_INPUT
    return None


def _phase_b_compile(model: m3._Model, tariff: TariffSchedule | None) -> _CompiledObjective | EconomicProofStatus:
    assert tariff is not None
    coefficients: dict[int, Fraction] = {}
    for index, segment in enumerate(model.segments):
        coefficient = _coefficient(segment.start_minute, segment.end_minute, tariff)
        if coefficient is None:
            # Conservatively every eligible power variable is economically relevant.
            if any(key[2] == index and _variable_upper_bound(model, key) > 0 for key in model.power):
                return EconomicProofStatus.INVALID_INPUT
            coefficient = Fraction(0)
        coefficients[index] = coefficient
    return _compile_integer_objective(model, coefficients)


def _coefficient(start: int, end: int, tariff: TariffSchedule) -> Fraction | None:
    cursor = start
    total = Fraction(0)
    for window in tariff.windows:
        if window.end_minute <= cursor or window.start_minute >= end:
            continue
        if window.start_minute > cursor:
            return None
        overlap_end = min(end, window.end_minute)
        total += Fraction(overlap_end - cursor, 60) * _fraction_from_decimal(window.price_per_kwh)
        cursor = overlap_end
        if cursor == end:
            return total
    return total if cursor == end else None


def _fraction_from_decimal(value: Decimal) -> Fraction:
    sign, digits, exponent = value.as_tuple()
    decimal_exponent = int(exponent)
    numerator = int("".join(str(item) for item in digits) or "0") * (-1 if sign else 1)
    return (
        Fraction(numerator * (10**decimal_exponent), 1)
        if decimal_exponent >= 0
        else Fraction(numerator, 10 ** (-decimal_exponent))
    )


def _compile_integer_objective(
    model: m3._Model, coefficients: dict[int, Fraction]
) -> _CompiledObjective | EconomicProofStatus:
    scale: int = 1
    for coefficient in coefficients.values():
        scale = lcm(scale, coefficient.denominator)
    integers: dict[int, int] = {
        index: value.numerator * (scale // value.denominator) for index, value in coefficients.items()
    }
    nonzero: list[int] = [abs(integer) for integer in integers.values() if integer]
    divisor: int = 0
    for integer in nonzero:
        divisor = integer if divisor == 0 else gcd(divisor, integer)
    divisor = divisor or 1
    reduced: dict[int, int] = {index: value // divisor for index, value in integers.items()}
    values = tuple(reduced.values())
    if any(int(float(value)) != value for value in values):
        return EconomicProofStatus.UNSUPPORTED_ECONOMIC_CONTEXT
    if any(value and (abs(value) < _HIGHS_SMALL_VALUE or abs(value) >= _HIGHS_LARGE_VALUE) for value in values):
        return EconomicProofStatus.UNSUPPORTED_ECONOMIC_CONTEXT
    upper_bound_sum = sum(
        abs(reduced[index]) * _variable_upper_bound(model, key) for key in model.power for index in (key[2],)
    )
    if not isfinite(upper_bound_sum) or upper_bound_sum >= _HIGHS_INFINITY:
        return EconomicProofStatus.UNSUPPORTED_ECONOMIC_CONTEXT
    expression = cp.sum([reduced[index] * variable for (_, _, index), variable in model.power.items()])
    certificate = ObjectiveOrderCertificate(
        tuple(
            sorted((index, coefficients[index].numerator, coefficients[index].denominator) for index in coefficients)
        ),
        scale,
        divisor,
        tuple(sorted(reduced.items())),
        True,
        True,
    )
    return _CompiledObjective(certificate, expression, coefficients)


def _variable_upper_bound(model: m3._Model, key: tuple[str, str, int]) -> float:
    request_id, charger_id, index = key
    session = next(
        (item for item in (*model.sessions, model.candidate) if item is not None and item.request_id == request_id),
        None,
    )
    charger = next((item for item in model.chargers if item.id == charger_id), None)
    if session is None or charger is None or not m3._eligible(session, model.segments[index]):
        return 0.0
    return min(session.max_power_kw, charger.max_power_kw)


def _run(
    objective: cp.Minimize | cp.Maximize, constraints: list[cp.Constraint], time_limit_seconds: float | None
) -> cp.Problem:
    options: dict[str, float | int] = {"mip_abs_gap": 0.0, "mip_rel_gap": 0.0, "simplex_scale_strategy": 0}
    if time_limit_seconds is not None:
        options["time_limit"] = time_limit_seconds
    problem = cp.Problem(objective, constraints)
    problem.solve(solver=cp.HIGHS, **options)
    return problem


def _complete_incumbent(model: m3._Model) -> bool:
    variables = [*model.assignment.values(), *model.power.values(), *model.completion.values()]
    return all(variable.value is not None and isfinite(float(variable.value)) for variable in variables)


def _freeze_upper_bound(value: float | None) -> float:
    if value is None or not isfinite(float(value)):
        raise ValueError("economic objective is not finite")
    # no scaling mode records row scale r=1; the named backend tolerance is evidence, not a business epsilon.
    return nextafter(_scalar(value) + _HIGHS_PRIMAL_TOLERANCE, float("inf"))


def _publish_snapshot(
    request: CostAwareStationOptimizationInput, model: m3._Model, problem: cp.Problem, proof: ProvenStage
) -> StationOptimizationResult | None:
    result = _safe_m3_result(request.station_input, model, problem, proof)
    return result if result.verification_status is VerificationStatus.PASS else None


def _finish_later_objectives(
    input_value: StationOptimizationInput,
    model: m3._Model,
    constraints: list[cp.Constraint],
    time_limit: float | None,
    snapshot: StationOptimizationResult,
) -> StationOptimizationResult | None:
    # Completion and stable canonicalization remain lexicographically after cost.
    optimization_input = input_value
    if (
        model.candidate is not None
        and model.candidate_served is not None
        and round(_scalar(model.candidate_served.value)) == 1
    ):
        candidate_completion = m3._completion_expression(model, model.candidate)
        stage = _run(cp.Minimize(candidate_completion), constraints, time_limit)
        if stage.status != cp.OPTIMAL:
            return None
        constraints.append(candidate_completion == round(float(stage.value)))
    completion_sum = cp.sum([m3._completion_expression(model, session) for session in model.sessions])
    stage = _run(cp.Minimize(completion_sum), constraints, time_limit)
    if stage.status != cp.OPTIMAL:
        return None
    constraints.append(completion_sum == round(float(stage.value)))
    canonical = _canonicalize(model, constraints, time_limit)
    if canonical is None or not _complete_incumbent(model):
        return None
    result = _safe_m3_result(
        optimization_input, model, canonical, ProvenStage.CANONICAL_SOLUTION, OptimizationStatus.OPTIMAL
    )
    return result if result.verification_status is VerificationStatus.PASS else None


def _canonicalize(model: m3._Model, constraints: list[cp.Constraint], time_limit: float | None) -> cp.Problem | None:
    frozen = list(constraints)
    for assignment_key in sorted(model.assignment):
        variable = model.assignment[assignment_key]
        problem = _run(cp.Maximize(variable), frozen, time_limit)
        if problem.status != cp.OPTIMAL:
            return None
        frozen.append(variable == round(float(problem.value)))
    for index, _ in enumerate(model.segments):
        variables = [value for (_, _, variable_index), value in model.power.items() if variable_index == index]
        stage = _run(cp.Maximize(cp.sum(variables)), frozen, time_limit)
        if stage.status != cp.OPTIMAL:
            return None
        frozen.append(cp.sum(variables) == round(float(stage.value), NORMALIZATION_DECIMALS))
        for power_key in sorted(model.power):
            if power_key[2] != index:
                continue
            variable = model.power[power_key]
            stage = _run(cp.Maximize(variable), frozen, time_limit)
            if stage.status != cp.OPTIMAL:
                return None
            frozen.append(variable == round(float(stage.value), NORMALIZATION_DECIMALS))
    return _run(cp.Minimize(0), frozen, time_limit)


def _safe_m3_result(
    input_value: StationOptimizationInput,
    model: m3._Model,
    problem: cp.Problem,
    proof: ProvenStage | None,
    status: OptimizationStatus = OptimizationStatus.FEASIBLE,
) -> StationOptimizationResult:
    return m3._publish(input_value, model, problem, proof, status)


def _empty_infeasible() -> StationOptimizationResult:
    return m3._empty(
        OptimizationStatus.INFEASIBLE, "protected obligations infeasible", ProvenStage.PROTECTED_FEASIBILITY
    )


def _economic_error(reason: str) -> StationOptimizationResult:
    return m3._empty(OptimizationStatus.ERROR, reason, None)


def _result(
    result: StationOptimizationResult,
    status: EconomicProofStatus,
    certificate: ObjectiveOrderCertificate | None,
    reason: str | None,
) -> CostAwareStationOptimizationResult:
    evaluation = None
    return CostAwareStationOptimizationResult(result, status, evaluation, certificate, reason)


def _scalar(value: object) -> float:
    try:
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError) as error:
        raise ValueError("solver objective is not scalar") from error
