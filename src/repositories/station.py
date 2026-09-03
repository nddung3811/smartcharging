import uuid
from decimal import Decimal

from sqlalchemy import case, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.db.models.charger import Charger, ChargerConnector, ConnectorStatus
from src.db.models.station import ChargingStation, StationStatus
from src.repositories.base import BaseRepository
from src.repositories.spatial import haversine_km_expression, radius_bounding_box


class StationRepository(BaseRepository[ChargingStation]):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(ChargingStation, session)

    async def get_by_code(self, code: str) -> ChargingStation | None:
        return await self.session.scalar(
            select(ChargingStation).where(ChargingStation.code == code.strip().upper())
        )

    async def get_design(self, station_id: uuid.UUID) -> ChargingStation | None:
        return await self.session.scalar(
            select(ChargingStation)
            .where(
                ChargingStation.id == station_id,
                ChargingStation.deleted_at.is_(None),
            )
            .options(
                selectinload(ChargingStation.chargers).selectinload(Charger.charger_type),
                selectinload(ChargingStation.chargers).selectinload(Charger.connectors),
            )
        )

    async def list_all_designs(self, active_only: bool = False) -> list[ChargingStation]:
        statement = select(ChargingStation).where(
            ChargingStation.deleted_at.is_(None)
        ).options(
            selectinload(ChargingStation.chargers).selectinload(Charger.charger_type),
            selectinload(ChargingStation.chargers).selectinload(Charger.connectors),
        )
        if active_only:
            statement = statement.where(ChargingStation.status == StationStatus.ACTIVE)
        result = await self.session.scalars(statement.order_by(ChargingStation.name))
        return list(result.unique().all())

    async def spatial_preselect(
        self,
        *,
        latitude: Decimal,
        longitude: Decimal,
        radius_km: Decimal,
        limit: int,
        connector_types: tuple[str, ...] | None = None,
        preferred_station_id: uuid.UUID | None = None,
    ) -> list[tuple[ChargingStation, Decimal]]:
        bbox = radius_bounding_box(latitude, longitude, radius_km)
        distance = haversine_km_expression(
            ChargingStation.latitude,
            ChargingStation.longitude,
            latitude,
            longitude,
        ).label("straight_line_distance_km")
        candidate = (
            select(ChargingStation.id.label("station_id"), distance)
            .join(Charger, Charger.station_id == ChargingStation.id)
            .join(ChargerConnector, ChargerConnector.charger_id == Charger.id)
            .where(
                ChargingStation.deleted_at.is_(None),
                ChargingStation.status.in_((StationStatus.ACTIVE, StationStatus.BUSY)),
                ChargingStation.latitude.between(bbox.min_latitude, bbox.max_latitude),
                ChargingStation.longitude.between(bbox.min_longitude, bbox.max_longitude),
                distance <= radius_km,
            )
            .group_by(
                ChargingStation.id,
                ChargingStation.latitude,
                ChargingStation.longitude,
            )
        )
        if connector_types:
            candidate = candidate.where(ChargerConnector.connector_type.in_(connector_types))
        candidate_order = [distance, ChargingStation.id]
        if preferred_station_id is not None:
            candidate_order.insert(
                0,
                case((ChargingStation.id == preferred_station_id, 0), else_=1),
            )
        candidate_subquery = candidate.order_by(*candidate_order).limit(limit).subquery()
        final_order = [
            candidate_subquery.c.straight_line_distance_km,
            ChargingStation.id,
        ]
        if preferred_station_id is not None:
            final_order.insert(
                0,
                case((ChargingStation.id == preferred_station_id, 0), else_=1),
            )
        result = await self.session.execute(
            select(
                ChargingStation,
                candidate_subquery.c.straight_line_distance_km,
            )
            .join(
                candidate_subquery,
                candidate_subquery.c.station_id == ChargingStation.id,
            )
            .options(
                selectinload(ChargingStation.chargers).selectinload(Charger.charger_type),
                selectinload(ChargingStation.chargers).selectinload(Charger.connectors),
            )
            .order_by(*final_order)
        )
        return [
            (station, Decimal(str(distance_km)))
            for station, distance_km in result.unique().all()
        ]


class ConnectorRepository(BaseRepository[ChargerConnector]):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(ChargerConnector, session)

    async def get_for_update(self, connector_id: uuid.UUID) -> ChargerConnector | None:
        return await self.session.scalar(
            select(ChargerConnector)
            .where(ChargerConnector.id == connector_id)
            .with_for_update()
        )

    async def list_available_for_station(self, station_id: uuid.UUID) -> list[ChargerConnector]:
        result = await self.session.scalars(
            select(ChargerConnector)
            .join(Charger, Charger.id == ChargerConnector.charger_id)
            .where(
                Charger.station_id == station_id,
                Charger.is_enabled.is_(True),
                ChargerConnector.status == ConnectorStatus.AVAILABLE,
            )
        )
        return list(result.all())
