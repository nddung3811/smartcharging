import uuid
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import case, exists, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.db.models.charging_request import (
    ChargingRequest,
    ChargingRequestStatus,
)
from src.db.models.charging_schedule import ChargingSchedule, ChargingScheduleStatus
from src.db.models.vehicle import Vehicle
from src.repositories.base import BaseRepository


class ChargingRequestRepository(BaseRepository[ChargingRequest]):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(ChargingRequest, session)

    async def get_with_vehicle(
        self,
        request_id: uuid.UUID,
    ) -> ChargingRequest | None:
        statement = (
            select(ChargingRequest)
            .where(ChargingRequest.id == request_id)
            .options(
                selectinload(ChargingRequest.vehicle).selectinload(
                    Vehicle.vehicle_model
                )
            )
        )
        return await self.session.scalar(statement)

    async def get_by_id_for_user(
        self,
        request_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> ChargingRequest | None:
        statement = select(ChargingRequest).where(
            ChargingRequest.id == request_id,
            ChargingRequest.user_id == user_id,
        )
        return await self.session.scalar(statement)

    async def get_by_idempotency_key(
        self,
        user_id: uuid.UUID,
        idempotency_key: str,
    ) -> ChargingRequest | None:
        return await self.session.scalar(
            select(ChargingRequest).where(
                ChargingRequest.user_id == user_id,
                ChargingRequest.idempotency_key == idempotency_key,
            )
        )

    async def list_by_user(
        self,
        user_id: uuid.UUID,
        *,
        statuses: Sequence[ChargingRequestStatus] | None = None,
        offset: int = 0,
        limit: int = 100,
    ) -> list[ChargingRequest]:
        statement = select(ChargingRequest).where(ChargingRequest.user_id == user_id)
        if statuses:
            statement = statement.where(ChargingRequest.status.in_(statuses))
        statement = (
            statement.order_by(ChargingRequest.created_at.desc())
            .options(
                selectinload(ChargingRequest.vehicle).selectinload(
                    Vehicle.vehicle_model
                )
            )
            .offset(offset)
            .limit(limit)
        )
        result = await self.session.scalars(statement)
        return list(result.all())

    async def list_schedulable(self) -> list[ChargingRequest]:
        statement = (
            select(ChargingRequest)
            .where(
                ChargingRequest.status.in_(
                    [
                        ChargingRequestStatus.PENDING,
                        ChargingRequestStatus.WAITING,
                    ]
                )
            )
            .options(
                selectinload(ChargingRequest.vehicle).selectinload(
                    Vehicle.vehicle_model
                )
            )
            .order_by(
                ChargingRequest.priority.desc(),
                ChargingRequest.created_at,
                ChargingRequest.departure_time,
            )
        )
        result = await self.session.scalars(statement)
        return list(result.all())

    async def list_expired_without_live_schedule(
        self,
        moment: datetime,
        *,
        limit: int = 500,
    ) -> list[ChargingRequest]:
        """Return stale queue rows that can no longer produce a valid session."""

        active_schedule_statuses = (
            ChargingScheduleStatus.PROPOSED,
            ChargingScheduleStatus.CONFIRMED,
            ChargingScheduleStatus.ACTIVE,
        )
        result = await self.session.scalars(
            select(ChargingRequest)
            .where(
                ChargingRequest.status.in_(
                    (
                        ChargingRequestStatus.PENDING,
                        ChargingRequestStatus.SCHEDULED,
                        ChargingRequestStatus.WAITING,
                    )
                ),
                ChargingRequest.departure_time <= moment,
                ~exists(
                    select(ChargingSchedule.id).where(
                        ChargingSchedule.request_id == ChargingRequest.id,
                        ChargingSchedule.status.in_(active_schedule_statuses),
                    )
                ),
            )
            .order_by(ChargingRequest.departure_time)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        return list(result.all())

    async def get_current_for_vehicle(self, vehicle_id: uuid.UUID) -> ChargingRequest | None:
        return await self.session.scalar(
            select(ChargingRequest)
            .where(
                ChargingRequest.vehicle_id == vehicle_id,
                ChargingRequest.status.in_(
                    [
                        ChargingRequestStatus.PENDING,
                        ChargingRequestStatus.SCHEDULED,
                        ChargingRequestStatus.WAITING,
                        ChargingRequestStatus.CHARGING,
                    ]
                ),
            )
            .order_by(
                case(
                    (ChargingRequest.status == ChargingRequestStatus.CHARGING, 0),
                    else_=1,
                ),
                ChargingRequest.created_at.desc(),
            )
            .limit(1)
        )

    async def get_blocking_for_new_request(
        self,
        vehicle_id: uuid.UUID,
    ) -> ChargingRequest | None:
        """Return a request that represents a real reservation/session."""

        return await self.session.scalar(
            select(ChargingRequest)
            .where(
                ChargingRequest.vehicle_id == vehicle_id,
                ChargingRequest.status.in_(
                    [
                        ChargingRequestStatus.SCHEDULED,
                        ChargingRequestStatus.WAITING,
                        ChargingRequestStatus.CHARGING,
                    ]
                ),
            )
            .order_by(
                case(
                    (ChargingRequest.status == ChargingRequestStatus.CHARGING, 0),
                    else_=1,
                ),
                ChargingRequest.created_at.desc(),
            )
            .limit(1)
        )

    async def list_pending_for_vehicle(
        self,
        vehicle_id: uuid.UUID,
    ) -> list[ChargingRequest]:
        """Lock unplanned requests so a new request can atomically replace them."""

        result = await self.session.scalars(
            select(ChargingRequest)
            .where(
                ChargingRequest.vehicle_id == vehicle_id,
                ChargingRequest.status == ChargingRequestStatus.PENDING,
            )
            .order_by(ChargingRequest.created_at)
            .with_for_update()
        )
        return list(result.all())

    async def list_unavailable_vehicle_ids_for_new_request(
        self, user_id: uuid.UUID
    ) -> set[uuid.UUID]:
        """Return vehicles that already have a schedule or charging session."""

        result = await self.session.scalars(
            select(ChargingRequest.vehicle_id)
            .where(
                ChargingRequest.user_id == user_id,
                ChargingRequest.status.in_(
                    [
                        ChargingRequestStatus.SCHEDULED,
                        ChargingRequestStatus.WAITING,
                        ChargingRequestStatus.CHARGING,
                    ]
                ),
            )
            .distinct()
        )
        return set(result.all())

    async def update_status(
        self,
        request: ChargingRequest,
        status: ChargingRequestStatus,
    ) -> ChargingRequest:
        return await self.update(request, {"status": status})
