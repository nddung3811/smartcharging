import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models.charging_schedule import (
    ChargingSchedule,
    ChargingScheduleStatus,
)
from src.db.models.schedule_slot import ScheduleSlot
from src.repositories.base import BaseRepository


class ScheduleSlotRepository(BaseRepository[ScheduleSlot]):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(ScheduleSlot, session)

    async def list_by_schedule(self, schedule_id: uuid.UUID) -> list[ScheduleSlot]:
        statement = (
            select(ScheduleSlot)
            .where(ScheduleSlot.schedule_id == schedule_id)
            .order_by(ScheduleSlot.sequence_number)
        )
        result = await self.session.scalars(statement)
        return list(result.all())

    async def list_committed_in_window(
        self,
        start_time: datetime,
        end_time: datetime,
        *,
        exclude_request_id: uuid.UUID | None = None,
        station_id: uuid.UUID | None = None,
        charger_id: uuid.UUID | None = None,
    ) -> list[ScheduleSlot]:
        statement = (
            select(ScheduleSlot)
            .join(ChargingSchedule, ScheduleSlot.schedule_id == ChargingSchedule.id)
            .where(
                ScheduleSlot.start_time < end_time,
                ScheduleSlot.end_time > start_time,
                ChargingSchedule.status.in_(
                    [
                        ChargingScheduleStatus.CONFIRMED,
                        ChargingScheduleStatus.ACTIVE,
                    ]
                ),
            )
            .order_by(ScheduleSlot.start_time)
        )
        if exclude_request_id is not None:
            statement = statement.where(
                ChargingSchedule.request_id != exclude_request_id
            )
        if station_id is not None:
            statement = statement.where(ChargingSchedule.station_id == station_id)
        if charger_id is not None:
            statement = statement.where(ChargingSchedule.charger_id == charger_id)
        result = await self.session.scalars(statement)
        return list(result.all())
