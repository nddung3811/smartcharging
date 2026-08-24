"""M3.2 two-transaction orchestration and retained-reference fallback."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, replace

from src.verified_charging.domain.charging import ChargerStatus
from src.verified_charging.optimization.contracts import (
    ENERGY_TOLERANCE_KWH,
    NORMALIZATION_DECIMALS,
    POWER_TOLERANCE_KW,
    ChargingSlice,
    OptimizationStatus,
    VerificationStatus,
)
from src.verified_charging.runtime.adapter import RollingOptimizationView, build_rolling_view
from src.verified_charging.runtime.models import (
    GuaranteeStatus,
    PlanSource,
    ReferencePlan,
    RuntimePhase,
    ServiceStatus,
    StationRuntimeState,
)
from src.verified_charging.runtime.rolling_solver import RollingSolveResult, optimize_rolling_view
from src.verified_charging.runtime.rolling_verification import verify_retained_reference, verify_rolling_plan
from src.verified_charging.runtime.transitions import RuntimeObserved, RuntimeTransitionResult, apply_message


@dataclass(frozen=True, slots=True)
class ReoptimizationResult:
    optimization_status: OptimizationStatus
    plan_source: PlanSource
    guarantee_status: GuaranteeStatus
    future_plan: ReferencePlan
    disrupted_request_ids: tuple[str, ...]
    metadata: tuple[tuple[str, str], ...]


RollingSolver = Callable[[RollingOptimizationView], RollingSolveResult]


def process_runtime_message(
    state: StationRuntimeState,
    message: RuntimeObserved,
    *,
    solver: RollingSolver = optimize_rolling_view,
) -> RuntimeTransitionResult:
    """Complete message n, including Transaction B, before returning."""
    transition = apply_message(state, message)
    if not transition.applied:
        return transition
    committed = transition.state
    prior = transition.prior_reference or ReferencePlan.empty()
    requalify_id = transition.requalification_request_id
    try:
        view = build_rolling_view(committed, prior, requalify_request_id=requalify_id)
        solve_result = solver(view)
        independently_verified, _reason = verify_rolling_plan(
            view,
            solve_result.assignments,
            solve_result.charging_slices,
            solve_result.completion_by_request,
        )
        if (
            solve_result.status in (OptimizationStatus.OPTIMAL, OptimizationStatus.FEASIBLE)
            and solve_result.verification_status is VerificationStatus.PASS
            and independently_verified
        ):
            bundle = ReferencePlan(solve_result.assignments, solve_result.charging_slices)
            promote = requalify_id is not None and any(
                item.request_id == requalify_id for item in view.protected_sessions
            )
            sessions = committed.sessions
            if promote:
                sessions = tuple(
                    replace(item, service_status=ServiceStatus.PROTECTED) if item.request_id == requalify_id else item
                    for item in sessions
                )
            final_state = replace(
                committed,
                sessions=sessions,
                reference_plan=bundle,
                reference_plan_source=PlanSource.OPTIMIZED,
                reference_guarantee_status=GuaranteeStatus.FULL,
            )
            result = ReoptimizationResult(
                solve_result.status,
                PlanSource.OPTIMIZED,
                GuaranteeStatus.FULL,
                bundle,
                (),
                (("highest_proven_stage", str(solve_result.solver_metadata.highest_proven_stage)),),
            )
            return replace(transition, state=final_state, reoptimization_result=result)
        fallback = retain_safe_reference(committed, prior, solve_result.status)
    except Exception:
        # Transaction A is already committed. Never allow Transaction B failure
        # to replace it with an exception or roll it back.
        fallback = _none_reoptimization(OptimizationStatus.ERROR, "transaction-b failure")
    final_state = replace(
        committed,
        reference_plan=fallback.future_plan,
        reference_plan_source=fallback.plan_source,
        reference_guarantee_status=fallback.guarantee_status,
    )
    return replace(transition, state=final_state, reoptimization_result=fallback)


def _none_reoptimization(status: OptimizationStatus, reason: str) -> ReoptimizationResult:
    return ReoptimizationResult(
        status,
        PlanSource.NONE,
        GuaranteeStatus.NONE,
        ReferencePlan.empty(),
        (),
        (("fallback", reason),),
    )


def retain_safe_reference(
    state: StationRuntimeState,
    prior: ReferencePlan,
    optimization_status: OptimizationStatus,
) -> ReoptimizationResult:
    """Retain only deterministic, physically safe future fragments."""
    view = build_rolling_view(state, prior)
    sessions = {item.request_id: item for item in state.sessions}
    chargers = {item.id: item for item in state.station.chargers}
    fixed = {item.charger_id: item.request_id for item in view.fixed_occupancies}
    prior_assignment = {item.request_id: item for item in prior.assignments}
    by_request: defaultdict[str, list[ChargingSlice]] = defaultdict(list)
    disrupted: set[str] = set()
    for request_id, session in sorted(sessions.items()):
        if session.service_status is not ServiceStatus.PROTECTED or session.phase is RuntimePhase.CONNECTED_COMPLETE:
            continue
        assignment = prior_assignment.get(request_id)
        if assignment is None:
            disrupted.add(request_id)
            continue
        charger = chargers.get(assignment.charger_id)
        if (
            charger is None
            or charger.status is ChargerStatus.FAULTED
            or charger.connector_type is not session.connector_type
            or (session.phase is RuntimePhase.CONNECTED_CHARGING and assignment.charger_id != session.charger_id)
            or (session.phase is RuntimePhase.WAITING and assignment.charger_id in fixed)
        ):
            disrupted.add(request_id)
            continue
        for raw in view.retained_reference_slices:
            if raw.request_id != request_id or raw.charger_id != assignment.charger_id:
                continue
            for segment in view.canonical_segments:
                if raw.start_minute <= segment.start_minute and segment.end_minute <= raw.end_minute:
                    if (
                        segment.start_minute < session.earliest_start_minute
                        or segment.end_minute > session.energy_deadline_minute
                        or raw.allocated_power_kw > session.max_power_kw + POWER_TOLERANCE_KW
                        or raw.allocated_power_kw > charger.max_power_kw + POWER_TOLERANCE_KW
                    ):
                        continue
                    by_request[request_id].append(
                        ChargingSlice(
                            request_id,
                            state.station.id,
                            assignment.charger_id,
                            segment.start_minute,
                            segment.end_minute,
                            round(raw.allocated_power_kw, NORMALIZATION_DECIMALS),
                        )
                    )
    _drop_site_cap_conflicts(by_request, state.station.site_power_cap_kw)
    for request_id, values in tuple(by_request.items()):
        session = sessions[request_id]
        energy = _energy(values)
        if energy > session.remaining_energy_kwh + ENERGY_TOLERANCE_KWH:
            del by_request[request_id]
            disrupted.add(request_id)
    protected_ids = {
        item.request_id
        for item in state.sessions
        if item.service_status is ServiceStatus.PROTECTED and item.phase is not RuntimePhase.CONNECTED_COMPLETE
    }
    for request_id in protected_ids:
        if _energy(by_request.get(request_id, [])) < sessions[request_id].remaining_energy_kwh - ENERGY_TOLERANCE_KWH:
            disrupted.add(request_id)
    slices = tuple(
        sorted(
            (item for values in by_request.values() for item in values),
            key=lambda item: (item.request_id, item.charger_id, item.start_minute, item.end_minute),
        )
    )
    assignments = tuple(
        sorted(
            (
                prior_assignment[request_id]
                for request_id in by_request
                if request_id in prior_assignment and by_request[request_id]
            ),
            key=lambda item: (item.request_id, item.charger_id),
        )
    )
    if not slices:
        result = ReoptimizationResult(
            optimization_status,
            PlanSource.NONE,
            GuaranteeStatus.NONE,
            ReferencePlan.empty(),
            tuple(sorted(protected_ids | disrupted)),
            (("fallback", "no-safe-fragment"),),
        )
        valid, _reason = verify_retained_reference(
            state,
            view,
            result.future_plan,
            result.guarantee_status,
            result.disrupted_request_ids,
        )
        return result if valid else replace(result, metadata=(("fallback", "verification-failed"),))
    guarantee = GuaranteeStatus.FULL if not (disrupted & protected_ids) else GuaranteeStatus.DEGRADED
    bundle = ReferencePlan(assignments, slices)
    result = ReoptimizationResult(
        optimization_status,
        PlanSource.RETAINED_REFERENCE,
        guarantee,
        bundle,
        tuple(sorted(disrupted)),
        (("fallback", "retained-safe-reference"),),
    )
    valid, _reason = verify_retained_reference(
        state,
        view,
        bundle,
        guarantee,
        result.disrupted_request_ids,
    )
    if valid:
        return result
    return ReoptimizationResult(
        optimization_status,
        PlanSource.NONE,
        GuaranteeStatus.NONE,
        ReferencePlan.empty(),
        tuple(sorted(protected_ids)),
        (("fallback", "verification-failed"),),
    )


def _drop_site_cap_conflicts(by_request: defaultdict[str, list[ChargingSlice]], site_cap_kw: float) -> None:
    segments = sorted({(item.start_minute, item.end_minute) for values in by_request.values() for item in values})
    for segment in segments:
        while (
            sum(
                item.allocated_power_kw
                for values in by_request.values()
                for item in values
                if (item.start_minute, item.end_minute) == segment
            )
            > site_cap_kw + POWER_TOLERANCE_KW
        ):
            offending = max(
                request_id
                for request_id, values in by_request.items()
                if any((item.start_minute, item.end_minute) == segment for item in values)
            )
            del by_request[offending]


def _energy(values: list[ChargingSlice]) -> float:
    return sum(item.allocated_power_kw * (item.end_minute - item.start_minute) / 60.0 for item in values)


def _error_result() -> RollingSolveResult:
    from src.verified_charging.runtime.rolling_solver import RollingSolverMetadata

    return RollingSolveResult(
        OptimizationStatus.ERROR,
        (),
        (),
        (),
        None,
        None,
        VerificationStatus.NOT_RUN,
        RollingSolverMetadata("backend exception", None),
    )
