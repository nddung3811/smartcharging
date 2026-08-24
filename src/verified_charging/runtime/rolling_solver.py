"""M3.2 rolling MIP with frozen lexicographic objectives."""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import StrEnum

import cvxpy as cp

from src.verified_charging.domain.charging import ChargerStatus
from src.verified_charging.optimization.contracts import (
    ENERGY_TOLERANCE_KWH,
    NORMALIZATION_DECIMALS,
    POWER_TOLERANCE_KW,
    ChargingSlice,
    OptimizationStatus,
    SessionAssignment,
    VerificationStatus,
)
from src.verified_charging.runtime.adapter import (
    CanonicalSegment,
    RollingCharger,
    RollingOptimizationView,
    RollingProtectedSession,
)
from src.verified_charging.runtime.models import RuntimePhase
from src.verified_charging.runtime.rolling_verification import verify_rolling_plan


class RollingProofStage(StrEnum):
    PROTECTED_FEASIBILITY = "PROTECTED_FEASIBILITY"
    PROTECTED_COMPLETION = "PROTECTED_COMPLETION"
    ASSIGNMENT_CHURN = "ASSIGNMENT_CHURN"
    ACTIVITY_CHURN = "ACTIVITY_CHURN"
    CANONICAL_ASSIGNMENT = "CANONICAL_ASSIGNMENT"
    CANONICAL_SOLUTION = "CANONICAL_SOLUTION"


@dataclass(frozen=True, slots=True)
class RollingSolverMetadata:
    termination_reason: str
    highest_proven_stage: RollingProofStage | None


@dataclass(frozen=True, slots=True)
class RollingSolveResult:
    status: OptimizationStatus
    assignments: tuple[SessionAssignment, ...]
    charging_slices: tuple[ChargingSlice, ...]
    completion_by_request: tuple[tuple[str, int], ...]
    assignment_churn: int | None
    activity_churn: int | None
    verification_status: VerificationStatus
    solver_metadata: RollingSolverMetadata


@dataclass(frozen=True, slots=True)
class _Snapshot:
    assignments: tuple[SessionAssignment, ...]
    charging_slices: tuple[ChargingSlice, ...]
    completion_by_request: tuple[tuple[str, int], ...]
    assignment_churn: int
    activity_churn: int


class _NoCompatibleChargerError(Exception):
    pass


@dataclass(slots=True)
class _Model:
    view: RollingOptimizationView
    sessions: tuple[RollingProtectedSession, ...]
    charger_by_id: dict[str, RollingCharger]
    compatible: dict[str, tuple[RollingCharger, ...]]
    assignment: dict[tuple[str, str], cp.Variable]
    power: dict[tuple[str, str, int], cp.Variable]
    completion: dict[tuple[str, int], cp.Variable]
    activity: dict[tuple[str, int], cp.Variable]
    constraints: list[cp.Constraint]


def optimize_rolling_view(
    view: RollingOptimizationView, *, time_limit_seconds: float | None = None
) -> RollingSolveResult:
    """Solve all approved rolling stages without mutating or installing state."""
    try:
        model = _build_model(view)
        return _solve(model, time_limit_seconds)
    except _NoCompatibleChargerError:
        return _empty(
            OptimizationStatus.INFEASIBLE,
            "protected session has no compatible charger",
            RollingProofStage.PROTECTED_FEASIBILITY,
        )
    except cp.SolverError:
        return _empty(OptimizationStatus.ERROR, "solver error", None)
    except (KeyError, ValueError):
        return _empty(OptimizationStatus.ERROR, "rolling model input error", None)


def _build_model(view: RollingOptimizationView) -> _Model:
    sessions = tuple(sorted(view.protected_sessions, key=lambda item: item.request_id))
    charger_by_id = {item.charger_id: item for item in view.station.chargers}
    occupancy_by_charger = {item.charger_id: item.request_id for item in view.fixed_occupancies}
    compatible: dict[str, tuple[RollingCharger, ...]] = {}
    assignment: dict[tuple[str, str], cp.Variable] = {}
    power: dict[tuple[str, str, int], cp.Variable] = {}
    completion: dict[tuple[str, int], cp.Variable] = {}
    activity: dict[tuple[str, int], cp.Variable] = {}
    constraints: list[cp.Constraint] = []
    for session in sessions:
        if session.locked_charger_id is not None:
            candidates: tuple[RollingCharger, ...] = (charger_by_id[session.locked_charger_id],)
        else:
            candidates = tuple(
                charger
                for charger in view.station.chargers
                if charger.status is ChargerStatus.AVAILABLE
                and charger.connector_type is session.connector_type
                and charger.charger_id not in occupancy_by_charger
            )
        candidates = tuple(sorted(candidates, key=lambda item: item.charger_id))
        compatible[session.request_id] = candidates
        if not candidates:
            raise _NoCompatibleChargerError(session.request_id)
        for charger in candidates:
            key = (session.request_id, charger.charger_id)
            variable = cp.Variable(boolean=True, name=f"ra_{session.request_id}_{charger.charger_id}")
            assignment[key] = variable
            for index, segment in enumerate(view.canonical_segments):
                p = cp.Variable(nonneg=True, name=f"rp_{session.request_id}_{charger.charger_id}_{index}")
                power[(session.request_id, charger.charger_id, index)] = p
                constraints.append(p <= min(session.max_power_kw, charger.max_power_kw) * variable)
                if not _eligible(session, segment) or charger.status is ChargerStatus.FAULTED:
                    constraints.append(p == 0)
        constraints.append(cp.sum([assignment[(session.request_id, item.charger_id)] for item in candidates]) == 1)
        if session.locked_charger_id is not None:
            constraints.append(assignment[(session.request_id, session.locked_charger_id)] == 1)
        energy = _energy_expression(model_power=power, session=session, chargers=candidates, view=view)
        constraints.append(energy == session.remaining_energy_kwh)
        selectors: list[cp.Variable] = []
        for index, _segment in enumerate(view.canonical_segments):
            selector = cp.Variable(boolean=True, name=f"rc_{session.request_id}_{index}")
            completion[(session.request_id, index)] = selector
            selectors.append(selector)
            cumulative = cp.sum(
                [
                    power[(session.request_id, charger.charger_id, item_index)]
                    * view.canonical_segments[item_index].duration_minutes
                    / 60.0
                    for charger in candidates
                    for item_index in range(index + 1)
                ]
            )
            constraints.append(cumulative >= (session.remaining_energy_kwh - ENERGY_TOLERANCE_KWH) * selector)
        constraints.append(cp.sum(selectors) == 1)
        max_power = max(min(session.max_power_kw, item.max_power_kw) for item in candidates)
        for index, _segment in enumerate(view.canonical_segments):
            active = cp.Variable(boolean=True, name=f"rx_{session.request_id}_{index}")
            activity[(session.request_id, index)] = active
            total = cp.sum([power[(session.request_id, charger.charger_id, index)] for charger in candidates])
            constraints.append(total <= max_power * active)
            constraints.append(total >= POWER_TOLERANCE_KW * active)
    for charger in view.station.chargers:
        waiting = [
            assignment[(session.request_id, charger.charger_id)]
            for session in sessions
            if session.locked_charger_id is None and (session.request_id, charger.charger_id) in assignment
        ]
        if waiting:
            constraints.append(cp.sum(waiting) <= 1)
    for index, _segment in enumerate(view.canonical_segments):
        constraints.append(
            cp.sum([value for (_request, _charger, item_index), value in power.items() if item_index == index])
            <= view.station.site_power_cap_kw
        )
    return _Model(view, sessions, charger_by_id, compatible, assignment, power, completion, activity, constraints)


def _solve(model: _Model, time_limit_seconds: float | None) -> RollingSolveResult:
    if not model.sessions:
        valid, reason = verify_rolling_plan(model.view, (), (), ())
        if not valid:
            return _empty(
                OptimizationStatus.INVALID_RESULT,
                reason or "empty rolling result invalid",
                RollingProofStage.CANONICAL_SOLUTION,
                VerificationStatus.FAIL,
            )
        return RollingSolveResult(
            OptimizationStatus.OPTIMAL,
            (),
            (),
            (),
            0,
            0,
            VerificationStatus.PASS,
            RollingSolverMetadata("vacuous optimal", RollingProofStage.CANONICAL_SOLUTION),
        )
    feasibility = _run(cp.Minimize(0), model.constraints, time_limit_seconds)
    if feasibility.status == cp.INFEASIBLE:
        return _empty(
            OptimizationStatus.INFEASIBLE,
            "protected obligations infeasible",
            RollingProofStage.PROTECTED_FEASIBILITY,
        )
    if feasibility.status != cp.OPTIMAL:
        return _non_optimal(feasibility.status, None)
    constraints = list(model.constraints)
    completion_expression = cp.sum(
        [
            variable * model.view.canonical_segments[index].end_minute
            for (_request, index), variable in model.completion.items()
        ]
    )
    completion_problem = _run(cp.Minimize(completion_expression), constraints, time_limit_seconds)
    if completion_problem.status != cp.OPTIMAL:
        return _non_optimal(completion_problem.status, RollingProofStage.PROTECTED_FEASIBILITY)
    last_snapshot = _snapshot(model)
    constraints.append(completion_expression == round(float(completion_problem.value)))
    assignment_expression = _assignment_churn_expression(model)
    assignment_problem = _run(cp.Minimize(assignment_expression), constraints, time_limit_seconds)
    if assignment_problem.status != cp.OPTIMAL:
        return _publish_snapshot(
            model, last_snapshot, RollingProofStage.PROTECTED_COMPLETION, OptimizationStatus.FEASIBLE
        )
    last_snapshot = _snapshot(model)
    constraints.append(assignment_expression == round(float(assignment_problem.value)))
    activity_expression = _activity_churn_expression(model)
    activity_problem = _run(cp.Minimize(activity_expression), constraints, time_limit_seconds)
    if activity_problem.status != cp.OPTIMAL:
        return _publish_snapshot(model, last_snapshot, RollingProofStage.ASSIGNMENT_CHURN, OptimizationStatus.FEASIBLE)
    last_snapshot = _snapshot(model)
    constraints.append(activity_expression == round(float(activity_problem.value)))
    for key in sorted(model.assignment):
        problem = _run(cp.Maximize(model.assignment[key]), constraints, time_limit_seconds)
        if problem.status != cp.OPTIMAL:
            return _publish_snapshot(
                model, last_snapshot, RollingProofStage.ACTIVITY_CHURN, OptimizationStatus.FEASIBLE
            )
        constraints.append(model.assignment[key] == round(float(problem.value)))
        last_snapshot = _snapshot(model)
    for index, _segment in enumerate(model.view.canonical_segments):
        values = [value for (_request, _charger, item_index), value in model.power.items() if item_index == index]
        total = cp.sum(values)
        problem = _run(cp.Maximize(total), constraints, time_limit_seconds)
        if problem.status != cp.OPTIMAL:
            return _publish_snapshot(
                model, last_snapshot, RollingProofStage.CANONICAL_ASSIGNMENT, OptimizationStatus.FEASIBLE
            )
        last_snapshot = _snapshot(model)
        constraints.append(_within_tolerance(total, float(problem.value)))
        for power_key in sorted(model.power):
            if power_key[2] != index:
                continue
            problem = _run(cp.Maximize(model.power[power_key]), constraints, time_limit_seconds)
            if problem.status != cp.OPTIMAL:
                return _publish_snapshot(
                    model, last_snapshot, RollingProofStage.CANONICAL_ASSIGNMENT, OptimizationStatus.FEASIBLE
                )
            last_snapshot = _snapshot(model)
            constraints.append(_within_tolerance(model.power[power_key], float(problem.value)))
    final = _run(cp.Minimize(0), constraints, time_limit_seconds)
    if final.status != cp.OPTIMAL:
        return _publish_snapshot(
            model, last_snapshot, RollingProofStage.CANONICAL_ASSIGNMENT, OptimizationStatus.FEASIBLE
        )
    return _publish_snapshot(model, _snapshot(model), RollingProofStage.CANONICAL_SOLUTION, OptimizationStatus.OPTIMAL)


def _within_tolerance(expression: cp.Expression, value: float) -> cp.Constraint:
    return cp.abs(expression - value) <= POWER_TOLERANCE_KW


def _assignment_churn_expression(model: _Model) -> cp.Expression:
    reference = {item.request_id: item.charger_id for item in model.view.reference_assignments}
    terms: list[cp.Expression] = []
    for session in model.sessions:
        if session.phase is not RuntimePhase.WAITING:
            continue
        charger_id = reference.get(session.request_id)
        variable = model.assignment.get((session.request_id, charger_id or ""))
        terms.append(cp.Constant(1.0) if variable is None else 1 - variable)
    return cp.sum(terms) if terms else cp.Constant(0.0)


def _activity_churn_expression(model: _Model) -> cp.Expression:
    reference = {
        (item.request_id, item.segment_start_minute, item.segment_end_minute): item.active
        for item in model.view.reference_activity
    }
    terms: list[cp.Expression] = []
    for (request_id, index), variable in model.activity.items():
        segment = model.view.canonical_segments[index]
        active = reference.get((request_id, segment.start_minute, segment.end_minute), False)
        terms.append(1 - variable if active else variable)
    return cp.sum(terms) if terms else cp.Constant(0.0)


def _snapshot(model: _Model) -> _Snapshot:
    assignments, slices = _normalized_output(model)
    completions = _completion_by_request(model, slices)
    return _Snapshot(
        assignments,
        slices,
        completions,
        _normalized_assignment_churn(model, assignments),
        _normalized_activity_churn(model, slices),
    )


def _publish_snapshot(
    model: _Model,
    snapshot: _Snapshot,
    proof: RollingProofStage,
    status: OptimizationStatus,
) -> RollingSolveResult:
    valid, reason = verify_rolling_plan(
        model.view,
        snapshot.assignments,
        snapshot.charging_slices,
        snapshot.completion_by_request,
    )
    if not valid:
        return _empty(
            OptimizationStatus.INVALID_RESULT,
            reason or "normalized rolling result invalid",
            proof,
            VerificationStatus.FAIL,
        )
    return RollingSolveResult(
        status,
        snapshot.assignments,
        snapshot.charging_slices,
        snapshot.completion_by_request,
        snapshot.assignment_churn,
        snapshot.activity_churn,
        VerificationStatus.PASS,
        RollingSolverMetadata("proven snapshot", proof),
    )


def _normalized_output(
    model: _Model,
) -> tuple[tuple[SessionAssignment, ...], tuple[ChargingSlice, ...]]:
    assignments: list[SessionAssignment] = []
    slices: list[ChargingSlice] = []
    for session in model.sessions:
        selected = [
            charger_id
            for (request_id, charger_id), variable in model.assignment.items()
            if request_id == session.request_id and _binary(variable)
        ]
        if not selected:
            continue
        charger_id = min(selected)
        starts: list[int] = []
        for index, segment in enumerate(model.view.canonical_segments):
            variable = model.power.get((session.request_id, charger_id, index))
            value = (
                0.0
                if variable is None or variable.value is None
                else round(float(variable.value), NORMALIZATION_DECIMALS)
            )
            if value > POWER_TOLERANCE_KW:
                starts.append(segment.start_minute)
                slices.append(
                    ChargingSlice(
                        session.request_id,
                        model.view.station.station_id,
                        charger_id,
                        segment.start_minute,
                        segment.end_minute,
                        value,
                    )
                )
        session_slice_indexes = [index for index, item in enumerate(slices) if item.request_id == session.request_id]
        if session_slice_indexes:
            delivered = sum(
                slices[index].allocated_power_kw * (slices[index].end_minute - slices[index].start_minute) / 60.0
                for index in session_slice_indexes
            )
            last_index = session_slice_indexes[-1]
            last = slices[last_index]
            correction = (session.remaining_energy_kwh - delivered) * 60.0 / (last.end_minute - last.start_minute)
            slices[last_index] = replace(
                last,
                allocated_power_kw=round(
                    last.allocated_power_kw + correction,
                    NORMALIZATION_DECIMALS,
                ),
            )
        occupancy_start = (
            model.view.current_minute
            if session.locked_charger_id is not None
            else min(starts, default=session.earliest_start_minute)
        )
        assignments.append(
            SessionAssignment(
                session.request_id,
                model.view.station.station_id,
                charger_id,
                occupancy_start,
            )
        )
    return (
        tuple(sorted(assignments, key=lambda item: (item.request_id, item.charger_id))),
        tuple(
            sorted(
                slices,
                key=lambda item: (
                    item.request_id,
                    item.charger_id,
                    item.start_minute,
                    item.end_minute,
                ),
            )
        ),
    )


def _completion_by_request(model: _Model, slices: tuple[ChargingSlice, ...]) -> tuple[tuple[str, int], ...]:
    result: list[tuple[str, int]] = []
    for session in model.sessions:
        delivered = 0.0
        for item in sorted(
            (value for value in slices if value.request_id == session.request_id),
            key=lambda value: value.end_minute,
        ):
            delivered += item.allocated_power_kw * (item.end_minute - item.start_minute) / 60.0
            if delivered >= session.remaining_energy_kwh - ENERGY_TOLERANCE_KWH:
                result.append((session.request_id, item.end_minute))
                break
    return tuple(sorted(result))


def _normalized_assignment_churn(model: _Model, assignments: tuple[SessionAssignment, ...]) -> int:
    selected = {item.request_id: item.charger_id for item in assignments}
    reference = {item.request_id: item.charger_id for item in model.view.reference_assignments}
    return sum(
        selected.get(session.request_id) != reference.get(session.request_id)
        for session in model.sessions
        if session.phase is RuntimePhase.WAITING
    )


def _normalized_activity_churn(model: _Model, slices: tuple[ChargingSlice, ...]) -> int:
    reference = {
        (item.request_id, item.segment_start_minute, item.segment_end_minute): item.active
        for item in model.view.reference_activity
    }
    active = {
        (item.request_id, item.start_minute, item.end_minute)
        for item in slices
        if item.allocated_power_kw > POWER_TOLERANCE_KW
    }
    return sum(
        reference.get((session.request_id, segment.start_minute, segment.end_minute), False)
        != ((session.request_id, segment.start_minute, segment.end_minute) in active)
        for session in model.sessions
        for segment in model.view.canonical_segments
    )


def _eligible(session: RollingProtectedSession, segment: CanonicalSegment) -> bool:
    return (
        session.earliest_start_minute <= segment.start_minute and segment.end_minute <= session.energy_deadline_minute
    )


def _energy_expression(
    *,
    model_power: dict[tuple[str, str, int], cp.Variable],
    session: RollingProtectedSession,
    chargers: tuple[RollingCharger, ...],
    view: RollingOptimizationView,
) -> cp.Expression:
    return cp.sum(
        [
            model_power[(session.request_id, charger.charger_id, index)] * segment.duration_minutes / 60.0
            for charger in chargers
            for index, segment in enumerate(view.canonical_segments)
        ]
    )


def _run(
    objective: cp.Minimize | cp.Maximize,
    constraints: list[cp.Constraint],
    time_limit_seconds: float | None,
) -> cp.Problem:
    problem = cp.Problem(objective, constraints)
    options: dict[str, float] = {
        "primal_feasibility_tolerance": 1e-9,
        "dual_feasibility_tolerance": 1e-9,
        "mip_feasibility_tolerance": 1e-9,
    }
    if time_limit_seconds is not None:
        options["time_limit"] = time_limit_seconds
    problem.solve(solver=cp.HIGHS, **options)
    return problem


def _binary(variable: cp.Variable) -> bool:
    return variable.value is not None and float(variable.value) >= 0.5


def _non_optimal(status: str, proof: RollingProofStage | None) -> RollingSolveResult:
    mapped = OptimizationStatus.TIME_LIMIT if status == cp.USER_LIMIT else OptimizationStatus.ERROR
    return _empty(mapped, str(status), proof)


def _empty(
    status: OptimizationStatus,
    reason: str,
    proof: RollingProofStage | None,
    verification: VerificationStatus = VerificationStatus.NOT_RUN,
) -> RollingSolveResult:
    return RollingSolveResult(
        status,
        (),
        (),
        (),
        None,
        None,
        verification,
        RollingSolverMetadata(reason, proof),
    )
