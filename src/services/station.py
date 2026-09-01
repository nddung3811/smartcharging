import uuid
from decimal import Decimal

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.db.models.charger import Charger, ChargerConnector, ChargerStatus, ConnectorStatus
from src.db.models.charging_request import ChargingRequestStatus
from src.db.models.charging_schedule import ChargingSchedule, ChargingScheduleStatus
from src.db.models.charging_session import ChargingSession, ChargingSessionStatus
from src.db.models.pricing import PricingPolicy
from src.db.models.station import ChargingStation, StationStatus
from src.db.models.station_discovery import StationDiscoveryRecord
from src.repositories.catalog import ChargerTypeRepository
from src.repositories.charging_request import ChargingRequestRepository
from src.repositories.station import StationRepository
from src.schemas.station import StationProvisionCreate, StationUpdate
from src.services.base import BusinessRuleError, ConflictError, ResourceNotFoundError, transaction, utc_now
from src.services.routing import RoutingService
from src.services.station_provisioning import (
    canonical_station_code,
    equipment_rows,
    pricing_policy_values,
    resolve_station_charger_mix,
    station_values,
)


class StationService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.stations = StationRepository(session)
        self.charger_types = ChargerTypeRepository(session)

    async def provision(self, payload: StationProvisionCreate) -> ChargingStation:
        async with transaction(self.session):
            if payload.idempotency_key:
                replay = await self.session.scalar(
                    select(ChargingStation).where(ChargingStation.provisioning_key == payload.idempotency_key)
                )
                if replay:
                    loaded = await self.stations.get_design(replay.id)
                    return loaded or replay
            code = canonical_station_code(payload.code)
            if await self.stations.get_by_code(code):
                raise ConflictError("Station code already exists")
            templates = {}
            for mix in payload.charger_mix:
                if mix.quantity <= 0:
                    continue
                charger_type = await self.charger_types.get_published(mix.charger_type_id)
                if charger_type is not None:
                    templates[mix.charger_type_id] = charger_type
            resolved_mixes = resolve_station_charger_mix(payload.charger_mix, templates)
            station = await self.stations.create(station_values(payload))
            rows = equipment_rows(station.id, code, resolved_mixes)
            self.session.add_all(Charger(**values) for values in rows.chargers)
            self.session.add_all(ChargerConnector(**values) for values in rows.connectors)
            self.session.add(PricingPolicy(**pricing_policy_values(station.id, utc_now())))
            await self.session.flush()
            loaded = await self.stations.get_design(station.id)
            if loaded is None:
                raise ResourceNotFoundError("Provisioned station not found")
            return loaded

    async def list_stations(self, active_only: bool = False) -> list[ChargingStation]:
        return await self.stations.list_all_designs(active_only=active_only)

    async def get(self, station_id: uuid.UUID) -> ChargingStation:
        station = await self.stations.get_design(station_id)
        if station is None:
            raise ResourceNotFoundError("Station not found")
        return station

    async def update(self, station_id: uuid.UUID, payload: StationUpdate) -> ChargingStation:
        async with transaction(self.session):
            station = await self.stations.get_design(station_id)
            if station is None:
                raise ResourceNotFoundError("Station not found")
            values = payload.model_dump(exclude_unset=True)
            limit = values.get("grid_power_limit_kw", station.grid_power_limit_kw)
            reserved = values.get("reserved_power_kw", station.reserved_power_kw)
            if reserved >= limit:
                raise BusinessRuleError("Reserved power must be below grid limit")
            await self.stations.update(station, values)
            return await self.get(station_id)

    async def delete(self, station_id: uuid.UUID) -> None:
        """Decommission a station while preserving billing and audit history."""

        async with transaction(self.session):
            station = await self.stations.get_design(station_id)
            if station is None:
                raise ResourceNotFoundError("Station not found")
            physically_connected = await self.session.scalar(
                select(ChargingSession.id)
                .where(
                    ChargingSession.station_id == station_id,
                    ChargingSession.status.in_(
                        [
                            ChargingSessionStatus.STARTING,
                            ChargingSessionStatus.CHARGING,
                            ChargingSessionStatus.PAUSED,
                            ChargingSessionStatus.CHARGE_FINISHED,
                            ChargingSessionStatus.STOPPED,
                            ChargingSessionStatus.FAILED,
                        ]
                    ),
                    ChargingSession.plugged_at.is_not(None),
                    ChargingSession.unplugged_at.is_(None),
                )
                .limit(1)
            )
            if physically_connected is not None:
                raise ConflictError("Station still has a connected vehicle; unplug or force-release it first")

            schedules = list(
                (
                    await self.session.scalars(
                        select(ChargingSchedule).where(
                            ChargingSchedule.station_id == station_id,
                            ChargingSchedule.status.in_(
                                [
                                    ChargingScheduleStatus.PROPOSED,
                                    ChargingScheduleStatus.CONFIRMED,
                                    ChargingScheduleStatus.ACTIVE,
                                ]
                            ),
                        )
                    )
                ).all()
            )
            requests = ChargingRequestRepository(self.session)
            deleted_at = utc_now()
            for schedule in schedules:
                schedule.status = ChargingScheduleStatus.CANCELLED
                simulator_session = await self.session.scalar(
                    select(ChargingSession).where(
                        ChargingSession.schedule_id == schedule.id,
                        ChargingSession.status == ChargingSessionStatus.STARTING,
                        ChargingSession.plugged_at.is_(None),
                    )
                )
                if simulator_session is not None:
                    simulator_session.status = ChargingSessionStatus.UNPLUGGED
                    simulator_session.ended_at = deleted_at
                    simulator_session.unplugged_at = deleted_at
                    simulator_session.unplug_event_id = f"station-delete:{station.id}:{simulator_session.id}"
                request = await requests.get_by_id(schedule.request_id)
                if request and request.status not in {
                    ChargingRequestStatus.COMPLETED,
                    ChargingRequestStatus.CANCELLED,
                    ChargingRequestStatus.INFEASIBLE,
                }:
                    request.status = ChargingRequestStatus.WAITING

            for charger in station.chargers:
                charger.is_enabled = False
                charger.status = ChargerStatus.OFFLINE
                charger.current_power_kw = Decimal("0")
                for connector in charger.connectors:
                    connector.status = ConnectorStatus.UNAVAILABLE
                    connector.current_power_kw = Decimal("0")
            station.status = StationStatus.INACTIVE
            station.deleted_at = deleted_at
            await self.session.execute(
                delete(StationDiscoveryRecord).where(
                    StationDiscoveryRecord.operational_station_id == station_id
                )
            )
            await self.session.flush()

    async def nearby(
        self,
        latitude: Decimal,
        longitude: Decimal,
        radius_km: Decimal,
        *,
        limit: int | None = None,
    ) -> list[tuple[ChargingStation, Decimal, object]]:
        candidates = await self.stations.spatial_preselect(
            latitude=latitude,
            longitude=longitude,
            radius_km=radius_km,
            limit=limit or settings.routing_candidate_limit,
        )
        routes = await RoutingService().matrix(
            (latitude, longitude), [(item[0].latitude, item[0].longitude) for item in candidates]
        )
        return [(station, distance, route) for (station, distance), route in zip(candidates, routes, strict=True)]
