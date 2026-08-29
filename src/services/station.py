import uuid
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.connectors import ConnectorContractError, normalize_connector
from src.db.models.charger import Charger, ChargerConnector, ChargerStatus, ConnectorStatus
from src.db.models.charging_request import ChargingRequestStatus
from src.db.models.charging_schedule import ChargingSchedule, ChargingScheduleStatus
from src.db.models.charging_session import ChargingSession, ChargingSessionStatus
from src.db.models.pricing import DEFAULT_IDLE_FEE_TIERS, PricingPolicy
from src.db.models.station import ChargingStation, StationStatus
from src.repositories.catalog import ChargerTypeRepository
from src.repositories.charging_request import ChargingRequestRepository
from src.repositories.station import StationRepository
from src.schemas.station import StationProvisionCreate, StationUpdate
from src.services.base import BusinessRuleError, ConflictError, ResourceNotFoundError, transaction, utc_now
from src.services.routing import RoutingService


class StationService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.stations = StationRepository(session)
        self.charger_types = ChargerTypeRepository(session)

    async def provision(self, payload: StationProvisionCreate) -> ChargingStation:
        async with transaction(self.session):
            if payload.idempotency_key:
                replay = await self.session.scalar(
                    select(ChargingStation).where(
                        ChargingStation.provisioning_key == payload.idempotency_key
                    )
                )
                if replay:
                    loaded = await self.stations.get_design(replay.id)
                    return loaded or replay
            code = payload.code.strip().upper()
            if await self.stations.get_by_code(code):
                raise ConflictError("Station code already exists")
            mixes = [item for item in payload.charger_mix if item.quantity > 0]
            if not mixes:
                raise BusinessRuleError(
                    "At least one charger is required",
                    detail_code="station_charger_required",
                )
            resolved_mixes = []
            for mix in mixes:
                charger_type = await self.charger_types.get_published(mix.charger_type_id)
                if charger_type is None:
                    raise ResourceNotFoundError("Published charger type not found")
                try:
                    connector_type = normalize_connector(charger_type.connector_type)
                except ConnectorContractError as exc:
                    raise BusinessRuleError(
                        str(exc),
                        detail_code=exc.reason_code,
                    ) from exc
                resolved_mixes.append((mix, charger_type, connector_type))
            station_values = payload.model_dump(
                exclude={"charger_mix", "idempotency_key"}
            )
            station_values.update(code=code, provisioning_key=payload.idempotency_key)
            station = await self.stations.create(station_values)
            sequence = 1
            for mix, charger_type, connector_type in resolved_mixes:
                for _ in range(mix.quantity):
                    charger = Charger(
                        station_id=station.id,
                        charger_type_id=charger_type.id,
                        code=f"{code}-{charger_type.code}-{sequence:03d}",
                        name=f"{charger_type.display_name} #{sequence}",
                        status=ChargerStatus.AVAILABLE,
                        connector_type=connector_type,
                        # Catalog power is per connector. The parent charger
                        # stores the aggregate ceiling used by allocation and
                        # telemetry across all of its independent ports.
                        max_power_kw=(
                            charger_type.connector_max_power_kw
                            * charger_type.connector_count
                        ),
                        current_power_kw=Decimal("0"),
                        is_enabled=True,
                    )
                    self.session.add(charger)
                    await self.session.flush()
                    for connector_no in range(1, charger_type.connector_count + 1):
                        self.session.add(
                            ChargerConnector(
                                charger_id=charger.id,
                                connector_number=connector_no,
                                connector_type=connector_type,
                                max_power_kw=charger_type.connector_max_power_kw,
                                status=ConnectorStatus.AVAILABLE,
                            )
                        )
                    sequence += 1
            self.session.add(
                PricingPolicy(
                    station_id=station.id,
                    name="VinFast standard charging",
                    version=1,
                    energy_rate_vnd_per_kwh=Decimal("3858"),
                    idle_fee_tiers=DEFAULT_IDLE_FEE_TIERS,
                    effective_from=utc_now(),
                )
            )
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
                raise ConflictError(
                    "Station still has a connected vehicle; unplug or force-release it first"
                )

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
                    simulator_session.unplug_event_id = (
                        f"station-delete:{station.id}:{simulator_session.id}"
                    )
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
        return [
            (station, distance, route)
            for (station, distance), route in zip(candidates, routes, strict=True)
        ]
