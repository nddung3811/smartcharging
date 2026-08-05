import uuid
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.db.models.charging_request import (
    ChargingRequest,
    ChargingRequestStatus,
)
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
            .options(selectinload(ChargingRequest.vehicle))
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
            .options(selectinload(ChargingRequest.vehicle))
            .order_by(
                ChargingRequest.priority.desc(),
                ChargingRequest.departure_time,
                ChargingRequest.created_at,
            )
        )
        result = await self.session.scalars(statement)
        return list(result.all())

    async def update_status(
        self,
        request: ChargingRequest,
        status: ChargingRequestStatus,
    ) -> ChargingRequest:
        return await self.update(request, {"status": status})
