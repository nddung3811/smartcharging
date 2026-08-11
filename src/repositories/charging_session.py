import uuid
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.db.models.charging_session import (
    ChargingSession,
    ChargingSessionStatus,
)
from src.repositories.base import BaseRepository

ACTIVE_SESSION_STATUSES = (
    ChargingSessionStatus.STARTING,
    ChargingSessionStatus.CHARGING,
    ChargingSessionStatus.PAUSED,
)


class ChargingSessionRepository(BaseRepository[ChargingSession]):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(ChargingSession, session)

    async def get_active_by_charger(
        self,
        charger_id: uuid.UUID,
    ) -> ChargingSession | None:
        statement = select(ChargingSession).where(
            ChargingSession.charger_id == charger_id,
            ChargingSession.status.in_(ACTIVE_SESSION_STATUSES),
        )
        return await self.session.scalar(statement)

    async def get_active_by_vehicle(
        self,
        vehicle_id: uuid.UUID,
    ) -> ChargingSession | None:
        statement = select(ChargingSession).where(
            ChargingSession.vehicle_id == vehicle_id,
            ChargingSession.status.in_(ACTIVE_SESSION_STATUSES),
        )
        return await self.session.scalar(statement)

    async def get_active_by_schedule(
        self, schedule_id: uuid.UUID
    ) -> ChargingSession | None:
        statement = select(ChargingSession).where(
            ChargingSession.schedule_id == schedule_id,
            ChargingSession.status.in_(ACTIVE_SESSION_STATUSES),
        )
        return await self.session.scalar(statement)

    async def list_active(self) -> list[ChargingSession]:
        statement = (
            select(ChargingSession)
            .where(ChargingSession.status.in_(ACTIVE_SESSION_STATUSES))
            .options(
                selectinload(ChargingSession.charger),
                selectinload(ChargingSession.vehicle),
            )
            .order_by(ChargingSession.started_at)
        )
        result = await self.session.scalars(statement)
        return list(result.all())

    async def get_with_telemetry(
        self,
        session_id: uuid.UUID,
    ) -> ChargingSession | None:
        statement = (
            select(ChargingSession)
            .where(ChargingSession.id == session_id)
            .options(selectinload(ChargingSession.telemetry_records))
        )
        return await self.session.scalar(statement)

    async def list_by_statuses(
        self,
        statuses: Sequence[ChargingSessionStatus],
    ) -> list[ChargingSession]:
        statement = select(ChargingSession).where(ChargingSession.status.in_(statuses))
        result = await self.session.scalars(statement)
        return list(result.all())
