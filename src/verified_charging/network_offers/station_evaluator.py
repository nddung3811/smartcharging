"""Read-only M3.3.1 optional-candidate station evaluation."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, replace

import cvxpy as cp

from src.verified_charging.domain.charging import ChargerStatus, ConnectorType
from src.verified_charging.network_offers.contracts import (
    EligibleStation,
    InitialNetworkRequest,
    OfferProofStage,
    OfferReason,
    OfferSolverMetadata,
    OfferStatus,
    StationOffer,
)
from src.verified_charging.network_offers.verification import verify_station_allocation
from src.verified_charging.optimization.contracts import (
    ENERGY_TOLERANCE_KWH,
    NORMALIZATION_DECIMALS,
    POWER_TOLERANCE_KW,
    CandidateRequest,
    ChargingPriority,
    ChargingSlice,
    OptimizationStatus,
    SessionAssignment,
    VerificationStatus,
)
from src.verified_charging.runtime.adapter import (
    CanonicalSegment,
    ReferenceActivity,
    RollingCharger,
    RollingOptimizationView,
    build_rolling_view,
)
from src.verified_charging.runtime.models import RuntimePhase, StationRuntimeState
from src.verified_charging.runtime.rolling_verification import verify_rolling_plan


@dataclass(frozen=True, slots=True)
class _EvalSession:
    request_id: str
    connector_type: ConnectorType
    energy_kwh: float
    max_power_kw: float
    earliest_start_minute: int
    deadline_minute: int
    locked_charger_id: str | None
    phase: RuntimePhase
    is_candidate: bool


@dataclass(slots=True)
class _Model:
    view: RollingOptimizationView
    candidate: CandidateRequest
    sessions: tuple[_EvalSession, ...]
    existing_ids: frozenset[str]
    compatible: dict[str, tuple[RollingCharger, ...]]
    assignment: dict[tuple[str, str], cp.Variable]
    power: dict[tuple[str, str, int], cp.Variable]
    completion: dict[tuple[str, int], cp.Variable]
    activity: dict[tuple[str, int], cp.Variable]
    candidate_served: cp.Variable
    constraints: list[cp.Constraint]


@dataclass(frozen=True, slots=True)
class _Snapshot:
    assignments: tuple[SessionAssignment, ...]
    slices: tuple[ChargingSlice, ...]
    completions: tuple[tuple[str, int], ...]


@dataclass(frozen=True, slots=True)
class _SolveOutcome:
    status: str
    value: float | None


_Backend = Callable[[cp.Minimize | cp.Maximize, list[cp.Constraint], float], _SolveOutcome]


@dataclass(slots=True)
class _Budget:
    limit_seconds: float
    clock: Callable[[], float]
    started_at: float
    solve_count: int = 0

    @classmethod
    def start(cls, limit_seconds: float, clock: Callable[[], float]) -> _Budget:
        return cls(limit_seconds, clock, clock())

    def remaining(self) -> float:
        return max(0.0, self.limit_seconds - (self.clock() - self.started_at))


@dataclass(slots=True)
class _Progress:
    """Monotone proof and incumbent evidence collected while the stage chain runs.

    Every field is materialized as soon as a stage establishes it, so a later
    stage failure - returned status or raised backend error - cannot erase an
    already-proven conclusion or an already-found incumbent.
    """

    model: _Model | None = None
    proof: OfferProofStage | None = None
    snapshot: _Snapshot | None = None
    candidate_served: bool = False
    candidate_proven_unserved: bool = False


class _ProtectedNoChargerError(Exception):
    pass


def evaluate_station(
    eligible: EligibleStation,
    request: InitialNetworkRequest,
    *,
    _clock: Callable[[], float] | None = None,
    _backend: _Backend | None = None,
) -> StationOffer:
    """Evaluate every declared vehicle capability and return one best station offer."""

    capabilities = request.connector_capabilities
    if not capabilities:
        return _evaluate_single_capability(
            eligible,
            request,
            _clock=_clock,
            _backend=_backend,
        )
    capability_budget = request.per_station_solve_limit_seconds / len(capabilities)
    results = tuple(
        _evaluate_single_capability(
            eligible,
            replace(
                request,
                connector_type=capability.connector_type,
                max_power_kw=capability.max_power_kw,
                per_station_solve_limit_seconds=capability_budget,
                connector_capabilities=(),
            ),
            _clock=_clock,
            _backend=_backend,
        )
        for capability in capabilities
    )
    verified = tuple(item for item in results if item.status is OfferStatus.VERIFIED_FEASIBLE)
    if verified:
        return min(
            verified,
            key=lambda item: (
                item.completion_minute if item.completion_minute is not None else float("inf"),
                item.charging_start_minute if item.charging_start_minute is not None else float("inf"),
                item.planned_charger_id or "",
            ),
        )
    unresolved = tuple(item for item in results if item.status is OfferStatus.UNRESOLVED)
    return unresolved[0] if unresolved else results[0]


def _evaluate_single_capability(
    eligible: EligibleStation,
    request: InitialNetworkRequest,
    *,
    _clock: Callable[[], float] | None = None,
    _backend: _Backend | None = None,
) -> StationOffer:
    """Evaluate one eligible station without mutating runtime or reference state."""
    state_before = eligible.state
    if eligible.arrival_minute >= request.energy_deadline_minute:
        return _empty_offer(
            eligible,
            request,
            OfferStatus.PROVEN_INFEASIBLE,
            OfferReason.ARRIVAL_NOT_BEFORE_DEADLINE,
            OptimizationStatus.INFEASIBLE,
            VerificationStatus.NOT_RUN,
            None,
            "deterministic arrival/deadline precheck",
            0,
        )
    candidate = CandidateRequest(
        request.request_id,
        eligible.state.station.id,
        request.connector_type,
        eligible.arrival_minute,
        request.energy_deadline_minute,
        request.required_energy_kwh,
        request.max_power_kw,
    )
    view = _hypothetical_view(eligible.state, candidate)
    fixed_chargers = {item.charger_id for item in view.fixed_occupancies}
    if not any(
        item.status is ChargerStatus.AVAILABLE
        and item.connector_type is candidate.connector_type
        and item.charger_id not in fixed_chargers
        for item in view.station.chargers
    ):
        result = _empty_offer(
            eligible,
            request,
            OfferStatus.PROVEN_INFEASIBLE,
            OfferReason.CANDIDATE_PROVEN_INFEASIBLE,
            OptimizationStatus.INFEASIBLE,
            VerificationStatus.NOT_RUN,
            OfferProofStage.CANDIDATE_SERVICE,
            "no compatible unoccupied charger is available",
            0,
        )
        if eligible.state != state_before:
            raise RuntimeError("hypothetical station evaluation mutated runtime state")
        return result
    # Đường tắt cho trạm trống dựng thẳng lịch sớm nhất mà không chạy bộ giải.
    # Nhanh và đúng khi tài xế muốn xong sớm, nhưng "sớm nhất" chính là điều
    # cần tránh khi họ muốn rẻ nhất, nên ưu tiên chi phí phải đi qua bộ giải.
    if (
        _clock is None
        and _backend is None
        and not view.protected_sessions
        and request.priority is not ChargingPriority.COST
    ):
        result = _evaluate_empty_station_earliest(view, candidate, eligible, request)
        if eligible.state != state_before:
            raise RuntimeError("hypothetical station evaluation mutated runtime state")
        return result
    clock = _clock or time.monotonic
    backend = _backend or _solve_backend
    budget = _Budget.start(request.per_station_solve_limit_seconds, clock)
    progress = _Progress()
    try:
        model = _build_model(view, candidate)
        progress.model = model
        result = _solve(model, eligible, request, budget, backend, progress)
    except _ProtectedNoChargerError:
        result = _empty_offer(
            eligible,
            request,
            OfferStatus.PROVEN_INFEASIBLE,
            OfferReason.EXISTING_OBLIGATIONS_INFEASIBLE,
            OptimizationStatus.INFEASIBLE,
            VerificationStatus.NOT_RUN,
            OfferProofStage.PROTECTED_FEASIBILITY,
            "existing protected session has no usable charger",
            budget.solve_count,
        )
    except cp.SolverError:
        result = _later_failure(eligible, request, cp.SOLVER_ERROR, progress, budget)
    if eligible.state != state_before:
        raise RuntimeError("hypothetical station evaluation mutated runtime state")
    return result


def _evaluate_empty_station_earliest(
    view: RollingOptimizationView,
    candidate: CandidateRequest,
    eligible: EligibleStation,
    request: InitialNetworkRequest,
) -> StationOffer:
    """Build and independently verify the earliest plan for an idle station."""
    chargers = sorted(
        (
            item
            for item in view.station.chargers
            if item.status is ChargerStatus.AVAILABLE
            and item.connector_type is candidate.connector_type
        ),
        key=lambda item: (
            -min(item.max_power_kw, candidate.max_power_kw, view.station.site_power_cap_kw),
            item.charger_id,
        ),
    )
    if not chargers:
        return _empty_offer(
            eligible,
            request,
            OfferStatus.PROVEN_INFEASIBLE,
            OfferReason.CANDIDATE_PROVEN_INFEASIBLE,
            OptimizationStatus.INFEASIBLE,
            VerificationStatus.NOT_RUN,
            OfferProofStage.CANDIDATE_SERVICE,
            "idle station has no compatible available charger",
            0,
        )
    charger = chargers[0]
    power_limit = min(
        charger.max_power_kw,
        candidate.max_power_kw,
        view.station.site_power_cap_kw,
    )
    remaining = candidate.required_energy_kwh
    slices: list[ChargingSlice] = []
    for segment in view.canonical_segments:
        if (
            segment.start_minute < candidate.earliest_start_minute
            or segment.end_minute > candidate.energy_deadline_minute
        ):
            continue
        capacity = power_limit * segment.duration_minutes / 60.0
        delivered = min(remaining, capacity)
        if delivered <= ENERGY_TOLERANCE_KWH:
            break
        slices.append(
            ChargingSlice(
                candidate.request_id,
                view.station.station_id,
                charger.charger_id,
                segment.start_minute,
                segment.end_minute,
                round(delivered * 60.0 / segment.duration_minutes, NORMALIZATION_DECIMALS),
            )
        )
        remaining -= delivered
        if remaining <= ENERGY_TOLERANCE_KWH:
            break
    if remaining > ENERGY_TOLERANCE_KWH or not slices:
        return _empty_offer(
            eligible,
            request,
            OfferStatus.PROVEN_INFEASIBLE,
            OfferReason.CANDIDATE_PROVEN_INFEASIBLE,
            OptimizationStatus.INFEASIBLE,
            VerificationStatus.PASS,
            OfferProofStage.CANDIDATE_COMPLETION,
            "idle station cannot deliver candidate energy before deadline",
            0,
        )
    assignment = SessionAssignment(
        candidate.request_id,
        view.station.station_id,
        charger.charger_id,
        slices[0].start_minute,
    )
    normalized_slices = tuple(slices)
    completion = slices[-1].end_minute
    valid, _reason = verify_station_allocation(
        view,
        candidate,
        (assignment,),
        normalized_slices,
        ((candidate.request_id, completion),),
    )
    if not valid:
        return _empty_offer(
            eligible,
            request,
            OfferStatus.UNRESOLVED,
            OfferReason.INVALID_SOLVER_RESULT,
            OptimizationStatus.INVALID_RESULT,
            VerificationStatus.FAIL,
            OfferProofStage.CANDIDATE_COMPLETION,
            "deterministic idle-station allocation failed independent verification",
            0,
        )
    return StationOffer(
        eligible.state.station.id,
        OfferStatus.VERIFIED_FEASIBLE,
        None,
        eligible.travel_minutes,
        eligible.arrival_minute,
        assignment,
        normalized_slices,
        charger.charger_id,
        slices[0].start_minute,
        completion,
        OptimizationStatus.OPTIMAL,
        VerificationStatus.PASS,
        OfferProofStage.CANDIDATE_COMPLETION,
        OfferSolverMetadata(
            "deterministic earliest allocation for idle station",
            OfferProofStage.CANDIDATE_COMPLETION,
            0,
            request.per_station_solve_limit_seconds,
        ),
    )


def _hypothetical_view(state: StationRuntimeState, candidate: CandidateRequest) -> RollingOptimizationView:
    base = build_rolling_view(state, state.reference_plan)
    horizon = max(base.horizon_end_minute, candidate.energy_deadline_minute)
    retained = tuple(
        sorted(
            (
                ChargingSlice(
                    item.request_id,
                    item.station_id,
                    item.charger_id,
                    max(item.start_minute, base.current_minute),
                    min(item.end_minute, horizon),
                    round(item.allocated_power_kw, NORMALIZATION_DECIMALS),
                )
                for item in state.reference_plan.charging_slices
                if item.end_minute > base.current_minute and item.start_minute < horizon
            ),
            key=lambda item: (item.request_id, item.charger_id, item.start_minute, item.end_minute),
        )
    )
    points = {base.current_minute, horizon, candidate.earliest_start_minute, candidate.energy_deadline_minute}
    point = base.current_minute
    while point < horizon:
        points.add(point)
        point += base.slot_minutes
    for item in base.protected_sessions:
        points.update((item.earliest_start_minute, item.energy_deadline_minute))
    for reference_slice in retained:
        points.update((reference_slice.start_minute, reference_slice.end_minute))
    ordered = tuple(sorted(value for value in points if base.current_minute <= value <= horizon))
    segments = tuple(CanonicalSegment(start, end) for start, end in zip(ordered, ordered[1:]))
    reference_activity = tuple(
        ReferenceActivity(
            session.request_id,
            segment.start_minute,
            segment.end_minute,
            sum(
                item.allocated_power_kw
                for item in retained
                if item.request_id == session.request_id
                and item.start_minute <= segment.start_minute
                and segment.end_minute <= item.end_minute
            )
            > POWER_TOLERANCE_KW,
        )
        for session in base.protected_sessions
        for segment in segments
    )
    return replace(
        base,
        horizon_end_minute=horizon,
        canonical_segments=segments,
        reference_activity=reference_activity,
        retained_reference_slices=retained,
    )


def _build_model(view: RollingOptimizationView, candidate: CandidateRequest) -> _Model:
    existing = tuple(
        _EvalSession(
            item.request_id,
            item.connector_type,
            item.remaining_energy_kwh,
            item.max_power_kw,
            item.earliest_start_minute,
            item.energy_deadline_minute,
            item.locked_charger_id,
            item.phase,
            False,
        )
        for item in view.protected_sessions
    )
    candidate_session = _EvalSession(
        candidate.request_id,
        candidate.connector_type,
        candidate.required_energy_kwh,
        candidate.max_power_kw,
        candidate.earliest_start_minute,
        candidate.energy_deadline_minute,
        None,
        RuntimePhase.WAITING,
        True,
    )
    sessions = tuple(sorted((*existing, candidate_session), key=lambda item: item.request_id))
    charger_by_id = {item.charger_id: item for item in view.station.chargers}
    occupancy = {item.charger_id: item.request_id for item in view.fixed_occupancies}
    assignment: dict[tuple[str, str], cp.Variable] = {}
    power: dict[tuple[str, str, int], cp.Variable] = {}
    completion: dict[tuple[str, int], cp.Variable] = {}
    activity: dict[tuple[str, int], cp.Variable] = {}
    compatible: dict[str, tuple[RollingCharger, ...]] = {}
    constraints: list[cp.Constraint] = []
    served = cp.Variable(boolean=True, name="offer_candidate_served")

    for session in sessions:
        candidates: tuple[RollingCharger, ...]
        if session.locked_charger_id is not None:
            charger = charger_by_id.get(session.locked_charger_id)
            candidates = () if charger is None else (charger,)
        else:
            candidates = tuple(
                charger
                for charger in view.station.chargers
                if charger.status is ChargerStatus.AVAILABLE
                and charger.connector_type is session.connector_type
                and charger.charger_id not in occupancy
            )
        candidates = tuple(sorted(candidates, key=lambda item: item.charger_id))
        compatible[session.request_id] = candidates
        if not candidates and not session.is_candidate:
            raise _ProtectedNoChargerError(session.request_id)
        for charger in candidates:
            key = (session.request_id, charger.charger_id)
            assign = cp.Variable(boolean=True, name=f"oa_{session.request_id}_{charger.charger_id}")
            assignment[key] = assign
            for index, segment in enumerate(view.canonical_segments):
                variable = cp.Variable(nonneg=True, name=f"op_{session.request_id}_{charger.charger_id}_{index}")
                power[(session.request_id, charger.charger_id, index)] = variable
                constraints.append(variable <= min(session.max_power_kw, charger.max_power_kw) * assign)
                if not _eligible(session, segment) or charger.status is ChargerStatus.FAULTED:
                    constraints.append(variable == 0)
        assignment_sum = cp.sum([assignment[(session.request_id, item.charger_id)] for item in candidates])
        constraints.append(assignment_sum == (served if session.is_candidate else 1))
        if session.locked_charger_id is not None:
            constraints.append(assignment[(session.request_id, session.locked_charger_id)] == 1)
        energy = _energy_expression(power, session, candidates, view)
        constraints.append(energy == session.energy_kwh * (served if session.is_candidate else 1))
        selectors: list[cp.Variable] = []
        for index, _segment in enumerate(view.canonical_segments):
            selector = cp.Variable(boolean=True, name=f"oc_{session.request_id}_{index}")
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
            constraints.append(cumulative >= (session.energy_kwh - ENERGY_TOLERANCE_KWH) * selector)
        constraints.append(cp.sum(selectors) == (served if session.is_candidate else 1))
        if not session.is_candidate and candidates:
            max_power = max(min(session.max_power_kw, item.max_power_kw) for item in candidates)
            for index, _segment in enumerate(view.canonical_segments):
                active = cp.Variable(boolean=True, name=f"ox_{session.request_id}_{index}")
                activity[(session.request_id, index)] = active
                total = cp.sum([power[(session.request_id, charger.charger_id, index)] for charger in candidates])
                constraints.extend((total <= max_power * active, total >= POWER_TOLERANCE_KW * active))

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
    return _Model(
        view,
        candidate,
        sessions,
        frozenset(item.request_id for item in existing),
        compatible,
        assignment,
        power,
        completion,
        activity,
        served,
        constraints,
    )


def _solve(
    model: _Model,
    eligible: EligibleStation,
    request: InitialNetworkRequest,
    budget: _Budget,
    backend: _Backend,
    progress: _Progress,
) -> StationOffer:
    stage_zero_constraints = [*model.constraints, model.candidate_served == 0]
    stage_zero = _run(cp.Minimize(0), stage_zero_constraints, budget, backend)
    if stage_zero.status == cp.INFEASIBLE:
        return _empty_offer(
            eligible,
            request,
            OfferStatus.PROVEN_INFEASIBLE,
            OfferReason.EXISTING_OBLIGATIONS_INFEASIBLE,
            OptimizationStatus.INFEASIBLE,
            VerificationStatus.NOT_RUN,
            OfferProofStage.PROTECTED_FEASIBILITY,
            "existing protected obligations infeasible",
            budget.solve_count,
        )
    if stage_zero.status != cp.OPTIMAL:
        return _unresolved(eligible, request, stage_zero.status, None, budget)
    progress.proof = OfferProofStage.PROTECTED_FEASIBILITY

    constraints = list(model.constraints)
    stage_one = _run(cp.Maximize(model.candidate_served), constraints, budget, backend)
    if stage_one.status != cp.OPTIMAL:
        if _binary(model.candidate_served):
            # Stage 1 stopped early while an incumbent that fully serves the
            # candidate was already in hand. Materialize it immediately; only
            # the independent verifier may turn it into a published offer.
            progress.snapshot = _candidate_snapshot(model)
            progress.candidate_served = True
        return _later_failure(eligible, request, stage_one.status, progress, budget)
    candidate_served = _binary(model.candidate_served)
    constraints.append(model.candidate_served == int(candidate_served))
    progress.proof = OfferProofStage.CANDIDATE_SERVICE
    progress.snapshot = _candidate_snapshot(model)
    progress.candidate_served = candidate_served
    progress.candidate_proven_unserved = not candidate_served

    if candidate_served and request.priority is ChargingPriority.COST:
        # Ưu tiên chi phí: chốt mức tiền thấp nhất trước, rồi mới tối ưu thời
        # gian trong phạm vi còn lại. Hạn hoàn thành vẫn là ràng buộc cứng nên
        # xe không thể bị đẩy quá thời điểm tài xế cần dùng.
        constraints = _freeze_cheapest(model, request, constraints, budget, backend)

    if candidate_served:
        candidate_completion = _completion_expression(model, {model.candidate.request_id})
        stage_two = _run(cp.Minimize(candidate_completion), constraints, budget, backend)
        if stage_two.status != cp.OPTIMAL:
            return _later_failure(eligible, request, stage_two.status, progress, budget)
        constraints.append(candidate_completion == round(float(stage_two.value or 0.0)))
        progress.proof = OfferProofStage.CANDIDATE_COMPLETION
        progress.snapshot = _candidate_snapshot(model)

    existing_completion = _completion_expression(model, model.existing_ids)
    stage_three = _run(cp.Minimize(existing_completion), constraints, budget, backend)
    if stage_three.status != cp.OPTIMAL:
        return _later_failure(eligible, request, stage_three.status, progress, budget)
    constraints.append(existing_completion == round(float(stage_three.value or 0.0)))
    progress.proof = OfferProofStage.EXISTING_COMPLETION
    progress.snapshot = _candidate_snapshot(model)

    assignment_churn = _assignment_churn_expression(model)
    stage_four = _run(cp.Minimize(assignment_churn), constraints, budget, backend)
    if stage_four.status != cp.OPTIMAL:
        return _later_failure(eligible, request, stage_four.status, progress, budget)
    constraints.append(assignment_churn == round(float(stage_four.value or 0.0)))
    progress.proof = OfferProofStage.ASSIGNMENT_CHURN
    progress.snapshot = _candidate_snapshot(model)

    activity_churn = _activity_churn_expression(model)
    stage_five = _run(cp.Minimize(activity_churn), constraints, budget, backend)
    if stage_five.status != cp.OPTIMAL:
        return _later_failure(eligible, request, stage_five.status, progress, budget)
    constraints.append(activity_churn == round(float(stage_five.value or 0.0)))
    progress.proof = OfferProofStage.ACTIVITY_CHURN
    progress.snapshot = _candidate_snapshot(model)

    # Mọi mục tiêu thời gian và ổn định đã cố định. Trong số các cách phân bổ
    # công suất cho ra đúng kết quả đó, chọn cách rẻ nhất — tài xế không đánh
    # đổi gì mà vẫn trả ít hơn.
    constraints = _freeze_cheapest(model, request, constraints, budget, backend)

    for key in sorted(model.assignment):
        problem = _run(cp.Maximize(model.assignment[key]), constraints, budget, backend)
        if problem.status != cp.OPTIMAL:
            return _later_failure(eligible, request, problem.status, progress, budget)
        constraints.append(model.assignment[key] == round(float(problem.value or 0.0)))
        progress.snapshot = _candidate_snapshot(model)
    progress.proof = OfferProofStage.CANONICAL_ASSIGNMENT

    for index, _segment in enumerate(model.view.canonical_segments):
        variables = [value for (_request, _charger, item_index), value in model.power.items() if item_index == index]
        total = cp.sum(variables)
        problem = _run(cp.Maximize(total), constraints, budget, backend)
        if problem.status != cp.OPTIMAL:
            return _later_failure(eligible, request, problem.status, progress, budget)
        constraints.append(_within_tolerance(total, float(problem.value or 0.0)))
        progress.snapshot = _candidate_snapshot(model)
        for power_key in sorted(item for item in model.power if item[2] == index):
            problem = _run(cp.Maximize(model.power[power_key]), constraints, budget, backend)
            if problem.status != cp.OPTIMAL:
                return _later_failure(eligible, request, problem.status, progress, budget)
            constraints.append(_within_tolerance(model.power[power_key], float(problem.value or 0.0)))
            progress.snapshot = _candidate_snapshot(model)
    final = _run(cp.Minimize(0), constraints, budget, backend)
    if final.status != cp.OPTIMAL:
        return _later_failure(eligible, request, final.status, progress, budget)
    if not candidate_served:
        return _publish_unserved(
            model,
            eligible,
            request,
            _candidate_snapshot(model),
            OptimizationStatus.OPTIMAL,
            OfferProofStage.CANONICAL_SOLUTION,
            "candidate service zero and remaining Stage 3-7 phases proven",
            budget,
        )
    return _publish(
        model,
        eligible,
        request,
        _candidate_snapshot(model),
        OptimizationStatus.OPTIMAL,
        OfferProofStage.CANONICAL_SOLUTION,
        "all Stage 0-7 phases proven",
        budget,
    )


def _run(
    objective: cp.Minimize | cp.Maximize,
    constraints: list[cp.Constraint],
    budget: _Budget,
    backend: _Backend,
) -> _SolveOutcome:
    remaining = budget.remaining()
    if remaining <= 0:
        return _SolveOutcome(cp.USER_LIMIT, None)
    budget.solve_count += 1
    return backend(objective, constraints, remaining)


def _solve_backend(
    objective: cp.Minimize | cp.Maximize,
    constraints: list[cp.Constraint],
    remaining_seconds: float,
) -> _SolveOutcome:
    problem = cp.Problem(objective, constraints)
    problem.solve(
        solver=cp.HIGHS,
        time_limit=remaining_seconds,
        primal_feasibility_tolerance=1e-9,
        dual_feasibility_tolerance=1e-9,
        mip_feasibility_tolerance=1e-9,
    )
    value = None if problem.value is None else float(problem.value)
    return _SolveOutcome(problem.status, value)


def _later_failure(
    eligible: EligibleStation,
    request: InitialNetworkRequest,
    solver_status: str,
    progress: _Progress,
    budget: _Budget,
) -> StationOffer:
    model = progress.model
    is_limit = solver_status == cp.USER_LIMIT
    if model is not None and progress.snapshot is not None:
        if progress.candidate_proven_unserved:
            # Stage 1 already proved the candidate-service optimum is zero. That
            # conclusion is monotone: later stages only canonicalize the existing
            # protected solution, so no later limit or backend failure may
            # downgrade it to unresolved.
            return _publish_unserved(
                model,
                eligible,
                request,
                progress.snapshot,
                OptimizationStatus.FEASIBLE,
                progress.proof,
                "candidate infeasibility proven before cumulative time limit"
                if is_limit
                else "candidate infeasibility proven before backend failure",
                budget,
            )
        if is_limit and progress.candidate_served:
            return _publish(
                model,
                eligible,
                request,
                progress.snapshot,
                OptimizationStatus.FEASIBLE,
                progress.proof,
                "cumulative time limit with candidate-served incumbent",
                budget,
            )
    return _unresolved(eligible, request, solver_status, progress.proof, budget)


def _publish_unserved(
    model: _Model,
    eligible: EligibleStation,
    request: InitialNetworkRequest,
    snapshot: _Snapshot,
    optimization_status: OptimizationStatus,
    proof: OfferProofStage | None,
    termination: str,
    budget: _Budget,
) -> StationOffer:
    existing_assignments = tuple(item for item in snapshot.assignments if item.request_id in model.existing_ids)
    existing_slices = tuple(item for item in snapshot.slices if item.request_id in model.existing_ids)
    existing_completions = tuple(item for item in snapshot.completions if item[0] in model.existing_ids)
    valid, _reason = verify_rolling_plan(
        model.view,
        existing_assignments,
        existing_slices,
        existing_completions,
    )
    if not valid:
        return _empty_offer(
            eligible,
            request,
            OfferStatus.UNRESOLVED,
            OfferReason.INVALID_SOLVER_RESULT,
            OptimizationStatus.INVALID_RESULT,
            VerificationStatus.FAIL,
            proof,
            "normalized existing allocation failed independent verification",
            budget.solve_count,
        )
    return _empty_offer(
        eligible,
        request,
        OfferStatus.PROVEN_INFEASIBLE,
        OfferReason.CANDIDATE_PROVEN_INFEASIBLE,
        optimization_status,
        VerificationStatus.PASS,
        proof,
        termination,
        budget.solve_count,
    )


def _unresolved(
    eligible: EligibleStation,
    request: InitialNetworkRequest,
    solver_status: str,
    proof: OfferProofStage | None,
    budget: _Budget,
) -> StationOffer:
    is_limit = solver_status == cp.USER_LIMIT
    return _empty_offer(
        eligible,
        request,
        OfferStatus.UNRESOLVED,
        OfferReason.TIME_LIMIT_UNRESOLVED if is_limit else OfferReason.SOLVER_ERROR,
        OptimizationStatus.TIME_LIMIT if is_limit else OptimizationStatus.ERROR,
        VerificationStatus.NOT_RUN,
        proof,
        "cumulative time limit unresolved" if is_limit else "solver error",
        budget.solve_count,
    )


def _publish(
    model: _Model,
    eligible: EligibleStation,
    request: InitialNetworkRequest,
    snapshot: _Snapshot,
    optimization_status: OptimizationStatus,
    proof: OfferProofStage | None,
    termination: str,
    budget: _Budget,
) -> StationOffer:
    valid, _reason = verify_station_allocation(
        model.view, model.candidate, snapshot.assignments, snapshot.slices, snapshot.completions
    )
    if not valid:
        return _empty_offer(
            eligible,
            request,
            OfferStatus.UNRESOLVED,
            OfferReason.INVALID_SOLVER_RESULT,
            OptimizationStatus.INVALID_RESULT,
            VerificationStatus.FAIL,
            proof,
            "normalized allocation failed independent verification",
            budget.solve_count,
        )
    assignment = next(
        (item for item in snapshot.assignments if item.request_id == request.request_id),
        None,
    )
    candidate_slices = tuple(item for item in snapshot.slices if item.request_id == request.request_id)
    completion = dict(snapshot.completions).get(request.request_id)
    if assignment is None or not candidate_slices or completion is None:
        return _empty_offer(
            eligible,
            request,
            OfferStatus.UNRESOLVED,
            OfferReason.INVALID_SOLVER_RESULT,
            OptimizationStatus.INVALID_RESULT,
            VerificationStatus.FAIL,
            proof,
            "verified result lacks exact candidate evidence",
            budget.solve_count,
        )
    return StationOffer(
        eligible.state.station.id,
        OfferStatus.VERIFIED_FEASIBLE,
        None,
        eligible.travel_minutes,
        eligible.arrival_minute,
        assignment,
        candidate_slices,
        assignment.charger_id,
        min(item.start_minute for item in candidate_slices),
        completion,
        optimization_status,
        VerificationStatus.PASS,
        proof,
        OfferSolverMetadata(termination, proof, budget.solve_count, request.per_station_solve_limit_seconds),
    )


def _candidate_snapshot(model: _Model) -> _Snapshot:
    assignments, slices = _normalized_output(model)
    return _Snapshot(assignments, slices, _completion_by_request(model, slices))


def _normalized_output(model: _Model) -> tuple[tuple[SessionAssignment, ...], tuple[ChargingSlice, ...]]:
    assignments: list[SessionAssignment] = []
    slices: list[ChargingSlice] = []
    for session in model.sessions:
        selected = sorted(
            charger_id
            for (request_id, charger_id), variable in model.assignment.items()
            if request_id == session.request_id and _binary(variable)
        )
        if not selected:
            continue
        charger_id = selected[0]
        starts: list[int] = []
        session_slices: list[ChargingSlice] = []
        for index, segment in enumerate(model.view.canonical_segments):
            variable = model.power.get((session.request_id, charger_id, index))
            value = (
                0.0
                if variable is None or variable.value is None
                else round(float(variable.value), NORMALIZATION_DECIMALS)
            )
            if value > POWER_TOLERANCE_KW:
                starts.append(segment.start_minute)
                session_slices.append(
                    ChargingSlice(
                        session.request_id,
                        model.view.station.station_id,
                        charger_id,
                        segment.start_minute,
                        segment.end_minute,
                        value,
                    )
                )
        if session_slices:
            delivered = sum(
                item.allocated_power_kw * (item.end_minute - item.start_minute) / 60.0 for item in session_slices
            )
            last = session_slices[-1]
            correction = (session.energy_kwh - delivered) * 60.0 / (last.end_minute - last.start_minute)
            session_slices[-1] = replace(
                last,
                allocated_power_kw=round(last.allocated_power_kw + correction, NORMALIZATION_DECIMALS),
            )
        slices.extend(session_slices)
        assignments.append(
            SessionAssignment(
                session.request_id,
                model.view.station.station_id,
                charger_id,
                model.view.current_minute
                if session.locked_charger_id is not None
                else min(starts, default=session.earliest_start_minute),
            )
        )
    return (
        tuple(sorted(assignments, key=lambda item: (item.request_id, item.charger_id))),
        tuple(sorted(slices, key=lambda item: (item.request_id, item.charger_id, item.start_minute, item.end_minute))),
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
            if delivered >= session.energy_kwh - ENERGY_TOLERANCE_KWH:
                result.append((session.request_id, item.end_minute))
                break
    return tuple(sorted(result))


def _completion_expression(model: _Model, request_ids: frozenset[str] | set[str]) -> cp.Expression:
    terms = [
        variable * model.view.canonical_segments[index].end_minute
        for (request_id, index), variable in model.completion.items()
        if request_id in request_ids
    ]
    return cp.sum(terms) if terms else cp.Constant(0.0)


def _assignment_churn_expression(model: _Model) -> cp.Expression:
    reference = {item.request_id: item.charger_id for item in model.view.reference_assignments}
    terms: list[cp.Expression] = []
    for session in model.sessions:
        if session.is_candidate or session.phase is not RuntimePhase.WAITING:
            continue
        variable = model.assignment.get((session.request_id, reference.get(session.request_id) or ""))
        terms.append(cp.Constant(1.0) if variable is None else 1 - variable)
    return cp.sum(terms) if terms else cp.Constant(0.0)


def _energy_cost_expression(model: _Model, request: InitialNetworkRequest) -> cp.Expression | None:
    """Tổng tiền điện của một phương án, tính theo từng đoạn thời gian.

    Trả ``None`` khi bảng giá không phủ hết các đoạn: thà bỏ mục tiêu chi phí
    còn hơn tối ưu theo bảng giá vá víu rồi báo cho tài xế một con số sai.
    """

    terms: list[cp.Expression] = []
    for (_request_id, _charger_id, index), variable in model.power.items():
        segment = model.view.canonical_segments[index]
        price = _average_price(request, segment)
        if price is None:
            return None
        terms.append(variable * (segment.duration_minutes / 60.0) * price)
    return cp.sum(terms) if terms else None


def _average_price(request: InitialNetworkRequest, segment: CanonicalSegment) -> float | None:
    """Giá điện bình quân theo thời lượng của một đoạn.

    Lưới thời gian ở đây do runtime dựng và không biết gì về biểu giá, nên một
    đoạn có thể vắt qua mốc đổi giá. Lấy giá tại điểm bắt đầu sẽ tính sai phần
    còn lại của đoạn. Công suất là một biến duy nhất và không đổi trong suốt
    đoạn, nên điện năng phân bố đều theo thời gian và giá bình quân theo thời
    lượng cho ra đúng số tiền, không phải xấp xỉ.
    """

    if segment.duration_minutes <= 0:
        return None
    total = 0.0
    for minute in range(segment.start_minute, segment.end_minute):
        price = request.price_at(minute)
        if price is None:
            return None
        total += price
    return total / segment.duration_minutes


def _freeze_cheapest(
    model: _Model,
    request: InitialNetworkRequest,
    constraints: list[cp.Constraint],
    budget: float,
    backend: _Backend,
) -> list[cp.Constraint]:
    """Chốt mức tiền thấp nhất còn đạt được, rồi khoá lại.

    Phải chạy TRƯỚC các bước chuẩn hoá ở cuối: những bước đó dồn công suất vào
    các đoạn sớm nhất để có kết quả tất định, nên nếu chạy trước thì thiên hướng
    sạc-càng-sớm-càng-tốt đã cố định và không còn chỗ để rẻ hơn.

    Giải không tối ưu thì trả nguyên ràng buộc cũ: một tầng phụ không được phép
    làm hỏng lời chào vốn đã chứng minh được.
    """

    cost = _energy_cost_expression(model, request)
    if cost is None:
        return constraints
    problem = _run(cp.Minimize(cost), constraints, budget, backend)
    if problem.status != cp.OPTIMAL:
        return constraints
    return [*constraints, _within_tolerance(cost, float(problem.value or 0.0))]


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


def _energy_expression(
    power: dict[tuple[str, str, int], cp.Variable],
    session: _EvalSession,
    chargers: tuple[RollingCharger, ...],
    view: RollingOptimizationView,
) -> cp.Expression:
    terms = [
        power[(session.request_id, charger.charger_id, index)] * segment.duration_minutes / 60.0
        for charger in chargers
        for index, segment in enumerate(view.canonical_segments)
    ]
    return cp.sum(terms) if terms else cp.Constant(0.0)


def _eligible(session: _EvalSession, segment: CanonicalSegment) -> bool:
    return session.earliest_start_minute <= segment.start_minute and segment.end_minute <= session.deadline_minute


def _within_tolerance(expression: cp.Expression, value: float) -> cp.Constraint:
    return cp.abs(expression - value) <= POWER_TOLERANCE_KW


def _binary(variable: cp.Variable) -> bool:
    return variable.value is not None and float(variable.value) >= 0.5


def _empty_offer(
    eligible: EligibleStation,
    request: InitialNetworkRequest,
    status: OfferStatus,
    reason: OfferReason,
    optimization: OptimizationStatus,
    verification: VerificationStatus,
    proof: OfferProofStage | None,
    termination: str,
    solve_count: int,
) -> StationOffer:
    return StationOffer(
        eligible.state.station.id,
        status,
        reason,
        eligible.travel_minutes,
        eligible.arrival_minute,
        None,
        (),
        None,
        None,
        None,
        optimization,
        verification,
        proof,
        OfferSolverMetadata(
            termination,
            proof,
            solve_count,
            request.per_station_solve_limit_seconds,
        ),
    )
