"""Immutable M3.2 runtime and reference contracts."""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import StrEnum

from src.verified_charging.domain.charging import ChargerStatus, ConnectorType, Station
from src.verified_charging.optimization.contracts import (
    ENERGY_TOLERANCE_KWH,
    ChargingSlice,
    SessionAssignment,
)


class RuntimePhase(StrEnum):
    WAITING = "WAITING"
    CONNECTED_CHARGING = "CONNECTED_CHARGING"
    CONNECTED_COMPLETE = "CONNECTED_COMPLETE"
    BLOCKED_BY_FAULT = "BLOCKED_BY_FAULT"


class ServiceStatus(StrEnum):
    PROTECTED = "PROTECTED"
    DISRUPTED = "DISRUPTED"


class PlanSource(StrEnum):
    OPTIMIZED = "OPTIMIZED"
    RETAINED_REFERENCE = "RETAINED_REFERENCE"
    NONE = "NONE"


class GuaranteeStatus(StrEnum):
    FULL = "FULL"
    DEGRADED = "DEGRADED"
    NONE = "NONE"


class RuntimeFailureCode(StrEnum):
    STALE_SEQUENCE = "STALE_SEQUENCE"
    SEQUENCE_GAP = "SEQUENCE_GAP"
    NON_MONOTONIC_TIME = "NON_MONOTONIC_TIME"
    OBSERVATION_MISMATCH = "OBSERVATION_MISMATCH"
    UNKNOWN_REQUEST = "UNKNOWN_REQUEST"
    DUPLICATE_REQUEST = "DUPLICATE_REQUEST"
    UNKNOWN_CHARGER = "UNKNOWN_CHARGER"
    STATION_MISMATCH = "STATION_MISMATCH"
    INVALID_PHASE = "INVALID_PHASE"
    INVALID_CHARGER_STATUS = "INVALID_CHARGER_STATUS"
    CHARGER_OCCUPIED = "CHARGER_OCCUPIED"
    CHARGER_UNAVAILABLE = "CHARGER_UNAVAILABLE"
    CONNECTOR_MISMATCH = "CONNECTOR_MISMATCH"
    WRONG_SOURCE_CHARGER = "WRONG_SOURCE_CHARGER"
    INVALID_SESSION_DATA = "INVALID_SESSION_DATA"


@dataclass(frozen=True, slots=True)
class RollingOptimizationConfig:
    slot_minutes: int
    planning_horizon_minutes: int

    def __post_init__(self) -> None:
        if (
            isinstance(self.slot_minutes, bool)
            or not isinstance(self.slot_minutes, int)
            or self.slot_minutes not in (5, 10, 15)
            or isinstance(self.planning_horizon_minutes, bool)
            or not isinstance(self.planning_horizon_minutes, int)
            or self.planning_horizon_minutes <= 0
        ):
            raise ValueError("invalid rolling optimization config")


@dataclass(frozen=True, slots=True)
class RuntimeSession:
    request_id: str
    station_id: str
    connector_type: ConnectorType
    earliest_start_minute: int
    energy_deadline_minute: int
    expected_departure_minute: int | None
    remaining_energy_kwh: float
    max_power_kw: float
    phase: RuntimePhase
    service_status: ServiceStatus
    charger_id: str | None


@dataclass(frozen=True, slots=True)
class RuntimeObservation:
    observed_minute: int
    remaining_energy_kwh_by_request: dict[str, float]


@dataclass(frozen=True, slots=True)
class ReferencePlan:
    """Authoritative future assignment and electrical schedule snapshot."""

    assignments: tuple[SessionAssignment, ...] = ()
    charging_slices: tuple[ChargingSlice, ...] = ()

    @classmethod
    def empty(cls) -> ReferencePlan:
        return cls()


@dataclass(frozen=True, slots=True)
class StationRuntimeState:
    current_minute: int
    station: Station
    sessions: tuple[RuntimeSession, ...]
    reference_plan: ReferencePlan
    reference_plan_source: PlanSource
    reference_guarantee_status: GuaranteeStatus
    termination_outcomes: tuple[object, ...]
    last_event_sequence: int
    rolling_config: RollingOptimizationConfig

    def horizon_end_minute(self) -> int:
        protected_deadlines = [
            session.energy_deadline_minute
            for session in self.sessions
            if session.service_status is ServiceStatus.PROTECTED
            and session.phase is not RuntimePhase.CONNECTED_COMPLETE
        ]
        return max([self.current_minute + self.rolling_config.planning_horizon_minutes, *protected_deadlines])

    def validate(self) -> None:
        if (
            isinstance(self.current_minute, bool)
            or not isinstance(self.current_minute, int)
            or self.current_minute < 0
            or isinstance(self.last_event_sequence, bool)
            or not isinstance(self.last_event_sequence, int)
            or self.last_event_sequence < 0
        ):
            raise ValueError("runtime current_minute must not be negative")
        chargers = {charger.id: charger for charger in self.station.chargers}
        request_ids = [session.request_id for session in self.sessions]
        if len(request_ids) != len(set(request_ids)):
            raise ValueError("runtime request_ids must be unique")
        occupied: set[str] = set()
        for session in self.sessions:
            if (
                session.station_id != self.station.id
                or isinstance(session.max_power_kw, bool)
                or isinstance(session.remaining_energy_kwh, bool)
                or not isinstance(session.max_power_kw, int | float)
                or not isinstance(session.remaining_energy_kwh, int | float)
                or not math.isfinite(session.max_power_kw)
                or not math.isfinite(session.remaining_energy_kwh)
                or session.max_power_kw <= 0
                or session.remaining_energy_kwh < 0
                or not _valid_runtime_minute(session.earliest_start_minute)
                or not _valid_runtime_minute(session.energy_deadline_minute)
                or (
                    session.expected_departure_minute is not None
                    and not _valid_runtime_minute(session.expected_departure_minute)
                )
                or (
                    session.expected_departure_minute is not None
                    and session.expected_departure_minute < session.energy_deadline_minute
                )
            ):
                raise ValueError("invalid runtime session data")
            charger = chargers.get(session.charger_id or "")
            if session.phase is RuntimePhase.WAITING:
                if (
                    session.service_status is not ServiceStatus.PROTECTED
                    or session.charger_id is not None
                    or session.remaining_energy_kwh <= ENERGY_TOLERANCE_KWH
                    or session.energy_deadline_minute <= session.earliest_start_minute
                ):
                    raise ValueError("invalid waiting runtime session")
                continue
            if charger is None or charger.connector_type is not session.connector_type:
                raise ValueError("invalid connected runtime charger")
            if session.charger_id in occupied:
                raise ValueError("duplicate physical occupancy")
            occupied.add(session.charger_id or "")
            if session.phase is RuntimePhase.CONNECTED_CHARGING:
                if charger.status is ChargerStatus.FAULTED or session.remaining_energy_kwh <= ENERGY_TOLERANCE_KWH:
                    raise ValueError("invalid connected charging runtime session")
            elif session.phase is RuntimePhase.CONNECTED_COMPLETE:
                if session.remaining_energy_kwh > ENERGY_TOLERANCE_KWH:
                    raise ValueError("invalid connected complete runtime session")
            elif session.phase is RuntimePhase.BLOCKED_BY_FAULT:
                if (
                    session.service_status is not ServiceStatus.DISRUPTED
                    or charger.status is not ChargerStatus.FAULTED
                    or session.remaining_energy_kwh <= ENERGY_TOLERANCE_KWH
                ):
                    raise ValueError("invalid blocked runtime session")


def _valid_runtime_minute(value: object) -> bool:
    return not isinstance(value, bool) and isinstance(value, int) and value >= 0
