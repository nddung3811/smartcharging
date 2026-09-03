"""Build immutable M4 authoritative state from PostgreSQL and Mapbox evidence."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.core.config import settings
from src.core.connectors import ConnectorContractError, normalize_connector
from src.db.models.charger import Charger as DBCharger
from src.db.models.charger import ChargerConnector as DBChargerConnector
from src.db.models.charger import ChargerStatus as DBChargerStatus
from src.db.models.charger import ConnectorStatus as DBConnectorStatus
from src.db.models.charging_request import ChargingRequest
from src.db.models.charging_schedule import ChargingSchedule, ChargingScheduleStatus
from src.db.models.charging_session import ChargingSession, ChargingSessionStatus
from src.db.models.station import ChargingStation
from src.db.models.vehicle import Vehicle
from src.integrations.connectors import to_verified_connector
from src.integrations.request_capabilities import application_request_capabilities
from src.repositories.station import StationRepository
from src.services.base import utc_now
from src.services.routing import RouteMetric, RoutingService
from src.verified_charging.domain.charging import (
    Charger,
    ChargerStatus,
    ConnectorType,
    Station,
)
from src.verified_charging.network_offers.contracts import NetworkSnapshotInput, StationTravelTime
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
from src.verified_decision_agent.authoritative_state import AuthoritativeNetworkState


class VerifiedStateAdapterError(ValueError):
    """Database or routing state cannot form a verified authoritative snapshot."""

    def __init__(self, message: str, *, detail_code: str | None = None) -> None:
        self.detail_code = detail_code
        super().__init__(message)


@dataclass(frozen=True, slots=True)
class SnapshotBundle:
    state: AuthoritativeNetworkState
    routes: dict[str, RouteMetric]


class SingleSnapshotStateProvider:
    """Synchronous, turn-scoped M4 port over an already loaded immutable snapshot."""

    def __init__(self, state: AuthoritativeNetworkState, expected_origin_id: str) -> None:
        self._state = state
        self._expected_origin_id = expected_origin_id

    def latest_network_state(self, origin_id: str) -> AuthoritativeNetworkState:
        if origin_id != self._expected_origin_id:
            raise VerifiedStateAdapterError("grounded origin does not match the authenticated request")
        return self._state


class PostgreSQLVerifiedStateAdapter:
    """Read current application state and convert it to frozen M3/M4 contracts."""

    def __init__(self, db: AsyncSession, routing: RoutingService | None = None) -> None:
        self._db = db
        self._routing = routing or RoutingService()

    async def load_for_request(self, request: ChargingRequest) -> SnapshotBundle:
        if request.origin_latitude is None or request.origin_longitude is None:
            raise VerifiedStateAdapterError("charging request requires an authenticated origin location")

        requested_capabilities = application_request_capabilities(request)
        requested_connector_types = tuple(item.connector_type.value for item in requested_capabilities)
        station_candidates = await StationRepository(self._db).spatial_preselect(
            latitude=request.origin_latitude,
            longitude=request.origin_longitude,
            radius_km=request.max_search_radius_km,
            limit=settings.routing_candidate_limit,
            connector_types=requested_connector_types,
            preferred_station_id=request.preferred_station_id,
        )
        stations = [station for station, _ in station_candidates]
        if not stations:
            raise VerifiedStateAdapterError("no active charging station is available")

        compatible = [
            station
            for station in stations
            if self._station_has_supported_charger(station, set(requested_connector_types))
        ]
        if not compatible:
            raise VerifiedStateAdapterError(
                "no active station has a connector supported by the verified engine; "
                "supported connectors: type_2, ccs2, chademo; no implicit mapping is applied",
                detail_code="verified_connector_unsupported",
            )

        metrics = await self._routing.matrix(
            (request.origin_latitude, request.origin_longitude),
            [(station.latitude, station.longitude) for station in compatible],
        )
        if len(metrics) != len(compatible):
            raise VerifiedStateAdapterError("Mapbox did not cover every candidate station")
        if any(metric.source != "mapbox_driving" for metric in metrics):
            raise VerifiedStateAdapterError(
                "verified recommendations require available Mapbox road evidence"
            )
        if any(metric.distance_km is None or metric.duration_minutes is None for metric in metrics):
            raise VerifiedStateAdapterError("Mapbox returned incomplete road evidence")

        now = utc_now()
        current_minute = _minute(now)
        sessions = await self._active_sessions()
        scheduled = await self._scheduled_sessions(request.id)
        radius_km = float(request.max_search_radius_km)
        covered = [
            (station, metric)
            for station, metric in zip(compatible, metrics, strict=True)
            if metric.distance_km is not None and float(metric.distance_km) <= radius_km
        ]
        if not covered:
            raise VerifiedStateAdapterError("no verified station is inside the request search radius")
        if request.preferred_station_id is not None and all(
            station.id != request.preferred_station_id for station, _ in covered
        ):
            raise VerifiedStateAdapterError("preferred station is outside the verified search area")

        covered.sort(
            key=lambda item: (
                item[1].duration_minutes
                if item[1].duration_minutes is not None
                else Decimal("Infinity"),
                str(item[0].id),
            )
        )
        preferred = next(
            (
                item
                for item in covered
                if item[0].id == request.preferred_station_id
            ),
            None,
        )
        # Adapt breadth to the remaining decision window. Urgent requests avoid
        # spending their entire budget on alternatives; requests with enough
        # slack evaluate up to the configured candidate breadth. The M3
        # coordinator independently truncates verified results to Top-K, so
        # evaluating five stations does not expose five choices to the user.
        slack_minutes = max(0, _minute(request.departure_time) - current_minute)
        adaptive_limit = _adaptive_candidate_limit(
            slack_minutes,
            settings.verified_candidate_station_limit,
        )
        selected = covered[:adaptive_limit]
        if preferred is not None and preferred not in selected:
            selected = [preferred, *selected[: adaptive_limit - 1]]
        covered = selected

        planning_horizon = max(24 * 60, _minute(request.departure_time) - current_minute + 15)
        runtime_states = tuple(
            self._station_state(
                station, sessions, scheduled, current_minute, planning_horizon
            )
            for station, _ in covered
        )
        travel_times = tuple(
            StationTravelTime(
                str(station.id),
                max(1, math.ceil(float(metric.duration_minutes))),
            )
            for station, metric in covered
            if metric.duration_minutes is not None
        )
        state = AuthoritativeNetworkState(NetworkSnapshotInput(current_minute, runtime_states), travel_times)
        return SnapshotBundle(
            state,
            {str(station.id): metric for station, metric in covered},
        )

    async def _active_sessions(self) -> list[ChargingSession]:
        result = await self._db.scalars(
            select(ChargingSession)
            .where(
                ChargingSession.status.in_(
                    (
                        ChargingSessionStatus.CHARGING,
                        ChargingSessionStatus.PAUSED,
                        ChargingSessionStatus.CHARGE_FINISHED,
                        ChargingSessionStatus.FAILED,
                    )
                )
            )
            .options(
                selectinload(ChargingSession.charger).selectinload(DBCharger.connectors),
                selectinload(ChargingSession.charging_request)
                .selectinload(ChargingRequest.vehicle)
                .selectinload(Vehicle.vehicle_model),
            )
        )
        return list(result.unique().all())

    async def _scheduled_sessions(
        self, excluded_request_id: object
    ) -> list[ChargingSchedule]:
        result = await self._db.scalars(
            select(ChargingSchedule)
            .where(
                ChargingSchedule.status == ChargingScheduleStatus.CONFIRMED,
                ChargingSchedule.request_id != excluded_request_id,
            )
            .options(
                selectinload(ChargingSchedule.charging_request)
                .selectinload(ChargingRequest.vehicle)
                .selectinload(Vehicle.vehicle_model)
            )
        )
        return list(result.unique().all())

    def _station_state(
        self,
        station: ChargingStation,
        sessions: list[ChargingSession],
        scheduled: list[ChargingSchedule],
        current_minute: int,
        planning_horizon: int,
    ) -> StationRuntimeState:
        chargers = [
            self._connector_charger(charger, connector)
            for charger in station.chargers
            for connector in charger.connectors
            if _connector(connector.connector_type) is not None
        ]
        runtime_sessions = tuple(
            runtime
            for session in sessions
            if session.station_id == station.id
            for runtime in [self._runtime_session(session, current_minute)]
            if runtime is not None
        )
        waiting_sessions = tuple(
            self._runtime_schedule(item, station, current_minute)
            for item in scheduled
            if item.station_id == station.id
            and item.planned_end_time > utc_now()
            and all(session.request_id != item.request_id for session in sessions)
        )
        updated_sequence = max(
            [
                int(station.updated_at.timestamp()),
                *(int(item.updated_at.timestamp()) for item in station.chargers),
                *(int(connector.updated_at.timestamp()) for item in station.chargers for connector in item.connectors),
            ]
        )
        state = StationRuntimeState(
            current_minute=current_minute,
            station=Station(str(station.id), float(station.grid_power_limit_kw), chargers),
            sessions=(*runtime_sessions, *waiting_sessions),
            reference_plan=ReferencePlan.empty(),
            reference_plan_source=PlanSource.NONE,
            reference_guarantee_status=GuaranteeStatus.NONE,
            termination_outcomes=(),
            last_event_sequence=updated_sequence,
            rolling_config=RollingOptimizationConfig(15, planning_horizon),
        )
        state.validate()
        return state

    @staticmethod
    def _station_has_supported_charger(
        station: ChargingStation,
        requested_connector_types: set[str] | None = None,
    ) -> bool:
        return any(
            _connector(connector.connector_type) is not None
            and (
                requested_connector_types is None
                or normalize_connector(connector.connector_type).value
                in requested_connector_types
            )
            for charger in station.chargers
            for connector in charger.connectors
        )

    @staticmethod
    def _connector_charger(charger: DBCharger, physical: DBChargerConnector) -> Charger:
        try:
            connector_type = to_verified_connector(physical.connector_type)
        except ConnectorContractError as exc:
            raise VerifiedStateAdapterError(
                str(exc),
                detail_code=exc.reason_code,
            ) from exc
        available = (
            charger.is_enabled
            and charger.status
            not in {
                DBChargerStatus.FAULTED,
                DBChargerStatus.OFFLINE,
                DBChargerStatus.MAINTENANCE,
            }
            and physical.status not in {DBConnectorStatus.UNAVAILABLE, DBConnectorStatus.FAULTED}
        )
        return Charger(
            str(physical.id),
            connector_type,
            float(min(charger.max_power_kw, physical.max_power_kw)),
            ChargerStatus.AVAILABLE if available else ChargerStatus.FAULTED,
        )

    @staticmethod
    def _runtime_session(session: ChargingSession, current_minute: int) -> RuntimeSession | None:
        request = session.charging_request
        if request is None or session.charger is None:
            return None
        physical = next(
            (item for item in session.charger.connectors if item.id == session.connector_id),
            None,
        )
        if physical is None:
            return None
        connector = _connector(physical.connector_type)
        if connector is None:
            return None
        current_soc = session.current_soc if session.current_soc is not None else session.start_soc
        if current_soc is None:
            return None
        capacity = request.vehicle.battery_capacity_kwh
        efficiency = request.vehicle.charging_efficiency
        remaining = max(
            Decimal("0"),
            capacity * (session.target_soc - current_soc) / Decimal("100") / efficiency,
        )
        phase = (
            RuntimePhase.CONNECTED_COMPLETE
            if session.status is ChargingSessionStatus.CHARGE_FINISHED or remaining <= 0
            else RuntimePhase.BLOCKED_BY_FAULT
            if session.status is ChargingSessionStatus.FAILED
            and session.charger is not None
            and session.charger.status is DBChargerStatus.FAULTED
            else RuntimePhase.CONNECTED_CHARGING
        )
        deadline = max(current_minute + 1, _minute(request.departure_time))
        return RuntimeSession(
            request_id=str(request.id),
            station_id=str(session.station_id),
            connector_type=connector,
            earliest_start_minute=current_minute,
            energy_deadline_minute=deadline,
            expected_departure_minute=deadline,
            remaining_energy_kwh=float(remaining),
            max_power_kw=float(
                min(
                    _request_capability_power(request, physical.connector_type),
                    physical.max_power_kw,
                )
            ),
            phase=phase,
            service_status=(
                ServiceStatus.DISRUPTED if phase is RuntimePhase.BLOCKED_BY_FAULT else ServiceStatus.PROTECTED
            ),
            charger_id=str(session.connector_id),
        )

    @staticmethod
    def _runtime_schedule(
        schedule: ChargingSchedule,
        station: ChargingStation,
        current_minute: int,
    ) -> RuntimeSession:
        request = schedule.charging_request
        physical = next(
            (
                connector
                for charger in station.chargers
                for connector in charger.connectors
                if connector.id == schedule.connector_id
            ),
            None,
        )
        connector = _connector(physical.connector_type if physical is not None else None)
        if connector is None or physical is None or request.required_energy_kwh is None:
            raise VerifiedStateAdapterError(
                "confirmed schedule uses an unsupported connector"
            )
        deadline = max(current_minute + 1, _minute(request.departure_time))
        return RuntimeSession(
            request_id=str(request.id),
            station_id=str(schedule.station_id),
            connector_type=connector,
            earliest_start_minute=max(
                current_minute, _minute(schedule.planned_start_time)
            ),
            energy_deadline_minute=deadline,
            expected_departure_minute=deadline,
            remaining_energy_kwh=float(request.required_energy_kwh),
            max_power_kw=float(
                min(
                    _request_capability_power(request, physical.connector_type),
                    physical.max_power_kw,
                )
            ),
            phase=RuntimePhase.WAITING,
            service_status=ServiceStatus.PROTECTED,
            charger_id=None,
        )


def _connector(value: object | None) -> ConnectorType | None:
    if value is None:
        return None
    try:
        return to_verified_connector(value)
    except ConnectorContractError:
        return None


def _request_capability_power(
    request: ChargingRequest,
    connector_type: object,
) -> Decimal:
    canonical = str(getattr(connector_type, "value", connector_type))
    for capability in application_request_capabilities(request):
        if capability.connector_type.value == canonical:
            return capability.max_power_kw
    raise VerifiedStateAdapterError(
        f"request capability snapshot does not support connector '{canonical}'",
        detail_code="verified_connector_unsupported",
    )


def _minute(value: datetime) -> int:
    return int(value.timestamp() // 60)


def _adaptive_candidate_limit(
    slack_minutes: int,
    configured_limit: int,
) -> int:
    maximum = max(1, configured_limit)
    if slack_minutes <= 15:
        return 1
    if slack_minutes <= 45:
        return min(2, maximum)
    return maximum
