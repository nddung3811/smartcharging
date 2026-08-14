import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.db.models.charger import Charger, ChargerConnector, ConnectorStatus
from src.db.models.station import ChargingStation, StationStatus
from src.repositories.base import BaseRepository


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
