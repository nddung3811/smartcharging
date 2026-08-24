"""Observation-first immutable M3.2 runtime transitions."""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from enum import StrEnum

from src.verified_charging.domain.charging import Charger, ChargerStatus, Station
from src.verified_charging.optimization.contracts import ENERGY_TOLERANCE_KWH
from src.verified_charging.runtime.models import (
    GuaranteeStatus,
    PlanSource,
    ReferencePlan,
    RuntimeFailureCode,
    RuntimeObservation,
    RuntimePhase,
    RuntimeSession,
    ServiceStatus,
    StationRuntimeState,
)


class TerminationReason(StrEnum):
    TARGET_COMPLETED = "TARGET_COMPLETED"
    DEPARTED_BEFORE_TARGET = "DEPARTED_BEFORE_TARGET"
    LEFT_WHILE_WAITING = "LEFT_WHILE_WAITING"


@dataclass(frozen=True, slots=True)
class SessionTerminationOutcome:
    request_id: str
    occurred_minute: int
    remaining_energy_kwh: float
    reason: TerminationReason


@dataclass(frozen=True, slots=True)
class RuntimeTransitionResult:
    applied: bool
    code: RuntimeFailureCode | None
    state: StationRuntimeState
    termination_outcome: SessionTerminationOutcome | None = None
    reoptimization_result: object | None = None
    prior_reference: ReferencePlan | None = None
    requalification_request_id: str | None = None


@dataclass(frozen=True, slots=True)
class RuntimeObserved:
    occurred_minute: int
    sequence: int
    observation: RuntimeObservation


@dataclass(frozen=True, slots=True)
class VehicleConnected(RuntimeObserved):
    request_id: str = ""
    charger_id: str = ""


@dataclass(frozen=True, slots=True)
class VehicleDeparted(RuntimeObserved):
    request_id: str = ""


@dataclass(frozen=True, slots=True)
class ChargerFaulted(RuntimeObserved):
    station_id: str = ""
    charger_id: str = ""


@dataclass(frozen=True, slots=True)
class ChargerRecovered(ChargerFaulted):
    pass


@dataclass(frozen=True, slots=True)
class SessionAdmitted(RuntimeObserved):
    session: RuntimeSession | None = None


@dataclass(frozen=True, slots=True)
class VehicleRelocated(RuntimeObserved):
    request_id: str = ""
    from_charger_id: str = ""
    target_charger_id: str = ""


@dataclass(frozen=True, slots=True)
class SessionRequalificationRequested(RuntimeObserved):
    request_id: str = ""


def apply_message(state: StationRuntimeState, message: RuntimeObserved) -> RuntimeTransitionResult:
    """Validate/synchronize first; never mutate the rejected prior state."""
    try:
        state.validate()
    except ValueError:
        return RuntimeTransitionResult(False, RuntimeFailureCode.INVALID_SESSION_DATA, state)
    failure = _common_failure(state, message)
    if failure is not None:
        return RuntimeTransitionResult(False, failure, state)
    if any(
        isinstance(remaining, bool)
        or not isinstance(remaining, int | float)
        or not math.isfinite(remaining)
        or remaining < 0
        for remaining in message.observation.remaining_energy_kwh_by_request.values()
    ):
        return RuntimeTransitionResult(False, RuntimeFailureCode.INVALID_SESSION_DATA, state)
    if set(message.observation.remaining_energy_kwh_by_request) != {item.request_id for item in state.sessions}:
        return RuntimeTransitionResult(False, RuntimeFailureCode.INVALID_SESSION_DATA, state)
    synchronized = _synchronize(state, message.observation, message.occurred_minute)
    try:
        synchronized.validate()
    except ValueError:
        return RuntimeTransitionResult(False, RuntimeFailureCode.INVALID_SESSION_DATA, state)
    if isinstance(message, VehicleConnected):
        result = _connect(synchronized, message)
    elif isinstance(message, SessionAdmitted):
        result = _admit(synchronized, message)
    elif isinstance(message, VehicleDeparted):
        result = _depart(synchronized, message)
    elif isinstance(message, ChargerRecovered):
        result = _recover(synchronized, message)
    elif isinstance(message, ChargerFaulted):
        result = _fault(synchronized, message)
    elif isinstance(message, VehicleRelocated):
        result = _relocate(synchronized, message)
    elif isinstance(message, SessionRequalificationRequested):
        result = _requalify(synchronized, message)
    else:
        result = RuntimeTransitionResult(True, None, _commit(synchronized, message.sequence, message.occurred_minute))
    if not result.applied:
        return RuntimeTransitionResult(False, result.code, state)
    try:
        result.state.validate()
    except ValueError:
        return RuntimeTransitionResult(False, RuntimeFailureCode.INVALID_SESSION_DATA, state)
    requalify_id: str | None = None
    if isinstance(message, VehicleRelocated | SessionRequalificationRequested):
        requalify_id = message.request_id
    elif isinstance(message, ChargerRecovered):
        blocked = next(
            (
                item.request_id
                for item in state.sessions
                if item.charger_id == message.charger_id and item.phase is RuntimePhase.BLOCKED_BY_FAULT
            ),
            None,
        )
        requalify_id = blocked
    return replace(
        result,
        prior_reference=state.reference_plan,
        requalification_request_id=requalify_id,
    )


def _common_failure(state: StationRuntimeState, message: RuntimeObserved) -> RuntimeFailureCode | None:
    if (
        isinstance(message.occurred_minute, bool)
        or not isinstance(message.occurred_minute, int)
        or message.occurred_minute < 0
        or isinstance(message.sequence, bool)
        or not isinstance(message.sequence, int)
        or message.sequence < 0
        or isinstance(message.observation.observed_minute, bool)
        or not isinstance(message.observation.observed_minute, int)
        or message.observation.observed_minute < 0
    ):
        return RuntimeFailureCode.INVALID_SESSION_DATA
    expected = state.last_event_sequence + 1
    if message.sequence < expected:
        return RuntimeFailureCode.STALE_SEQUENCE
    if message.sequence > expected:
        return RuntimeFailureCode.SEQUENCE_GAP
    if message.occurred_minute < state.current_minute:
        return RuntimeFailureCode.NON_MONOTONIC_TIME
    if message.observation.observed_minute != message.occurred_minute:
        return RuntimeFailureCode.OBSERVATION_MISMATCH
    return None


def _synchronize(state: StationRuntimeState, observation: RuntimeObservation, minute: int) -> StationRuntimeState:
    sessions: list[RuntimeSession] = []
    for session in state.sessions:
        remaining = observation.remaining_energy_kwh_by_request.get(session.request_id, session.remaining_energy_kwh)
        phase = session.phase
        if (
            phase in (RuntimePhase.CONNECTED_CHARGING, RuntimePhase.BLOCKED_BY_FAULT)
            and remaining <= ENERGY_TOLERANCE_KWH
        ):
            phase = RuntimePhase.CONNECTED_COMPLETE
        sessions.append(replace(session, remaining_energy_kwh=remaining, phase=phase))
    return replace(state, current_minute=minute, sessions=tuple(sessions))


def _commit(state: StationRuntimeState, sequence: int, minute: int) -> StationRuntimeState:
    return replace(
        state,
        current_minute=minute,
        last_event_sequence=sequence,
        reference_plan=ReferencePlan.empty(),
        reference_plan_source=PlanSource.NONE,
        reference_guarantee_status=GuaranteeStatus.NONE,
    )


def _connect(state: StationRuntimeState, message: VehicleConnected) -> RuntimeTransitionResult:
    session = _session(state, message.request_id)
    charger = _charger(state, message.charger_id)
    if session is None:
        return RuntimeTransitionResult(False, RuntimeFailureCode.UNKNOWN_REQUEST, state)
    if charger is None:
        return RuntimeTransitionResult(False, RuntimeFailureCode.UNKNOWN_CHARGER, state)
    if session.phase is not RuntimePhase.WAITING:
        return RuntimeTransitionResult(False, RuntimeFailureCode.INVALID_PHASE, state)
    if charger.status is not ChargerStatus.AVAILABLE:
        return RuntimeTransitionResult(False, RuntimeFailureCode.CHARGER_UNAVAILABLE, state)
    if charger.connector_type is not session.connector_type:
        return RuntimeTransitionResult(False, RuntimeFailureCode.CONNECTOR_MISMATCH, state)
    if any(item.charger_id == charger.id for item in state.sessions if item.request_id != session.request_id):
        return RuntimeTransitionResult(False, RuntimeFailureCode.CHARGER_OCCUPIED, state)
    updated = tuple(
        replace(item, phase=RuntimePhase.CONNECTED_CHARGING, charger_id=charger.id)
        if item.request_id == session.request_id
        else item
        for item in state.sessions
    )
    return RuntimeTransitionResult(
        True, None, _commit(replace(state, sessions=updated), message.sequence, message.occurred_minute)
    )


def _admit(state: StationRuntimeState, message: SessionAdmitted) -> RuntimeTransitionResult:
    session = message.session
    if session is None:
        return RuntimeTransitionResult(False, RuntimeFailureCode.INVALID_SESSION_DATA, state)
    if session.request_id in {item.request_id for item in state.sessions}:
        return RuntimeTransitionResult(False, RuntimeFailureCode.DUPLICATE_REQUEST, state)
    valid = (
        session.station_id == state.station.id
        and session.phase is RuntimePhase.WAITING
        and session.service_status is ServiceStatus.PROTECTED
        and session.charger_id is None
        and session.remaining_energy_kwh > ENERGY_TOLERANCE_KWH
        and session.max_power_kw > 0
        and session.earliest_start_minute >= message.occurred_minute
        and session.energy_deadline_minute > session.earliest_start_minute
    )
    if not valid:
        return RuntimeTransitionResult(False, RuntimeFailureCode.INVALID_SESSION_DATA, state)
    return RuntimeTransitionResult(
        True,
        None,
        _commit(replace(state, sessions=(*state.sessions, session)), message.sequence, message.occurred_minute),
    )


def _depart(state: StationRuntimeState, message: VehicleDeparted) -> RuntimeTransitionResult:
    session = _session(state, message.request_id)
    if session is None:
        return RuntimeTransitionResult(False, RuntimeFailureCode.UNKNOWN_REQUEST, state)
    reason = (
        TerminationReason.LEFT_WHILE_WAITING
        if session.phase is RuntimePhase.WAITING
        else (
            TerminationReason.TARGET_COMPLETED
            if session.remaining_energy_kwh <= ENERGY_TOLERANCE_KWH
            else TerminationReason.DEPARTED_BEFORE_TARGET
        )
    )
    outcome = SessionTerminationOutcome(
        session.request_id, message.occurred_minute, session.remaining_energy_kwh, reason
    )
    committed = _commit(
        replace(
            state,
            sessions=tuple(item for item in state.sessions if item.request_id != session.request_id),
            termination_outcomes=(*state.termination_outcomes, outcome),
        ),
        message.sequence,
        message.occurred_minute,
    )
    return RuntimeTransitionResult(True, None, committed, outcome)


def _fault(state: StationRuntimeState, message: ChargerFaulted) -> RuntimeTransitionResult:
    if message.station_id != state.station.id:
        return RuntimeTransitionResult(False, RuntimeFailureCode.STATION_MISMATCH, state)
    charger = _charger(state, message.charger_id)
    if charger is None:
        return RuntimeTransitionResult(False, RuntimeFailureCode.UNKNOWN_CHARGER, state)
    if charger.status is not ChargerStatus.AVAILABLE:
        return RuntimeTransitionResult(False, RuntimeFailureCode.INVALID_CHARGER_STATUS, state)
    updated_station = _station_with_status(state.station, charger.id, ChargerStatus.FAULTED)
    sessions = tuple(
        replace(item, phase=RuntimePhase.BLOCKED_BY_FAULT, service_status=ServiceStatus.DISRUPTED)
        if item.charger_id == charger.id and item.phase is RuntimePhase.CONNECTED_CHARGING
        else item
        for item in state.sessions
    )
    return RuntimeTransitionResult(
        True,
        None,
        _commit(replace(state, station=updated_station, sessions=sessions), message.sequence, message.occurred_minute),
    )


def _recover(state: StationRuntimeState, message: ChargerRecovered) -> RuntimeTransitionResult:
    if message.station_id != state.station.id:
        return RuntimeTransitionResult(False, RuntimeFailureCode.STATION_MISMATCH, state)
    charger = _charger(state, message.charger_id)
    if charger is None:
        return RuntimeTransitionResult(False, RuntimeFailureCode.UNKNOWN_CHARGER, state)
    if charger.status is not ChargerStatus.FAULTED:
        return RuntimeTransitionResult(False, RuntimeFailureCode.INVALID_CHARGER_STATUS, state)
    updated_station = _station_with_status(state.station, charger.id, ChargerStatus.AVAILABLE)
    sessions = tuple(
        replace(item, phase=RuntimePhase.CONNECTED_CHARGING)
        if item.charger_id == charger.id and item.phase is RuntimePhase.BLOCKED_BY_FAULT
        else item
        for item in state.sessions
    )
    return RuntimeTransitionResult(
        True,
        None,
        _commit(replace(state, station=updated_station, sessions=sessions), message.sequence, message.occurred_minute),
    )


def _relocate(state: StationRuntimeState, message: VehicleRelocated) -> RuntimeTransitionResult:
    session = _session(state, message.request_id)
    target = _charger(state, message.target_charger_id)
    if session is None:
        return RuntimeTransitionResult(False, RuntimeFailureCode.UNKNOWN_REQUEST, state)
    if session.phase is not RuntimePhase.BLOCKED_BY_FAULT or session.service_status is not ServiceStatus.DISRUPTED:
        return RuntimeTransitionResult(False, RuntimeFailureCode.INVALID_PHASE, state)
    if session.charger_id != message.from_charger_id:
        return RuntimeTransitionResult(False, RuntimeFailureCode.WRONG_SOURCE_CHARGER, state)
    if target is None:
        return RuntimeTransitionResult(False, RuntimeFailureCode.UNKNOWN_CHARGER, state)
    if target.status is not ChargerStatus.AVAILABLE:
        return RuntimeTransitionResult(False, RuntimeFailureCode.CHARGER_UNAVAILABLE, state)
    if target.connector_type is not session.connector_type:
        return RuntimeTransitionResult(False, RuntimeFailureCode.CONNECTOR_MISMATCH, state)
    if any(item.charger_id == target.id for item in state.sessions if item.request_id != session.request_id):
        return RuntimeTransitionResult(False, RuntimeFailureCode.CHARGER_OCCUPIED, state)
    sessions = tuple(
        replace(item, charger_id=target.id, phase=RuntimePhase.CONNECTED_CHARGING)
        if item.request_id == session.request_id
        else item
        for item in state.sessions
    )
    return RuntimeTransitionResult(
        True, None, _commit(replace(state, sessions=sessions), message.sequence, message.occurred_minute)
    )


def _requalify(state: StationRuntimeState, message: SessionRequalificationRequested) -> RuntimeTransitionResult:
    session = _session(state, message.request_id)
    charger = _charger(state, session.charger_id) if session is not None and session.charger_id is not None else None
    valid = (
        session is not None
        and session.phase is RuntimePhase.CONNECTED_CHARGING
        and session.service_status is ServiceStatus.DISRUPTED
        and charger is not None
        and charger.status is ChargerStatus.AVAILABLE
        and session.remaining_energy_kwh > ENERGY_TOLERANCE_KWH
    )
    if not valid:
        return RuntimeTransitionResult(
            False,
            RuntimeFailureCode.INVALID_PHASE if session is not None else RuntimeFailureCode.UNKNOWN_REQUEST,
            state,
        )
    return RuntimeTransitionResult(True, None, _commit(state, message.sequence, message.occurred_minute))


def _session(state: StationRuntimeState, request_id: str) -> RuntimeSession | None:
    return next((item for item in state.sessions if item.request_id == request_id), None)


def _charger(state: StationRuntimeState, charger_id: str) -> Charger | None:
    return next((item for item in state.station.chargers if item.id == charger_id), None)


def _station_with_status(station: Station, charger_id: str, status: ChargerStatus) -> Station:
    chargers = [
        Charger(item.id, item.connector_type, item.max_power_kw, status if item.id == charger_id else item.status)
        for item in station.chargers
    ]
    return Station(station.id, station.site_power_cap_kw, chargers)
