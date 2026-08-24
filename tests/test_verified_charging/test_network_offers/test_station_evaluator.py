from __future__ import annotations

from copy import deepcopy
from dataclasses import replace

import cvxpy as cp

from src.verified_charging.domain.charging import Charger, ChargerStatus, ConnectorType, Station
from src.verified_charging.network_offers.contracts import (
    EligibleStation,
    InitialNetworkRequest,
    NetworkPolicy,
    OfferProofStage,
    OfferReason,
    OfferStatus,
)
from src.verified_charging.network_offers.station_evaluator import (
    _Backend,
    _solve_backend,
    _SolveOutcome,
    evaluate_station,
)
from src.verified_charging.optimization.contracts import OptimizationStatus, SessionAssignment, VerificationStatus
from src.verified_charging.runtime.models import (
    GuaranteeStatus,
    PlanSource,
    ReferencePlan,
    RollingOptimizationConfig,
    RuntimePhase,
    RuntimeSession,
    ServiceStatus,
    StationRuntimeState,
)


def _state(
    *,
    chargers: list[Charger] | None = None,
    sessions: tuple[RuntimeSession, ...] = (),
    site_cap: float = 100.0,
) -> StationRuntimeState:
    return StationRuntimeState(
        0,
        Station(
            "s",
            site_cap,
            chargers
            or [
                Charger("c1", ConnectorType.CCS2, 60.0),
                Charger("c2", ConnectorType.CCS2, 60.0),
            ],
        ),
        sessions,
        ReferencePlan.empty(),
        PlanSource.NONE,
        GuaranteeStatus.NONE,
        (),
        0,
        RollingOptimizationConfig(15, 60),
    )


def _session(
    request_id: str = "existing",
    *,
    remaining: float = 5.0,
    deadline: int = 60,
    phase: RuntimePhase = RuntimePhase.WAITING,
    charger_id: str | None = None,
) -> RuntimeSession:
    return RuntimeSession(
        request_id,
        "s",
        ConnectorType.CCS2,
        0,
        deadline,
        None,
        remaining,
        50.0,
        phase,
        ServiceStatus.PROTECTED,
        charger_id,
    )


def _request(**changes: object) -> InitialNetworkRequest:
    request = InitialNetworkRequest(
        "candidate",
        0,
        "origin",
        ConnectorType.CCS2,
        5.0,
        50.0,
        60,
        None,
        None,
        NetworkPolicy.EARLIEST_COMPLETION,
        (),
        10.0,
    )
    return replace(request, **changes)


def _eligible(state: StationRuntimeState, travel: int = 0) -> EligibleStation:
    return EligibleStation(state, travel, travel)


def test_arrival_deadline_precheck_never_calls_solver() -> None:
    def forbidden(_objective: object, _constraints: object, _remaining: float) -> _SolveOutcome:
        raise AssertionError("solver must not be called")

    result = evaluate_station(_eligible(_state(), 60), _request(), _backend=forbidden)  # type: ignore[arg-type]
    assert result.status is OfferStatus.PROVEN_INFEASIBLE
    assert result.reason_code is OfferReason.ARRIVAL_NOT_BEFORE_DEADLINE
    assert result.solver_metadata.backend_solve_count == 0


def test_candidate_served_exact_normalized_verified_and_state_immutable() -> None:
    state = _state()
    before = deepcopy(state)
    result = evaluate_station(_eligible(state), _request())
    assert result.status is OfferStatus.VERIFIED_FEASIBLE
    assert result.optimization_status is OptimizationStatus.OPTIMAL
    assert result.verification_status is VerificationStatus.PASS
    assert result.highest_proven_stage is OfferProofStage.CANDIDATE_COMPLETION
    assert result.solver_metadata.backend_solve_count == 0
    assert result.candidate_assignment is not None
    assert result.planned_charger_id == result.candidate_assignment.charger_id == "c1"
    assert result.charging_start_minute == min(item.start_minute for item in result.candidate_charging_slices)
    assert result.charging_start_minute == result.arrival_minute
    delivered = sum(
        item.allocated_power_kw * (item.end_minute - item.start_minute) / 60.0
        for item in result.candidate_charging_slices
    )
    assert abs(delivered - 5.0) <= 1e-6
    assert result.completion_minute == result.candidate_charging_slices[-1].end_minute
    assert state == before


def test_existing_protected_obligation_is_hard_and_candidate_is_optional() -> None:
    state = _state(
        chargers=[Charger("c1", ConnectorType.CCS2, 20.0)],
        sessions=(_session(remaining=5.0, deadline=15),),
        site_cap=20.0,
    )
    result = evaluate_station(_eligible(state), _request(required_energy_kwh=5.0, energy_deadline_minute=15))
    assert result.status is OfferStatus.PROVEN_INFEASIBLE
    assert result.reason_code is OfferReason.CANDIDATE_PROVEN_INFEASIBLE
    assert result.optimization_status is OptimizationStatus.OPTIMAL
    assert result.verification_status is VerificationStatus.PASS
    assert result.highest_proven_stage is OfferProofStage.CANONICAL_SOLUTION


def test_existing_protected_infeasibility_is_distinct() -> None:
    state = _state(
        chargers=[Charger("c1", ConnectorType.CCS2, 10.0)],
        sessions=(_session(remaining=10.0, deadline=15),),
        site_cap=10.0,
    )
    result = evaluate_station(_eligible(state), _request())
    assert result.status is OfferStatus.PROVEN_INFEASIBLE
    assert result.reason_code is OfferReason.EXISTING_OBLIGATIONS_INFEASIBLE
    assert result.highest_proven_stage is OfferProofStage.PROTECTED_FEASIBILITY


def test_candidate_without_compatible_or_free_charger_is_proven_infeasible() -> None:
    occupied = _session(
        phase=RuntimePhase.CONNECTED_COMPLETE,
        charger_id="c1",
        remaining=0.0,
    )
    state = _state(chargers=[Charger("c1", ConnectorType.CCS2, 60.0)], sessions=(occupied,))
    result = evaluate_station(_eligible(state), _request())
    assert (result.status, result.reason_code) == (
        OfferStatus.PROVEN_INFEASIBLE,
        OfferReason.CANDIDATE_PROVEN_INFEASIBLE,
    )


def test_timeout_before_candidate_service_proof_is_unresolved() -> None:
    values = iter((0.0, 10.0))
    result = evaluate_station(
        _eligible(_state()), _request(per_station_solve_limit_seconds=1.0), _clock=lambda: next(values)
    )
    assert result.status is OfferStatus.UNRESOLVED
    assert result.reason_code is OfferReason.TIME_LIMIT_UNRESOLVED
    assert result.optimization_status is OptimizationStatus.TIME_LIMIT
    assert result.candidate_assignment is None and result.candidate_charging_slices == ()


def test_time_limit_after_served_incumbent_publishes_verified_feasible() -> None:
    calls = 0

    def backend(
        objective: cp.Minimize | cp.Maximize, constraints: list[cp.Constraint], remaining: float
    ) -> _SolveOutcome:
        nonlocal calls
        calls += 1
        if calls == 3:
            return _SolveOutcome(cp.USER_LIMIT, None)
        return _solve_backend(objective, constraints, remaining)

    result = evaluate_station(_eligible(_state()), _request(), _backend=backend)
    assert result.status is OfferStatus.VERIFIED_FEASIBLE
    assert result.optimization_status is OptimizationStatus.FEASIBLE
    assert result.verification_status is VerificationStatus.PASS
    assert result.highest_proven_stage is OfferProofStage.CANDIDATE_SERVICE


def test_cumulative_budget_passes_only_decreasing_remaining_time() -> None:
    now = 0.0
    remaining_values: list[float] = []

    def clock() -> float:
        return now

    def backend(
        objective: cp.Minimize | cp.Maximize, constraints: list[cp.Constraint], remaining: float
    ) -> _SolveOutcome:
        nonlocal now
        remaining_values.append(remaining)
        outcome = _solve_backend(objective, constraints, remaining)
        now += 0.01
        return outcome

    result = evaluate_station(
        _eligible(_state()), _request(per_station_solve_limit_seconds=10.0), _clock=clock, _backend=backend
    )
    assert result.status is OfferStatus.VERIFIED_FEASIBLE
    assert len(remaining_values) > 8
    assert all(left > right for left, right in zip(remaining_values, remaining_values[1:]))
    assert remaining_values[0] == 10.0


def test_independent_verifier_failure_blocks_publication(monkeypatch: object) -> None:
    monkeypatch.setattr(  # type: ignore[attr-defined]
        "src.verified_charging.network_offers.station_evaluator.verify_station_allocation",
        lambda *_args: (False, "corrupt"),
    )
    result = evaluate_station(_eligible(_state()), _request())
    assert result.status is OfferStatus.UNRESOLVED
    assert result.reason_code is OfferReason.INVALID_SOLVER_RESULT
    assert result.verification_status is VerificationStatus.FAIL
    assert result.candidate_assignment is None and result.candidate_charging_slices == ()


def test_site_cap_and_existing_protected_plan_are_jointly_verified() -> None:
    state = _state(sessions=(_session(),), site_cap=40.0)
    result = evaluate_station(_eligible(state), _request())
    assert result.status is OfferStatus.VERIFIED_FEASIBLE
    by_segment: dict[tuple[int, int], float] = {}
    # Candidate evidence is exact; full-plan site-cap checking is performed by
    # the independent verifier before this offer can be published.
    for item in result.candidate_charging_slices:
        key = (item.start_minute, item.end_minute)
        by_segment[key] = by_segment.get(key, 0.0) + item.allocated_power_kw
    assert all(value <= 40.0 + 1e-6 for value in by_segment.values())


def test_faulted_and_connector_incompatible_chargers_are_not_selected() -> None:
    state = _state(
        chargers=[
            Charger("c1", ConnectorType.CCS2, 60.0, ChargerStatus.FAULTED),
            Charger("c2", ConnectorType.CHADEMO, 60.0),
        ]
    )
    result = evaluate_station(_eligible(state), _request())
    assert result.status is OfferStatus.PROVEN_INFEASIBLE
    assert result.reason_code is OfferReason.CANDIDATE_PROVEN_INFEASIBLE


def test_stage_four_preserves_existing_reference_assignment_before_canonical_tie_break() -> None:
    state = _state(sessions=(_session(),))
    state = replace(
        state,
        reference_plan=ReferencePlan((SessionAssignment("existing", "s", "c2", 0),), ()),
    )
    result = evaluate_station(_eligible(state), _request())
    assert result.status is OfferStatus.VERIFIED_FEASIBLE
    assert result.candidate_assignment is not None
    assert result.candidate_assignment.charger_id == "c1"
    assert result.highest_proven_stage is OfferProofStage.CANONICAL_SOLUTION


def _unservable_candidate() -> tuple[StationRuntimeState, InitialNetworkRequest]:
    """Station where the protected session alone consumes the whole site capacity."""
    state = _state(
        chargers=[Charger("c1", ConnectorType.CCS2, 20.0)],
        sessions=(_session(remaining=5.0, deadline=15),),
        site_cap=20.0,
    )
    return state, _request(required_energy_kwh=5.0, energy_deadline_minute=15)


def _interrupting_backend(*, at_call: int, outcome: str, solve_first: bool = True) -> _Backend:
    """Backend whose n-th call reports `outcome`, optionally after a real solve.

    `solve_first=True` emulates HiGHS hitting a limit with an incumbent already
    populated into the variables; `solve_first=False` emulates a limit with no
    solution present.
    """
    calls = 0

    def backend(
        objective: cp.Minimize | cp.Maximize, constraints: list[cp.Constraint], remaining: float
    ) -> _SolveOutcome:
        nonlocal calls
        calls += 1
        if calls == at_call:
            if solve_first:
                _solve_backend(objective, constraints, remaining)
            if outcome == cp.SOLVER_ERROR:
                raise cp.SolverError("emulated backend error")
            return _SolveOutcome(outcome, None)
        return _solve_backend(objective, constraints, remaining)

    return backend


def test_stage_one_time_limit_with_served_incumbent_publishes_verified_feasible() -> None:
    result = evaluate_station(
        _eligible(_state()), _request(), _backend=_interrupting_backend(at_call=2, outcome=cp.USER_LIMIT)
    )
    assert result.status is OfferStatus.VERIFIED_FEASIBLE
    assert result.reason_code is None
    assert result.optimization_status is OptimizationStatus.FEASIBLE
    assert result.verification_status is VerificationStatus.PASS
    assert result.highest_proven_stage is OfferProofStage.PROTECTED_FEASIBILITY
    assert result.candidate_assignment is not None
    delivered = sum(
        item.allocated_power_kw * (item.end_minute - item.start_minute) / 60.0
        for item in result.candidate_charging_slices
    )
    assert abs(delivered - 5.0) <= 1e-6


def test_stage_one_time_limit_without_incumbent_is_unresolved() -> None:
    result = evaluate_station(
        _eligible(_state()),
        _request(),
        _backend=_interrupting_backend(at_call=2, outcome=cp.USER_LIMIT, solve_first=False),
    )
    assert result.status is OfferStatus.UNRESOLVED
    assert result.reason_code is OfferReason.TIME_LIMIT_UNRESOLVED
    assert result.optimization_status is OptimizationStatus.TIME_LIMIT
    assert result.highest_proven_stage is OfferProofStage.PROTECTED_FEASIBILITY
    assert result.candidate_assignment is None and result.candidate_charging_slices == ()


def test_stage_one_time_limit_incumbent_failing_verification_is_unresolved(monkeypatch: object) -> None:
    monkeypatch.setattr(  # type: ignore[attr-defined]
        "src.verified_charging.network_offers.station_evaluator.verify_station_allocation",
        lambda *_args: (False, "corrupt"),
    )
    result = evaluate_station(
        _eligible(_state()), _request(), _backend=_interrupting_backend(at_call=2, outcome=cp.USER_LIMIT)
    )
    assert result.status is OfferStatus.UNRESOLVED
    assert result.reason_code is OfferReason.INVALID_SOLVER_RESULT
    assert result.verification_status is VerificationStatus.FAIL
    assert result.candidate_assignment is None and result.candidate_charging_slices == ()


def test_proven_candidate_infeasibility_survives_later_returned_failure() -> None:
    state, request = _unservable_candidate()
    result = evaluate_station(
        _eligible(state), request, _backend=_interrupting_backend(at_call=4, outcome=cp.INFEASIBLE)
    )
    assert result.status is OfferStatus.PROVEN_INFEASIBLE
    assert result.reason_code is OfferReason.CANDIDATE_PROVEN_INFEASIBLE
    assert result.highest_proven_stage is OfferProofStage.EXISTING_COMPLETION
    assert result.verification_status is VerificationStatus.PASS
    assert result.candidate_assignment is None and result.candidate_charging_slices == ()


def test_proven_candidate_infeasibility_survives_later_solver_error() -> None:
    state, request = _unservable_candidate()
    result = evaluate_station(
        _eligible(state), request, _backend=_interrupting_backend(at_call=4, outcome=cp.SOLVER_ERROR)
    )
    assert result.status is OfferStatus.PROVEN_INFEASIBLE
    assert result.reason_code is OfferReason.CANDIDATE_PROVEN_INFEASIBLE
    assert result.highest_proven_stage is OfferProofStage.EXISTING_COMPLETION
    assert result.verification_status is VerificationStatus.PASS


def test_solver_error_before_any_candidate_proof_stays_unresolved() -> None:
    result = evaluate_station(
        _eligible(_state()), _request(), _backend=_interrupting_backend(at_call=2, outcome=cp.SOLVER_ERROR)
    )
    assert result.status is OfferStatus.UNRESOLVED
    assert result.reason_code is OfferReason.SOLVER_ERROR
    assert result.optimization_status is OptimizationStatus.ERROR
    assert result.candidate_assignment is None and result.candidate_charging_slices == ()
