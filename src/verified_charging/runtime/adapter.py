"""Immutable, solver-complete runtime-to-rolling adapter."""

from __future__ import annotations

from dataclasses import dataclass

from src.verified_charging.domain.charging import ChargerStatus, ConnectorType
from src.verified_charging.optimization.contracts import (
    NORMALIZATION_DECIMALS,
    POWER_TOLERANCE_KW,
    ChargingSlice,
)
from src.verified_charging.runtime.models import (
    ReferencePlan,
    RuntimePhase,
    ServiceStatus,
    StationRuntimeState,
)


@dataclass(frozen=True, slots=True)
class RollingCharger:
    charger_id: str
    connector_type: ConnectorType
    max_power_kw: float
    status: ChargerStatus


@dataclass(frozen=True, slots=True)
class RollingStation:
    station_id: str
    site_power_cap_kw: float
    chargers: tuple[RollingCharger, ...]


@dataclass(frozen=True, slots=True)
class RollingProtectedSession:
    request_id: str
    connector_type: ConnectorType
    remaining_energy_kwh: float
    max_power_kw: float
    earliest_start_minute: int
    energy_deadline_minute: int
    phase: RuntimePhase
    locked_charger_id: str | None


@dataclass(frozen=True, slots=True)
class FixedOccupancy:
    charger_id: str
    request_id: str
    phase: RuntimePhase
    service_status: ServiceStatus


@dataclass(frozen=True, slots=True)
class CanonicalSegment:
    start_minute: int
    end_minute: int

    @property
    def duration_minutes(self) -> int:
        return self.end_minute - self.start_minute


@dataclass(frozen=True, slots=True)
class ReferenceAssignment:
    request_id: str
    charger_id: str | None


@dataclass(frozen=True, slots=True)
class ReferenceActivity:
    request_id: str
    segment_start_minute: int
    segment_end_minute: int
    active: bool


@dataclass(frozen=True, slots=True)
class RollingOptimizationView:
    current_minute: int
    horizon_end_minute: int
    slot_minutes: int
    station: RollingStation
    protected_sessions: tuple[RollingProtectedSession, ...]
    fixed_occupancies: tuple[FixedOccupancy, ...]
    canonical_segments: tuple[CanonicalSegment, ...]
    reference_assignments: tuple[ReferenceAssignment, ...]
    reference_activity: tuple[ReferenceActivity, ...]
    retained_reference_slices: tuple[ChargingSlice, ...]


def build_rolling_view(
    state: StationRuntimeState,
    prior_reference: ReferencePlan,
    *,
    requalify_request_id: str | None = None,
) -> RollingOptimizationView:
    """Build a normalized view without retaining mutable runtime objects."""
    state.validate()
    current = state.current_minute
    provisional_deadline = max(
        (item.energy_deadline_minute for item in state.sessions if item.request_id == requalify_request_id),
        default=current,
    )
    horizon = max(state.horizon_end_minute(), provisional_deadline)
    station = RollingStation(
        state.station.id,
        state.station.site_power_cap_kw,
        tuple(
            RollingCharger(item.id, item.connector_type, item.max_power_kw, item.status)
            for item in sorted(state.station.chargers, key=lambda charger: charger.id)
        ),
    )
    protected = tuple(
        sorted(
            (
                RollingProtectedSession(
                    item.request_id,
                    item.connector_type,
                    item.remaining_energy_kwh,
                    item.max_power_kw,
                    max(item.earliest_start_minute, current) if item.phase is RuntimePhase.WAITING else current,
                    item.energy_deadline_minute,
                    item.phase,
                    item.charger_id if item.phase is RuntimePhase.CONNECTED_CHARGING else None,
                )
                for item in state.sessions
                if item.phase is not RuntimePhase.CONNECTED_COMPLETE
                and (item.service_status is ServiceStatus.PROTECTED or item.request_id == requalify_request_id)
                and item.phase is not RuntimePhase.BLOCKED_BY_FAULT
            ),
            key=lambda item: item.request_id,
        )
    )
    occupancies = tuple(
        sorted(
            (
                FixedOccupancy(item.charger_id or "", item.request_id, item.phase, item.service_status)
                for item in state.sessions
                if item.phase
                in (
                    RuntimePhase.CONNECTED_CHARGING,
                    RuntimePhase.CONNECTED_COMPLETE,
                    RuntimePhase.BLOCKED_BY_FAULT,
                )
            ),
            key=lambda item: (item.charger_id, item.request_id),
        )
    )
    retained = _clip_reference(prior_reference.charging_slices, current, horizon)
    points = _breakpoints(state, protected, retained, horizon)
    segments = tuple(CanonicalSegment(start, end) for start, end in zip(points, points[1:]))
    prior_assignment = {item.request_id: item.charger_id for item in prior_reference.assignments}
    waiting_ids = sorted(
        item.request_id
        for item in state.sessions
        if item.phase is RuntimePhase.WAITING and item.service_status is ServiceStatus.PROTECTED
    )
    reference_assignments = tuple(
        ReferenceAssignment(request_id, prior_assignment.get(request_id)) for request_id in waiting_ids
    )
    activity_request_ids = tuple(item.request_id for item in protected)
    reference_activity = tuple(
        ReferenceActivity(
            request_id,
            segment.start_minute,
            segment.end_minute,
            _reference_power(retained, request_id, segment) > POWER_TOLERANCE_KW,
        )
        for request_id in activity_request_ids
        for segment in segments
    )
    return RollingOptimizationView(
        current,
        horizon,
        state.rolling_config.slot_minutes,
        station,
        protected,
        occupancies,
        segments,
        reference_assignments,
        reference_activity,
        retained,
    )


def _clip_reference(slices: tuple[ChargingSlice, ...], current: int, horizon: int) -> tuple[ChargingSlice, ...]:
    retained = [
        ChargingSlice(
            item.request_id,
            item.station_id,
            item.charger_id,
            max(item.start_minute, current),
            min(item.end_minute, horizon),
            round(item.allocated_power_kw, NORMALIZATION_DECIMALS),
        )
        for item in slices
        if item.end_minute > current and item.start_minute < horizon
    ]
    return tuple(
        sorted(
            retained,
            key=lambda item: (
                item.request_id,
                item.charger_id,
                item.start_minute,
                item.end_minute,
            ),
        )
    )


def _breakpoints(
    state: StationRuntimeState,
    protected: tuple[RollingProtectedSession, ...],
    retained: tuple[ChargingSlice, ...],
    horizon: int,
) -> tuple[int, ...]:
    current = state.current_minute
    points = {current, horizon}
    point = current
    while point < horizon:
        points.add(point)
        point += state.rolling_config.slot_minutes
    for session in protected:
        points.update((session.earliest_start_minute, session.energy_deadline_minute))
    for item in retained:
        points.update((item.start_minute, item.end_minute))
    return tuple(sorted(point for point in points if current <= point <= horizon))


def _reference_power(slices: tuple[ChargingSlice, ...], request_id: str, segment: CanonicalSegment) -> float:
    values = [
        item.allocated_power_kw
        for item in slices
        if item.request_id == request_id
        and item.start_minute <= segment.start_minute
        and segment.end_minute <= item.end_minute
    ]
    return round(sum(values), NORMALIZATION_DECIMALS)
