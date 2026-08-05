import uuid
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.db.models.charging_schedule import (
    ChargingSchedule,
    ChargingScheduleStatus,
)
from src.repositories.base import BaseRepository


class ChargingScheduleRepository(BaseRepository[ChargingSchedule]):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(ChargingSchedule, session)

    async def get_with_slots(
        self,
        schedule_id: uuid.UUID,
    ) -> ChargingSchedule | None:
        statement = (
            select(ChargingSchedule)
            .where(ChargingSchedule.id == schedule_id)
            .options(selectinload(ChargingSchedule.slots))
        )
        return await self.session.scalar(statement)

    async def get_latest_for_request(
        self,
        request_id: uuid.UUID,
        *,
        with_slots: bool = False,
    ) -> ChargingSchedule | None:
        statement = (
            select(ChargingSchedule)
            .where(ChargingSchedule.request_id == request_id)
            .order_by(ChargingSchedule.version.desc())
            .limit(1)
        )
        if with_slots:
            statement = statement.options(selectinload(ChargingSchedule.slots))
        return await self.session.scalar(statement)

    async def get_next_version(self, request_id: uuid.UUID) -> int:
        statement = select(func.max(ChargingSchedule.version)).where(
            ChargingSchedule.request_id == request_id
        )
        current_version = await self.session.scalar(statement)
        return int(current_version or 0) + 1

    async def get_by_idempotency_key(
        self,
        request_id: uuid.UUID,
        idempotency_key: str,
        *,
        with_slots: bool = False,
    ) -> ChargingSchedule | None:
        statement = select(ChargingSchedule).where(
            ChargingSchedule.request_id == request_id,
            ChargingSchedule.idempotency_key == idempotency_key,
        )
        if with_slots:
            statement = statement.options(selectinload(ChargingSchedule.slots))
        return await self.session.scalar(statement)

    async def list_overlapping_for_charger(
        self,
        charger_id: uuid.UUID,
        start_time: datetime,
        end_time: datetime,
        *,
        exclude_schedule_id: uuid.UUID | None = None,
        exclude_request_id: uuid.UUID | None = None,
    ) -> list[ChargingSchedule]:
        statement = select(ChargingSchedule).where(
            ChargingSchedule.charger_id == charger_id,
            ChargingSchedule.planned_start_time < end_time,
            ChargingSchedule.planned_end_time > start_time,
            ChargingSchedule.status.in_(
                [
                    ChargingScheduleStatus.CONFIRMED,
                    ChargingScheduleStatus.ACTIVE,
                ]
            ),
        )
        if exclude_schedule_id is not None:
            statement = statement.where(ChargingSchedule.id != exclude_schedule_id)
        if exclude_request_id is not None:
            statement = statement.where(
                ChargingSchedule.request_id != exclude_request_id
            )
        result = await self.session.scalars(
            statement.order_by(ChargingSchedule.planned_start_time)
        )
        return list(result.all())

    async def update_status(
        self,
        schedule: ChargingSchedule,
        status: ChargingScheduleStatus,
    ) -> ChargingSchedule:
        return await self.update(schedule, {"status": status})
