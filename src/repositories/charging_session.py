import uuid
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.db.models.charging_schedule import ChargingSchedule, ChargingScheduleStatus
from src.db.models.charging_session import (
    ChargingSession,
    ChargingSessionStatus,
)
from src.db.models.vehicle import Vehicle
from src.repositories.base import BaseRepository

ACTIVE_SESSION_STATUSES = (
    ChargingSessionStatus.STARTING,
    ChargingSessionStatus.CHARGING,
    ChargingSessionStatus.PAUSED,
    ChargingSessionStatus.CHARGE_FINISHED,
    ChargingSessionStatus.STOPPED,
    ChargingSessionStatus.FAILED,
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

    async def get_active_by_connector(
        self, connector_id: uuid.UUID
    ) -> ChargingSession | None:
        statement = select(ChargingSession).where(
            ChargingSession.connector_id == connector_id,
            ChargingSession.status.in_(ACTIVE_SESSION_STATUSES),
        )
        return await self.session.scalar(statement)

    async def get_by_plug_event(self, event_id: str) -> ChargingSession | None:
        return await self.session.scalar(
            select(ChargingSession).where(ChargingSession.plug_in_event_id == event_id)
        )

    async def get_by_unplug_event(self, event_id: str) -> ChargingSession | None:
        return await self.session.scalar(
            select(ChargingSession).where(ChargingSession.unplug_event_id == event_id)
        )

    async def get_for_update(self, session_id: uuid.UUID) -> ChargingSession | None:
        return await self.session.scalar(
            select(ChargingSession).where(ChargingSession.id == session_id).with_for_update()
        )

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

    async def get_active_by_request(
        self, request_id: uuid.UUID
    ) -> ChargingSession | None:
        return await self.session.scalar(
            select(ChargingSession).where(
                ChargingSession.request_id == request_id,
                ChargingSession.status.in_(ACTIVE_SESSION_STATUSES),
            )
        )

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

    async def list_history_for_user(
        self,
        user_id: uuid.UUID,
        *,
        offset: int = 0,
        limit: int = 100,
    ) -> list[ChargingSession]:
        """List completed physical sessions owned by one resident, newest first."""

        statement = (
            select(ChargingSession)
            .join(Vehicle, Vehicle.id == ChargingSession.vehicle_id)
            .where(
                Vehicle.user_id == user_id,
                ChargingSession.status.in_(
                    (
                        ChargingSessionStatus.UNPLUGGED,
                        ChargingSessionStatus.COMPLETED,
                    )
                ),
            )
            .options(
                selectinload(ChargingSession.charger),
                selectinload(ChargingSession.vehicle),
            )
            .order_by(
                ChargingSession.ended_at.desc().nulls_last(),
                ChargingSession.created_at.desc(),
            )
            .offset(offset)
            .limit(limit)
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

    async def list_charging_for_station(
        self, station_id: uuid.UUID
    ) -> list[ChargingSession]:
        result = await self.session.scalars(
            select(ChargingSession)
            .where(
                ChargingSession.station_id == station_id,
                ChargingSession.status == ChargingSessionStatus.CHARGING,
            )
            .options(selectinload(ChargingSession.vehicle))
            .order_by(ChargingSession.started_at)
        )
        return list(result.all())

    async def list_full_occupied(self) -> list[ChargingSession]:
        result = await self.session.scalars(
            select(ChargingSession)
            .where(
                ChargingSession.status == ChargingSessionStatus.CHARGE_FINISHED,
                ChargingSession.charging_completed_at.is_not(None),
            )
            .options(selectinload(ChargingSession.vehicle))
        )
        return list(result.all())

    async def list_starting_due(self, moment) -> list[ChargingSession]:
        result = await self.session.scalars(
            select(ChargingSession)
            .join(ChargingSchedule, ChargingSchedule.id == ChargingSession.schedule_id)
            .where(
                ChargingSession.status == ChargingSessionStatus.STARTING,
                ChargingSession.plugged_at.is_not(None),
                ChargingSchedule.status == ChargingScheduleStatus.CONFIRMED,
                ChargingSchedule.planned_start_time <= moment,
            )
            .order_by(ChargingSchedule.planned_start_time)
        )
        return list(result.all())
