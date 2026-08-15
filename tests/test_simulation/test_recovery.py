from copy import deepcopy

from src.domain import AcceptedPlan, Charger, ConnectorType, EVRequest, NetworkState, Station
from src.simulation import TransitionFailureCode, finalize_queued_request, prepare_replan


def _state() -> tuple[NetworkState, EVRequest, AcceptedPlan]:
    charger = Charger("charger-001", ConnectorType.CCS2, 50.0)
    station = Station("station-001", 50.0, [charger])
    original = EVRequest("request-001", "origin-001", ConnectorType.CCS2, 10.0, 50.0, 0, 100, 30)
    plan = AcceptedPlan(original.id, station.id, charger.id, 0, 20, 50.0)
    return NetworkState({station.id: station}, 5, active_requests=[original], committed_plans=[plan]), original, plan


def test_prepare_replan_atomically_supersedes_plan_and_queues_recovery_request() -> None:
    state, original, plan = _state()
    unrelated = EVRequest("request-002", "origin-002", ConnectorType.CCS2, 10.0, 50.0, 0, 100, 30)
    unrelated_plan = AcceptedPlan(unrelated.id, plan.station_id, plan.charger_id, 40, 60, plan.allocated_power_kw)
    state.active_requests.append(unrelated)
    state.committed_plans.append(unrelated_plan)
    recovery = EVRequest(original.id, "station-001", original.required_connector_type, 10.0, 50.0, 5, 100, 30)

    result = prepare_replan(state, recovery)

    assert result.transition_result.is_success
    assert result.superseded_plan == plan
    assert state.committed_plans == [unrelated_plan]
    assert state.active_requests == [unrelated]
    assert state.queued_requests == [recovery]


def test_prepare_replan_failure_leaves_state_unchanged() -> None:
    state, original, _ = _state()
    state.active_requests = []
    before = deepcopy(state)
    recovery = EVRequest(original.id, "station-001", original.required_connector_type, 10.0, 50.0, 5, 100, 30)

    result = prepare_replan(state, recovery)

    assert result.transition_result.failure_code is TransitionFailureCode.REQUEST_NOT_FOUND
    assert state == before


def test_prepare_replan_rejects_duplicate_committed_plans_atomically() -> None:
    state, original, plan = _state()
    duplicate = AcceptedPlan(original.id, plan.station_id, plan.charger_id, 20, 40, plan.allocated_power_kw)
    state.committed_plans.append(duplicate)
    before = deepcopy(state)
    recovery = EVRequest(original.id, "station-001", original.required_connector_type, 10.0, 50.0, 5, 100, 30)

    result = prepare_replan(state, recovery)

    assert result.transition_result.failure_code is TransitionFailureCode.RECOVERY_LIFECYCLE_INVALID
    assert result.superseded_plan is None
    assert state == before


def test_prepare_replan_rejects_missing_committed_plan_atomically() -> None:
    state, original, _ = _state()
    state.committed_plans = []
    before = deepcopy(state)
    recovery = EVRequest(original.id, "station-001", original.required_connector_type, 10.0, 50.0, 5, 100, 30)

    result = prepare_replan(state, recovery)

    assert result.transition_result.failure_code is TransitionFailureCode.RECOVERY_LIFECYCLE_INVALID
    assert result.superseded_plan is None
    assert state == before


def test_prepare_replan_rejects_duplicate_active_request_atomically() -> None:
    state, original, _ = _state()
    state.active_requests.append(original)
    before = deepcopy(state)
    recovery = EVRequest(original.id, "station-001", original.required_connector_type, 10.0, 50.0, 5, 100, 30)

    result = prepare_replan(state, recovery)

    assert result.transition_result.failure_code is TransitionFailureCode.RECOVERY_LIFECYCLE_INVALID
    assert result.superseded_plan is None
    assert state == before


def test_prepare_replan_rejects_already_queued_request_atomically() -> None:
    state, original, _ = _state()
    state.queued_requests.append(original)
    before = deepcopy(state)
    recovery = EVRequest(original.id, "station-001", original.required_connector_type, 10.0, 50.0, 5, 100, 30)

    result = prepare_replan(state, recovery)

    assert result.transition_result.failure_code is TransitionFailureCode.RECOVERY_LIFECYCLE_INVALID
    assert result.superseded_plan is None
    assert state == before


def test_terminal_cleanup_removes_only_the_queued_request() -> None:
    state, original, _ = _state()
    other = EVRequest("request-002", "origin-002", ConnectorType.CCS2, 10.0, 50.0, 0, 100, 30)
    state.queued_requests = [original, other]

    result = finalize_queued_request(state, original.id)

    assert result.is_success
    assert state.queued_requests == [other]
    assert state.active_requests == [original]
    assert finalize_queued_request(state, original.id).failure_code is TransitionFailureCode.REQUEST_NOT_QUEUED
