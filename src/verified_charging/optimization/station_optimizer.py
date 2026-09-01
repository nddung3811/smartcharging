"""CVXPY + HiGHS implementation of the approved M3.1 one-station core."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

import cvxpy as cp

from src.verified_charging.domain.charging import Charger, ChargerStatus
from src.verified_charging.optimization.contracts import (
    ENERGY_TOLERANCE_KWH,
    NORMALIZATION_DECIMALS,
    CandidateRequest,
    ChargingPriority,
    ChargingSlice,
    FlexibleSession,
    OptimizationStatus,
    ProvenStage,
    SessionAssignment,
    SessionPhase,
    SolverMetadata,
    StationOptimizationInput,
    StationOptimizationResult,
    VerificationStatus,
)
from src.verified_charging.optimization.time_grid import CanonicalSegment, canonical_segments
from src.verified_charging.optimization.verification import verify_publishable_result


@dataclass(slots=True)
class _Model:
    sessions: tuple[FlexibleSession, ...]
    candidate: FlexibleSession | None
    chargers: tuple[Charger, ...]
    segments: tuple[CanonicalSegment, ...]
    power: dict[tuple[str, str, int], cp.Variable]
    assignment: dict[tuple[str, str], cp.Variable]
    completion: dict[tuple[str, int], cp.Variable]
    candidate_served: cp.Variable | None
    constraints: list[cp.Constraint]


def optimize_station(
    optimization_input: StationOptimizationInput, *, time_limit_seconds: float | None = None
) -> StationOptimizationResult:
    """Optimize a single station without mutating the input or M1 state."""
    if _faulted_connected_charging(optimization_input):
        return _empty(
            OptimizationStatus.INFEASIBLE, "faulted connected charging obligation", ProvenStage.PROTECTED_FEASIBILITY
        )
    try:
        model = _build_model(optimization_input)
        return _solve(optimization_input, model, time_limit_seconds)
    except cp.SolverError:
        return _empty(OptimizationStatus.ERROR, "solver error", None)
    except Exception:
        return _empty(OptimizationStatus.ERROR, "optimizer internal error", None)


def _build_model(optimization_input: StationOptimizationInput) -> _Model:
    chargers = tuple(sorted(optimization_input.station.chargers, key=lambda charger: charger.id))
    incomplete = tuple(
        sorted(
            (
                session
                for session in optimization_input.existing_sessions
                if session.phase is not SessionPhase.CONNECTED_COMPLETE
            ),
            key=lambda session: session.request_id,
        )
    )
    candidate = _candidate_session(optimization_input.candidate_request)
    all_schedulable = incomplete + ((candidate,) if candidate is not None else ())
    segments = canonical_segments(optimization_input)
    power: dict[tuple[str, str, int], cp.Variable] = {}
    assignment: dict[tuple[str, str], cp.Variable] = {}
    completion: dict[tuple[str, int], cp.Variable] = {}
    constraints: list[cp.Constraint] = []
    for session in all_schedulable:
        compatible = _compatible_chargers(session, chargers)
        for charger in compatible:
            power_key = (session.request_id, charger.id)
            assignment[power_key] = cp.Variable(boolean=True, name=f"a_{session.request_id}_{charger.id}")
            for segment_index, segment in enumerate(segments):
                variable = cp.Variable(nonneg=True, name=f"p_{session.request_id}_{charger.id}_{segment_index}")
                power[(session.request_id, charger.id, segment_index)] = variable
                if not _eligible(session, segment):
                    constraints.append(variable == 0)
                constraints.append(variable <= min(session.max_power_kw, charger.max_power_kw) * assignment[power_key])
        if session.phase is SessionPhase.CONNECTED_CHARGING:
            constraints.append(assignment[(session.request_id, session.charger_id or "")] == 1)
        elif session is not candidate:
            constraints.append(cp.sum([assignment[(session.request_id, charger.id)] for charger in compatible]) == 1)
        if session is not candidate:
            constraints.append(_energy_expression(power, session, compatible, segments) == session.remaining_energy_kwh)
        completion_terms: list[cp.Variable] = []
        for segment_index, segment in enumerate(segments):
            completion_variable = cp.Variable(boolean=True, name=f"complete_{session.request_id}_{segment_index}")
            completion[(session.request_id, segment_index)] = completion_variable
            completion_terms.append(completion_variable)
            cumulative_energy = cp.sum(
                [
                    power[(session.request_id, charger.id, index)] * segments[index].duration_minutes / 60.0
                    for charger in compatible
                    for index in range(segment_index + 1)
                ]
            )
            constraints.append(cumulative_energy >= session.remaining_energy_kwh * completion_variable)
        if session is not candidate:
            constraints.append(cp.sum(completion_terms) == 1)
    candidate_served: cp.Variable | None = None
    if candidate is not None:
        compatible = _compatible_chargers(candidate, chargers)
        candidate_served = cp.Variable(boolean=True, name="candidate_served")
        constraints.append(
            cp.sum([assignment[(candidate.request_id, charger.id)] for charger in compatible]) == candidate_served
        )
        constraints.append(
            _energy_expression(power, candidate, compatible, segments)
            == candidate.remaining_energy_kwh * candidate_served
        )
        candidate_completion = [completion[(candidate.request_id, index)] for index in range(len(segments))]
        constraints.append(cp.sum(candidate_completion) == candidate_served)
    # Any charger occupied by a connected session is locked throughout the horizon.
    for charger in chargers:
        connected = [
            session
            for session in optimization_input.existing_sessions
            if session.phase is not SessionPhase.WAITING and session.charger_id == charger.id
        ]
        for segment_index, segment in enumerate(segments):
            occupants: list[cp.Expression] = [cp.Constant(1.0) for _ in connected]
            for session in all_schedulable:
                if session.phase is SessionPhase.CONNECTED_CHARGING:
                    continue
                if (
                    session.earliest_start_minute <= segment.start_minute
                    and (session.request_id, charger.id) in assignment
                ):
                    occupants.append(assignment[(session.request_id, charger.id)])
            constraints.append(cp.sum(occupants) <= 1)
    for segment_index, _ in enumerate(segments):
        segment_power = [variable for (_, _, index), variable in power.items() if index == segment_index]
        constraints.append(cp.sum(segment_power) <= optimization_input.station.site_power_cap_kw)
    return _Model(
        incomplete, candidate, chargers, segments, power, assignment, completion, candidate_served, constraints
    )


def _freeze_cheapest(
    optimization_input: StationOptimizationInput,
    model: _Model,
    constraints: list[cp.Constraint],
    time_limit_seconds: float | None,
) -> list[cp.Constraint]:
    """Chọn phương án rẻ nhất trong số các phương án còn được phép, rồi khoá lại.

    Phải chạy TRƯỚC ``_canonicalize``: bước chuẩn hoá dồn công suất vào các đoạn
    sớm nhất để có kết quả tất định, nên nếu để nó chạy trước thì thiên hướng
    sạc-càng-sớm-càng-tốt đã cố định và không còn chỗ để rẻ hơn.

    Không có bảng giá thì trả nguyên ràng buộc cũ: bộ giải giữ đúng hành vi
    trước đây thay vì tối ưu theo số liệu không có thật.
    """

    cost = _energy_cost_expression(optimization_input, model)
    if cost is None:
        return constraints
    problem = _run(cp.Minimize(cost), constraints, time_limit_seconds)
    if problem.status != cp.OPTIMAL:
        return constraints
    return [*constraints, cost <= float(problem.value) + ENERGY_TOLERANCE_KWH]


def _solve(
    optimization_input: StationOptimizationInput, model: _Model, time_limit_seconds: float | None
) -> StationOptimizationResult:
    stage_zero = _run(cp.Minimize(0), model.constraints, time_limit_seconds)
    if stage_zero.status == cp.INFEASIBLE:
        return _empty(
            OptimizationStatus.INFEASIBLE, "protected obligations infeasible", ProvenStage.PROTECTED_FEASIBILITY
        )
    if stage_zero.status not in (cp.OPTIMAL, cp.OPTIMAL_INACCURATE, cp.USER_LIMIT):
        return _empty(OptimizationStatus.ERROR, str(stage_zero.status), None)
    proof = ProvenStage.PROTECTED_FEASIBILITY if stage_zero.status == cp.OPTIMAL else None
    if model.candidate is None:
        return _finish_protected_phases(optimization_input, model, model.constraints, proof, time_limit_seconds, False)
    assert model.candidate_served is not None
    stage_one = _run(cp.Maximize(model.candidate_served), model.constraints, time_limit_seconds)
    candidate_value = _binary_value(model.candidate_served)
    if stage_one.status == cp.INFEASIBLE:
        return _empty(OptimizationStatus.INFEASIBLE, "protected obligations infeasible", proof)
    if stage_one.status == cp.USER_LIMIT and not candidate_value:
        return _empty(OptimizationStatus.TIME_LIMIT, "candidate-service proof unavailable", proof)
    if stage_one.status not in (cp.OPTIMAL, cp.OPTIMAL_INACCURATE, cp.USER_LIMIT):
        return _empty(OptimizationStatus.ERROR, str(stage_one.status), proof)
    if stage_one.status == cp.OPTIMAL:
        proof = ProvenStage.CANDIDATE_SERVICE
    if not candidate_value:
        if proof is not ProvenStage.CANDIDATE_SERVICE:
            return _empty(OptimizationStatus.TIME_LIMIT, "candidate-service proof unavailable", proof)
        return _finish_protected_phases(
            optimization_input,
            model,
            [*model.constraints, model.candidate_served == 0],
            proof,
            time_limit_seconds,
            True,
        )
    frozen = [*model.constraints, model.candidate_served == 1]
    if optimization_input.priority is ChargingPriority.COST:
        # Ưu tiên chi phí: chốt mức tiền thấp nhất trước, rồi mới tối ưu thời
        # gian trong phạm vi còn lại. Hạn hoàn thành vẫn là ràng buộc cứng nên
        # xe không thể bị đẩy quá thời điểm tài xế cần dùng.
        frozen = _freeze_cheapest(optimization_input, model, frozen, time_limit_seconds)
    stage_two = _run(cp.Minimize(_completion_expression(model, model.candidate)), frozen, time_limit_seconds)
    if stage_two.status == cp.OPTIMAL:
        proof = ProvenStage.CANDIDATE_COMPLETION
        frozen.append(_completion_expression(model, model.candidate) == round(float(stage_two.value)))
    elif stage_two.status not in (cp.USER_LIMIT, cp.OPTIMAL_INACCURATE):
        return _publish(
            optimization_input, model, stage_one, ProvenStage.CANDIDATE_SERVICE, OptimizationStatus.FEASIBLE
        )
    stage_three = _run(
        cp.Minimize(cp.sum([_completion_expression(model, session) for session in model.sessions])),
        frozen,
        time_limit_seconds,
    )
    if stage_three.status == cp.OPTIMAL:
        proof = ProvenStage.EXISTING_COMPLETION
        frozen.append(
            cp.sum([_completion_expression(model, session) for session in model.sessions])
            == round(float(stage_three.value))
        )
        # Thời gian hoàn thành đã cố định; trong số các cách phân bổ công suất
        # cho ra đúng thời gian đó, chọn cách rẻ nhất. Tài xế không mất gì mà
        # vẫn trả ít hơn.
        frozen = _freeze_cheapest(optimization_input, model, frozen, time_limit_seconds)
        canonical = _canonicalize(model, frozen, time_limit_seconds)
        if canonical is not None:
            proof = ProvenStage.CANONICAL_SOLUTION
            return _publish(optimization_input, model, canonical, proof, OptimizationStatus.OPTIMAL)
    final_problem = (
        stage_three if stage_three.status in (cp.OPTIMAL, cp.USER_LIMIT, cp.OPTIMAL_INACCURATE) else stage_two
    )
    status = OptimizationStatus.FEASIBLE
    return _publish(optimization_input, model, final_problem, proof, status)


def _finish_protected_phases(
    optimization_input: StationOptimizationInput,
    model: _Model,
    base_constraints: list[cp.Constraint],
    proof: ProvenStage | None,
    time_limit_seconds: float | None,
    candidate_was_proven_unserved: bool,
) -> StationOptimizationResult:
    """Finish Stage 3/4 even when no candidate is present or is unservable."""
    constraints = list(base_constraints)
    completion_sum = cp.sum([_completion_expression(model, session) for session in model.sessions])
    stage_three = _run(cp.Minimize(completion_sum), constraints, time_limit_seconds)
    if stage_three.status == cp.OPTIMAL:
        proof = ProvenStage.EXISTING_COMPLETION
        constraints.append(completion_sum == round(float(stage_three.value)))
        canonical = _canonicalize(model, constraints, time_limit_seconds)
        if canonical is not None:
            return _publish(
                optimization_input,
                model,
                canonical,
                ProvenStage.CANONICAL_SOLUTION,
                OptimizationStatus.OPTIMAL,
            )
    publishable = stage_three.status in (cp.OPTIMAL, cp.USER_LIMIT, cp.OPTIMAL_INACCURATE)
    if not publishable:
        return _empty(OptimizationStatus.ERROR, str(stage_three.status), proof)
    return _publish(optimization_input, model, stage_three, proof, OptimizationStatus.FEASIBLE)


def _canonicalize(model: _Model, frozen: list[cp.Constraint], time_limit_seconds: float | None) -> cp.Problem | None:
    """Freeze each lexicographic assignment and canonical power choice in order."""
    constraints = list(frozen)
    for request_id, charger_id in sorted(model.assignment):
        variable = model.assignment[(request_id, charger_id)]
        problem = _run(cp.Maximize(variable), constraints, time_limit_seconds)
        if problem.status != cp.OPTIMAL:
            return None
        constraints.append(variable == round(float(problem.value)))
    for index, _ in enumerate(model.segments):
        segment_variables = [
            variable for (_, _, variable_index), variable in model.power.items() if variable_index == index
        ]
        segment_problem = _run(cp.Maximize(cp.sum(segment_variables)), constraints, time_limit_seconds)
        if segment_problem.status != cp.OPTIMAL:
            return None
        constraints.append(cp.sum(segment_variables) == round(float(segment_problem.value), NORMALIZATION_DECIMALS))
        for request_id, charger_id, variable_index in sorted(model.power):
            if variable_index != index:
                continue
            variable = model.power[(request_id, charger_id, variable_index)]
            problem = _run(cp.Maximize(variable), constraints, time_limit_seconds)
            if problem.status != cp.OPTIMAL:
                return None
            constraints.append(variable == round(float(problem.value), NORMALIZATION_DECIMALS))
    return _run(cp.Minimize(0), constraints, time_limit_seconds)


def _completion_expression(model: _Model, session: FlexibleSession) -> cp.Expression:
    """Exact completion breakpoint: one binary selector per canonical segment end."""
    return cp.sum(
        [
            model.completion[(session.request_id, index)] * segment.end_minute
            for index, segment in enumerate(model.segments)
        ]
    )


def _publish(
    optimization_input: StationOptimizationInput,
    model: _Model,
    problem: cp.Problem,
    proof: ProvenStage | None,
    status: OptimizationStatus,
) -> StationOptimizationResult:
    assignments, slices = _normalized_output(optimization_input, model)
    candidate = optimization_input.candidate_request
    served = (
        candidate is not None
        and _energy_for(slices, candidate.request_id) >= candidate.required_energy_kwh - ENERGY_TOLERANCE_KWH
    )
    completion = _completion_minute(model.segments, slices, candidate) if served and candidate is not None else None
    verified, reason = verify_publishable_result(optimization_input, assignments, slices, candidate_served=served)
    if not verified:
        return _empty(
            OptimizationStatus.INVALID_RESULT,
            reason or "normalization verification failed",
            proof,
            verification=VerificationStatus.FAIL,
        )
    if not served and candidate is not None and not _has_candidate_service_proof(proof):
        return _empty(OptimizationStatus.TIME_LIMIT, "candidate-service proof unavailable", proof)
    return StationOptimizationResult(
        status=status,
        candidate_served=served,
        candidate_completion_minute=completion,
        assignments=assignments,
        charging_slices=slices,
        verification_status=VerificationStatus.PASS,
        solver_metadata=SolverMetadata(str(problem.status), proof),
    )


def _normalized_output(
    optimization_input: StationOptimizationInput, model: _Model
) -> tuple[tuple[SessionAssignment, ...], tuple[ChargingSlice, ...]]:
    assignments: list[SessionAssignment] = []
    for session in optimization_input.existing_sessions:
        if session.phase is not SessionPhase.WAITING:
            assignments.append(
                SessionAssignment(
                    session.request_id,
                    optimization_input.station.id,
                    session.charger_id or "",
                    optimization_input.current_minute,
                )
            )
    if model.candidate is not None:
        session_iter: Iterable[FlexibleSession] = (*model.sessions, model.candidate)
    else:
        session_iter = model.sessions
    slices: list[ChargingSlice] = []
    for session in session_iter:
        selected = [
            charger_id
            for (request_id, charger_id), variable in model.assignment.items()
            if request_id == session.request_id and _binary_value(variable)
        ]
        if not selected:
            continue
        charger_id = min(selected)
        positive_starts: list[int] = []
        for index, segment in enumerate(model.segments):
            variable = model.power.get((session.request_id, charger_id, index))
            value = (
                0.0
                if variable is None or variable.value is None
                else round(float(variable.value), NORMALIZATION_DECIMALS)
            )
            if value > 0:
                positive_starts.append(segment.start_minute)
                slices.append(
                    ChargingSlice(
                        session.request_id,
                        optimization_input.station.id,
                        charger_id,
                        segment.start_minute,
                        segment.end_minute,
                        value,
                    )
                )
        occupancy_start = min(positive_starts, default=session.earliest_start_minute)
        if session.phase is SessionPhase.WAITING or session is model.candidate:
            assignments.append(
                SessionAssignment(session.request_id, optimization_input.station.id, charger_id, occupancy_start)
            )
    return (
        tuple(sorted(assignments, key=lambda item: (item.request_id, item.charger_id, item.occupancy_start_minute))),
        tuple(sorted(slices, key=lambda item: (item.request_id, item.charger_id, item.start_minute, item.end_minute))),
    )


def _run(
    objective: cp.Minimize | cp.Maximize, constraints: list[cp.Constraint], time_limit_seconds: float | None
) -> cp.Problem:
    problem = cp.Problem(objective, constraints)
    options: dict[str, float] = {}
    if time_limit_seconds is not None:
        options["time_limit"] = time_limit_seconds
    problem.solve(solver=cp.HIGHS, **options)
    return problem


def _candidate_session(candidate: CandidateRequest | None) -> FlexibleSession | None:
    if candidate is None:
        return None
    return FlexibleSession(
        candidate.request_id,
        candidate.station_id,
        candidate.connector_type,
        candidate.earliest_start_minute,
        candidate.energy_deadline_minute,
        None,
        candidate.required_energy_kwh,
        candidate.max_power_kw,
        SessionPhase.WAITING,
        None,
    )


def _compatible_chargers(session: FlexibleSession, chargers: tuple[Charger, ...]) -> tuple[Charger, ...]:
    if session.phase is SessionPhase.CONNECTED_CHARGING:
        return tuple(charger for charger in chargers if charger.id == session.charger_id)
    return tuple(
        charger
        for charger in chargers
        if charger.connector_type is session.connector_type and charger.status is not ChargerStatus.FAULTED
    )


def _segment_price(optimization_input: StationOptimizationInput, segment: CanonicalSegment) -> float | None:
    """Giá điện áp dụng cho một đoạn thời gian.

    Các mốc đổi giá đã nằm trong tập điểm cắt sinh ra ``canonical_segments``, nên
    một đoạn không bao giờ vắt qua hai mức giá. Lấy giá tại điểm bắt đầu là đủ và
    đúng, không cần lấy trung bình.
    """

    return optimization_input.price_at(segment.start_minute)


def _energy_cost_expression(
    optimization_input: StationOptimizationInput, model: _Model
) -> cp.Expression | None:
    """Tổng tiền điện của một phương án, tính theo từng đoạn thời gian.

    Trả ``None`` khi không có bảng giá phủ đủ các đoạn: thà bỏ mục tiêu chi phí
    còn hơn tối ưu theo một bảng giá vá víu rồi báo cho tài xế con số sai.
    """

    terms: list[cp.Expression] = []
    for (request_id, charger_id, segment_index), variable in model.power.items():
        segment = model.segments[segment_index]
        price = _segment_price(optimization_input, segment)
        if price is None:
            return None
        del request_id, charger_id
        terms.append(variable * (segment.duration_minutes / 60.0) * price)
    return cp.sum(terms) if terms else None


def _eligible(session: FlexibleSession, segment: CanonicalSegment) -> bool:
    return (
        session.earliest_start_minute <= segment.start_minute and segment.end_minute <= session.energy_deadline_minute
    )


def _energy_expression(
    power: dict[tuple[str, str, int], cp.Variable],
    session: FlexibleSession,
    chargers: tuple[Charger, ...],
    segments: tuple[CanonicalSegment, ...],
) -> cp.Expression:
    return cp.sum(
        [
            power[(session.request_id, charger.id, index)] * segment.duration_minutes / 60.0
            for charger in chargers
            for index, segment in enumerate(segments)
        ]
    )


def _binary_value(variable: cp.Variable) -> bool:
    return variable.value is not None and float(variable.value) >= 0.5


def _energy_for(slices: tuple[ChargingSlice, ...], request_id: str) -> float:
    return sum(
        charging_slice.allocated_power_kw * (charging_slice.end_minute - charging_slice.start_minute) / 60.0
        for charging_slice in slices
        if charging_slice.request_id == request_id
    )


def _completion_minute(
    segments: tuple[CanonicalSegment, ...], slices: tuple[ChargingSlice, ...], candidate: CandidateRequest
) -> int | None:
    delivered = 0.0
    by_end = sorted(
        (charging_slice for charging_slice in slices if charging_slice.request_id == candidate.request_id),
        key=lambda item: item.end_minute,
    )
    for charging_slice in by_end:
        delivered += (
            charging_slice.allocated_power_kw * (charging_slice.end_minute - charging_slice.start_minute) / 60.0
        )
        if delivered >= candidate.required_energy_kwh - ENERGY_TOLERANCE_KWH:
            return charging_slice.end_minute
    return None


def _faulted_connected_charging(optimization_input: StationOptimizationInput) -> bool:
    chargers = {charger.id: charger for charger in optimization_input.station.chargers}
    return any(
        session.phase is SessionPhase.CONNECTED_CHARGING
        and chargers[session.charger_id or ""].status is ChargerStatus.FAULTED
        for session in optimization_input.existing_sessions
    )


def _has_candidate_service_proof(proof: ProvenStage | None) -> bool:
    return proof in {
        ProvenStage.CANDIDATE_SERVICE,
        ProvenStage.CANDIDATE_COMPLETION,
        ProvenStage.EXISTING_COMPLETION,
        ProvenStage.CANONICAL_SOLUTION,
    }


def _empty(
    status: OptimizationStatus,
    reason: str,
    proof: ProvenStage | None,
    *,
    verification: VerificationStatus = VerificationStatus.NOT_RUN,
) -> StationOptimizationResult:
    return StationOptimizationResult(status, False, None, (), (), verification, SolverMetadata(reason, proof))
