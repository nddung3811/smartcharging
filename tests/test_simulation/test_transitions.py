from copy import deepcopy

from src.domain import (
    AcceptedPlan,
    Charger,
    ChargerFailureEvent,
    ChargerStatus,
    ConnectorType,
    ConstraintViolation,
    ConstraintViolationCode,
    EVRequest,
    NetworkState,
    Station,
    ValidationResult,
)
from src.simulation import (
    CommitCandidateResult,
    TransitionFailureCode,
    TransitionResult,
    advance_clock,
    apply_charger_failure,
    commit_candidate,
    enqueue_request,
)
from src.validation import CandidatePlan


def _request(request_id: str = "request-001", *, arrival_minute: int = 0, power_kw: float = 50.0) -> EVRequest:
    return EVRequest(request_id, "origin-001", ConnectorType.CCS2, 20.0, power_kw, arrival_minute, 100, 30)


def _state(*, current_minute: int = 0) -> tuple[NetworkState, Station, Charger]:
    charger = Charger("charger-001", ConnectorType.CCS2, 50.0)
    station = Station("station-001", 100.0, [charger])
    return NetworkState({station.id: station}, current_minute), station, charger


def _candidate(request_id: str = "request-001", *, start: int = 10, power_kw: float = 40.0) -> CandidatePlan:
    return CandidatePlan(request_id, "station-001", "charger-001", start, start + 10, power_kw)


def _accepted_plan() -> AcceptedPlan:
    return AcceptedPlan("request-001", "station-001", "charger-001", 10, 20, 40.0)


def _valid_validation_result() -> ValidationResult:
    return ValidationResult(is_valid=True, violations=())


def _invalid_validation_result() -> ValidationResult:
    violation = ConstraintViolation(ConstraintViolationCode.CONNECTOR_MISMATCH, "charger-001")
    return ValidationResult(is_valid=False, violations=(violation,))


def test_commit_candidate_result_accepts_only_the_three_contract_shapes() -> None:
    success = CommitCandidateResult(TransitionResult.success(), _valid_validation_result(), _accepted_plan())
    validation_failure = CommitCandidateResult(
        TransitionResult.failure(TransitionFailureCode.VALIDATION_FAILED), _invalid_validation_result(), None
    )
    lifecycle_failure = CommitCandidateResult(
        TransitionResult.failure(TransitionFailureCode.REQUEST_NOT_FOUND), None, None
    )

    assert success.accepted_plan is not None
    assert validation_failure.validation_result is not None
    assert lifecycle_failure.transition_result.failure_code is TransitionFailureCode.REQUEST_NOT_FOUND


def test_commit_candidate_result_rejects_invalid_contract_shapes() -> None:
    invalid_cases = (
        (TransitionResult.success(), None, _accepted_plan()),
        (TransitionResult.success(), _valid_validation_result(), None),
        (TransitionResult.success(), _invalid_validation_result(), _accepted_plan()),
        (TransitionResult.failure(TransitionFailureCode.VALIDATION_FAILED), None, None),
        (TransitionResult.failure(TransitionFailureCode.VALIDATION_FAILED), _valid_validation_result(), None),
        (
            TransitionResult.failure(TransitionFailureCode.VALIDATION_FAILED),
            _invalid_validation_result(),
            _accepted_plan(),
        ),
        (TransitionResult.failure(TransitionFailureCode.REQUEST_NOT_FOUND), _invalid_validation_result(), None),
        (TransitionResult.failure(TransitionFailureCode.REQUEST_NOT_FOUND), None, _accepted_plan()),
    )

    for transition_result, validation_result, accepted_plan in invalid_cases:
        try:
            CommitCandidateResult(transition_result, validation_result, accepted_plan)
        except ValueError:
            pass
        else:
            raise AssertionError("invalid commit candidate result was accepted")


def test_enqueue_succeeds_once_and_rejects_all_duplicate_locations_atomically() -> None:
    state, _, _ = _state()
    request = _request()

    success = enqueue_request(state, request)
    queued_before_duplicate = deepcopy(state)
    queued_duplicate = enqueue_request(state, request)

    active_state, _, _ = _state()
    active_state.active_requests = [request]
    active_before_duplicate = deepcopy(active_state)
    active_duplicate = enqueue_request(active_state, request)

    committed_state, _, _ = _state()
    committed_state.committed_plans = [AcceptedPlan(request.id, "station-001", "charger-001", 10, 20, 40.0)]
    committed_before_duplicate = deepcopy(committed_state)
    committed_duplicate = enqueue_request(committed_state, request)

    assert success.is_success
    assert state.queued_requests == [request]
    assert queued_duplicate.failure_code is TransitionFailureCode.DUPLICATE_REQUEST
    assert state == queued_before_duplicate
    assert active_duplicate.failure_code is TransitionFailureCode.DUPLICATE_REQUEST
    assert active_state == active_before_duplicate
    assert committed_duplicate.failure_code is TransitionFailureCode.DUPLICATE_REQUEST
    assert committed_state == committed_before_duplicate


def test_advance_clock_is_monotonic_and_keeps_active_requests_after_plan_end() -> None:
    state, _, _ = _state(current_minute=5)
    request = _request()
    state.active_requests = [request]
    state.committed_plans = [AcceptedPlan(request.id, "station-001", "charger-001", 5, 10, 40.0)]

    assert advance_clock(state, 15).is_success
    assert state.current_minute == 15
    assert state.active_requests == [request]
    assert advance_clock(state, 15).is_success
    before_regression = deepcopy(state)
    regression = advance_clock(state, 14)

    assert regression.failure_code is TransitionFailureCode.CLOCK_REGRESSION
    assert state == before_regression


def test_charger_failure_marks_faulted_and_returns_ordered_affected_requests_without_removal() -> None:
    state, station, charger = _state(current_minute=5)
    plans = [
        AcceptedPlan("request-later", station.id, charger.id, 20, 30, 20.0),
        AcceptedPlan("request-current", station.id, charger.id, 5, 20, 20.0),
        AcceptedPlan("request-ended", station.id, charger.id, 0, 10, 20.0),
        AcceptedPlan("request-other", station.id, "charger-other", 0, 30, 20.0),
    ]
    state.committed_plans = plans
    state.active_requests = [_request("request-current"), _request("request-later")]

    result = apply_charger_failure(state, ChargerFailureEvent(station.id, charger.id, 10))

    assert result.is_success
    assert result.affected_request_ids == ("request-current", "request-later")
    assert charger.status is ChargerStatus.FAULTED
    assert state.current_minute == 10
    assert state.committed_plans == plans
    assert [request.id for request in state.active_requests] == ["request-current", "request-later"]


def test_charger_failure_rejects_past_and_missing_references_atomically() -> None:
    state, station, charger = _state(current_minute=10)
    before_past = deepcopy(state)
    past = apply_charger_failure(state, ChargerFailureEvent(station.id, charger.id, 9))

    missing_station = apply_charger_failure(state, ChargerFailureEvent("missing", charger.id, 10))
    missing_charger = apply_charger_failure(state, ChargerFailureEvent(station.id, "missing", 10))

    assert past.failure_code is TransitionFailureCode.EVENT_IN_PAST
    assert state == before_past
    assert missing_station.failure_code is TransitionFailureCode.STATION_NOT_FOUND
    assert missing_charger.failure_code is TransitionFailureCode.CHARGER_NOT_FOUND


def test_charger_failure_at_current_minute_is_successful() -> None:
    state, station, charger = _state(current_minute=10)

    result = apply_charger_failure(state, ChargerFailureEvent(station.id, charger.id, 10))

    assert result.is_success
    assert charger.status is ChargerStatus.FAULTED
    assert state.current_minute == 10


def test_commit_candidate_returns_structured_reference_and_lifecycle_failures() -> None:
    empty_state, _, _ = _state()
    missing_request = commit_candidate(empty_state, _candidate())

    state, _, _ = _state()
    request = _request()
    enqueue_request(state, request)
    missing_station = commit_candidate(state, CandidatePlan(request.id, "missing", "charger-001", 10, 20, 40.0))
    missing_charger = commit_candidate(state, CandidatePlan(request.id, "station-001", "missing", 10, 20, 40.0))
    state.active_requests = [request]
    state.queued_requests = []
    not_queued = commit_candidate(state, _candidate())

    for result, code in (
        (missing_request, TransitionFailureCode.REQUEST_NOT_FOUND),
        (missing_station, TransitionFailureCode.STATION_NOT_FOUND),
        (missing_charger, TransitionFailureCode.CHARGER_NOT_FOUND),
        (not_queued, TransitionFailureCode.REQUEST_NOT_QUEUED),
    ):
        assert result.transition_result.failure_code is code
        assert result.validation_result is None
        assert result.accepted_plan is None


def test_commit_candidate_applies_temporal_precedence_before_validation() -> None:
    state, _, _ = _state(current_minute=10)
    request = _request(arrival_minute=15)
    enqueue_request(state, request)
    before = deepcopy(state)

    both_invalid = commit_candidate(state, _candidate(start=5))
    before_arrival = commit_candidate(state, _candidate(start=10))

    assert both_invalid.transition_result.failure_code is TransitionFailureCode.CANDIDATE_IN_PAST
    assert before_arrival.transition_result.failure_code is TransitionFailureCode.CANDIDATE_BEFORE_ARRIVAL
    assert state == before


def test_commit_candidate_validation_failure_does_not_mutate_state() -> None:
    state, _, _ = _state()
    request = _request(power_kw=30.0)
    enqueue_request(state, request)
    before = deepcopy(state)

    result = commit_candidate(state, _candidate(power_kw=40.0))

    assert result.transition_result.failure_code is TransitionFailureCode.VALIDATION_FAILED
    assert result.validation_result is not None
    assert not result.validation_result.is_valid
    assert result.accepted_plan is None
    assert state == before


def test_commit_candidate_moves_queued_request_to_active_once_and_cannot_retry() -> None:
    state, _, _ = _state()
    request = _request()
    enqueue_request(state, request)

    result = commit_candidate(state, _candidate())
    retry = commit_candidate(state, _candidate())

    assert result.transition_result.is_success
    assert result.validation_result is not None and result.validation_result.is_valid
    assert result.accepted_plan is not None
    assert state.queued_requests == []
    assert state.active_requests == [request]
    assert state.committed_plans == [result.accepted_plan]
    assert retry.transition_result.failure_code is TransitionFailureCode.REQUEST_NOT_QUEUED
    assert len(state.committed_plans) == 1
