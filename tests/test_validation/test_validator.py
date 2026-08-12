from copy import deepcopy
from dataclasses import FrozenInstanceError

import pytest

from src.domain import (
    AcceptedPlan,
    Charger,
    ChargerStatus,
    ConnectorType,
    ConstraintViolationCode,
    EVRequest,
    NetworkState,
    Station,
)
from src.validation import CandidatePlan, validate_candidate_plan


def _request(*, connector: ConnectorType = ConnectorType.CCS2, max_power_kw: float = 50.0) -> EVRequest:
    return EVRequest("request-001", "origin-001", connector, 20.0, max_power_kw, 0, 100, 30)


def _state(
    *,
    charger_status: ChargerStatus = ChargerStatus.AVAILABLE,
    charger_power_kw: float = 50.0,
    site_cap_kw: float = 100.0,
    plans: list[AcceptedPlan] | None = None,
) -> tuple[NetworkState, Station, Charger]:
    charger = Charger("charger-001", ConnectorType.CCS2, charger_power_kw, charger_status)
    station = Station("station-001", site_cap_kw, [charger])
    return NetworkState({station.id: station}, 0, committed_plans=plans or []), station, charger


def _candidate(*, start: int = 10, end: int = 20, power_kw: float = 40.0) -> CandidatePlan:
    return CandidatePlan("request-001", "station-001", "charger-001", start, end, power_kw)


def test_candidate_plan_is_immutable_and_validates_fields() -> None:
    candidate = _candidate()
    assert candidate.end_minute == 20
    with pytest.raises(FrozenInstanceError):
        candidate.start_minute = 11  # type: ignore[misc]

    for kwargs, field_name in (
        ({"request_id": ""}, "request_id"),
        ({"station_id": ""}, "station_id"),
        ({"charger_id": ""}, "charger_id"),
        ({"start_minute": -1}, "start_minute"),
        ({"end_minute": 10}, "end_minute"),
        ({"allocated_power_kw": 0.0}, "allocated_power_kw"),
    ):
        values = {
            "request_id": "request-001",
            "station_id": "station-001",
            "charger_id": "charger-001",
            "start_minute": 10,
            "end_minute": 20,
            "allocated_power_kw": 40.0,
        }
        values.update(kwargs)
        try:
            CandidatePlan(**values)
        except ValueError as error:
            assert field_name in str(error)
        else:
            raise AssertionError("invalid CandidatePlan was accepted")


def test_validator_returns_no_violation_for_valid_candidate() -> None:
    state, station, charger = _state()

    result = validate_candidate_plan(state, _candidate(), _request(), station, charger)

    assert result.is_valid
    assert result.violations == ()


def test_validator_detects_connector_mismatch() -> None:
    state, station, charger = _state()

    result = validate_candidate_plan(state, _candidate(), _request(connector=ConnectorType.CHADEMO), station, charger)

    assert [item.code for item in result.violations] == [ConstraintViolationCode.CONNECTOR_MISMATCH]
    assert result.violations[0].subject_id == "charger-001"


def test_validator_detects_faulted_charger_and_same_charger_overlap() -> None:
    state, station, charger = _state(charger_status=ChargerStatus.FAULTED)
    faulted_result = validate_candidate_plan(state, _candidate(), _request(), station, charger)

    overlap_plan = AcceptedPlan("request-other", "station-001", "charger-001", 15, 25, 20.0)
    occupied_state, occupied_station, occupied_charger = _state(plans=[overlap_plan])
    occupied_result = validate_candidate_plan(
        occupied_state, _candidate(), _request(), occupied_station, occupied_charger
    )

    assert [item.code for item in faulted_result.violations] == [ConstraintViolationCode.CHARGER_UNAVAILABLE]
    assert [item.code for item in occupied_result.violations] == [ConstraintViolationCode.CHARGER_UNAVAILABLE]


def test_adjacent_plan_does_not_make_charger_unavailable() -> None:
    adjacent = AcceptedPlan("request-other", "station-001", "charger-001", 20, 30, 20.0)
    state, station, charger = _state(plans=[adjacent])

    result = validate_candidate_plan(state, _candidate(), _request(), station, charger)

    assert result.is_valid


def test_validator_detects_charger_and_request_power_limits() -> None:
    state, station, charger = _state(charger_power_kw=40.0)
    charger_limited = validate_candidate_plan(state, _candidate(power_kw=41.0), _request(), station, charger)
    request_limited = validate_candidate_plan(
        state, _candidate(power_kw=41.0), _request(max_power_kw=40.0), station, charger
    )

    assert [item.code for item in charger_limited.violations] == [ConstraintViolationCode.POWER_LIMIT_EXCEEDED]
    assert [item.code for item in request_limited.violations] == [ConstraintViolationCode.POWER_LIMIT_EXCEEDED]


def test_exact_power_limit_equality_is_valid() -> None:
    state, station, charger = _state(charger_power_kw=40.0)

    result = validate_candidate_plan(state, _candidate(power_kw=40.0), _request(max_power_kw=40.0), station, charger)

    assert result.is_valid


def test_validator_uses_peak_concurrent_site_power_not_overlap_sum() -> None:
    candidate_charger = Charger("charger-candidate", ConnectorType.CCS2, 50.0)
    charger_a = Charger("charger-a", ConnectorType.CCS2, 50.0)
    charger_b = Charger("charger-b", ConnectorType.CCS2, 50.0)
    station = Station("station-001", 100.0, [candidate_charger, charger_a, charger_b])
    plans = [
        AcceptedPlan("request-a", station.id, charger_a.id, 0, 5, 40.0),
        AcceptedPlan("request-b", station.id, charger_b.id, 5, 10, 40.0),
    ]
    state = NetworkState({station.id: station}, 0, committed_plans=plans)
    candidate = CandidatePlan("request-001", station.id, candidate_charger.id, 0, 10, 50.0)

    result = validate_candidate_plan(state, candidate, _request(), station, candidate_charger)

    assert result.is_valid


def test_site_power_cap_exceeded_and_equality_is_valid() -> None:
    existing = AcceptedPlan("request-other", "station-001", "charger-other", 10, 20, 40.0)
    state, station, charger = _state(site_cap_kw=80.0, plans=[existing])

    exceeded = validate_candidate_plan(state, _candidate(power_kw=41.0), _request(), station, charger)
    equal = validate_candidate_plan(state, _candidate(power_kw=40.0), _request(), station, charger)

    assert [item.code for item in exceeded.violations] == [ConstraintViolationCode.SITE_POWER_CAP_EXCEEDED]
    assert equal.is_valid


def test_site_power_includes_committed_plan_on_a_faulted_other_charger() -> None:
    candidate_charger = Charger("charger-candidate", ConnectorType.CCS2, 50.0)
    faulted_charger = Charger("charger-faulted", ConnectorType.CCS2, 50.0, ChargerStatus.FAULTED)
    station = Station("station-001", 80.0, [candidate_charger, faulted_charger])
    state = NetworkState(
        {station.id: station},
        0,
        committed_plans=[AcceptedPlan("request-other", station.id, faulted_charger.id, 10, 20, 40.0)],
    )
    candidate = CandidatePlan("request-001", station.id, candidate_charger.id, 10, 20, 50.0)

    result = validate_candidate_plan(state, candidate, _request(), station, candidate_charger)

    assert [item.code for item in result.violations] == [ConstraintViolationCode.SITE_POWER_CAP_EXCEEDED]


def test_validator_collects_all_violations_in_canonical_order() -> None:
    state, station, charger = _state(charger_status=ChargerStatus.FAULTED, site_cap_kw=30.0)

    result = validate_candidate_plan(
        state,
        _candidate(power_kw=60.0),
        _request(connector=ConnectorType.CHADEMO, max_power_kw=50.0),
        station,
        charger,
    )

    assert [item.code for item in result.violations] == [
        ConstraintViolationCode.CONNECTOR_MISMATCH,
        ConstraintViolationCode.CHARGER_UNAVAILABLE,
        ConstraintViolationCode.POWER_LIMIT_EXCEEDED,
        ConstraintViolationCode.SITE_POWER_CAP_EXCEEDED,
    ]
    assert [item.subject_id for item in result.violations] == [
        "charger-001",
        "charger-001",
        "charger-001",
        "station-001",
    ]


def test_validator_is_pure_and_repeated_calls_are_equal() -> None:
    plan = AcceptedPlan("request-other", "station-001", "charger-other", 10, 20, 20.0)
    state, station, charger = _state(plans=[plan])
    before = deepcopy(state)

    first = validate_candidate_plan(state, _candidate(), _request(), station, charger)
    second = validate_candidate_plan(state, _candidate(), _request(), station, charger)

    assert first == second
    assert state == before
