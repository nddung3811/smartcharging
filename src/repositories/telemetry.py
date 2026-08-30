import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models.charger_telemetry import ChargerTelemetry, TelemetryProcessingStatus
from src.db.models.grid import GridTelemetry
from src.repositories.base import BaseRepository


class ChargerTelemetryRepository(BaseRepository[ChargerTelemetry]):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(ChargerTelemetry, session)

    async def get_latest_for_charger(
        self,
        charger_id: uuid.UUID,
    ) -> ChargerTelemetry | None:
        statement = (
            select(ChargerTelemetry)
            .where(
                ChargerTelemetry.charger_id == charger_id,
                ChargerTelemetry.processing_status.in_(
                    (TelemetryProcessingStatus.APPLIED, TelemetryProcessingStatus.APPLIED_LEGACY)
                ),
            )
            .order_by(ChargerTelemetry.occurred_at.desc(), ChargerTelemetry.id.desc())
            .limit(1)
        )
        return await self.session.scalar(statement)

    async def get_by_source_event(
        self, source: str, source_event_id: str
    ) -> ChargerTelemetry | None:
        return await self.session.scalar(
            select(ChargerTelemetry).where(
                ChargerTelemetry.source == source,
                ChargerTelemetry.source_event_id == source_event_id,
            )
        )

    async def list_for_charger_in_range(
        self,
        charger_id: uuid.UUID,
        start_time: datetime,
        end_time: datetime,
        *,
        limit: int = 1000,
    ) -> list[ChargerTelemetry]:
        statement = (
            select(ChargerTelemetry)
            .where(
                ChargerTelemetry.charger_id == charger_id,
                ChargerTelemetry.occurred_at >= start_time,
                ChargerTelemetry.occurred_at < end_time,
            )
            .order_by(ChargerTelemetry.occurred_at, ChargerTelemetry.received_at, ChargerTelemetry.id)
            .limit(limit)
        )
        result = await self.session.scalars(statement)
        return list(result.all())


class GridTelemetryRepository(BaseRepository[GridTelemetry]):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(GridTelemetry, session)

    async def get_latest(self) -> GridTelemetry | None:
        statement = (
            select(GridTelemetry)
            .order_by(GridTelemetry.measured_at.desc())
            .limit(1)
        )
        return await self.session.scalar(statement)

    async def list_recent_for_station(
        self, station_id: uuid.UUID, *, limit: int = 3
    ) -> list[GridTelemetry]:
        result = await self.session.scalars(
            select(GridTelemetry)
            .where(GridTelemetry.station_id == station_id)
            .order_by(GridTelemetry.measured_at.desc(), GridTelemetry.id.desc())
            .limit(limit)
        )
        return list(result.all())

    async def get_latest_for_station(
        self, station_id: uuid.UUID
    ) -> GridTelemetry | None:
        return await self.session.scalar(
            select(GridTelemetry)
            .where(GridTelemetry.station_id == station_id)
            .order_by(GridTelemetry.measured_at.desc(), GridTelemetry.id.desc())
            .limit(1)
        )

    async def list_in_range(
        self,
        start_time: datetime,
        end_time: datetime,
        *,
        limit: int = 1000,
    ) -> list[GridTelemetry]:
        statement = (
            select(GridTelemetry)
            .where(
                GridTelemetry.measured_at >= start_time,
                GridTelemetry.measured_at < end_time,
            )
            .order_by(GridTelemetry.measured_at)
            .limit(limit)
        )
        result = await self.session.scalars(statement)
        return list(result.all())
