import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models.approval_request import (
    ApprovalActionType,
    ApprovalRequest,
    ApprovalStatus,
)
from src.repositories.base import BaseRepository


class ApprovalRequestRepository(BaseRepository[ApprovalRequest]):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(ApprovalRequest, session)

    async def get_pending_by_id_for_user(
        self,
        approval_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> ApprovalRequest | None:
        statement = select(ApprovalRequest).where(
            ApprovalRequest.id == approval_id,
            ApprovalRequest.user_id == user_id,
            ApprovalRequest.status == ApprovalStatus.PENDING,
        )
        return await self.session.scalar(statement)

    async def list_pending_for_user(
        self,
        user_id: uuid.UUID,
    ) -> list[ApprovalRequest]:
        statement = (
            select(ApprovalRequest)
            .where(
                ApprovalRequest.user_id == user_id,
                ApprovalRequest.status == ApprovalStatus.PENDING,
            )
            .order_by(ApprovalRequest.created_at)
        )
        result = await self.session.scalars(statement)
        return list(result.all())

    async def list_all_pending(self) -> list[ApprovalRequest]:
        result = await self.session.scalars(
            select(ApprovalRequest)
            .where(ApprovalRequest.status == ApprovalStatus.PENDING)
            .order_by(ApprovalRequest.created_at)
        )
        return list(result.all())

    async def list_pending_system_overload_for_station(
        self, station_id: uuid.UUID
    ) -> list[ApprovalRequest]:
        result = await self.session.scalars(
            select(ApprovalRequest).where(
                ApprovalRequest.station_id == station_id,
                ApprovalRequest.action_type == ApprovalActionType.REDUCE_POWER,
                ApprovalRequest.status == ApprovalStatus.PENDING,
                ApprovalRequest.trigger_source == "system",
                ApprovalRequest.trigger_reason == "station_overload",
            )
        )
        return list(result.all())

    async def has_pending_reduce_power_for_session(
        self, session_id: uuid.UUID
    ) -> bool:
        return (
            await self.session.scalar(
                select(ApprovalRequest.id)
                .where(
                    ApprovalRequest.charging_session_id == session_id,
                    ApprovalRequest.action_type == ApprovalActionType.REDUCE_POWER,
                    ApprovalRequest.status == ApprovalStatus.PENDING,
                )
                .limit(1)
            )
            is not None
        )

    async def latest_reduction_for_session(
        self, session_id: uuid.UUID
    ) -> ApprovalRequest | None:
        return await self.session.scalar(
            select(ApprovalRequest)
            .where(
                ApprovalRequest.charging_session_id == session_id,
                ApprovalRequest.action_type == ApprovalActionType.REDUCE_POWER,
                ApprovalRequest.executed_at.is_not(None),
            )
            .order_by(ApprovalRequest.executed_at.desc())
            .limit(1)
        )

    async def expire_pending(self, now: datetime) -> int:
        statement = select(ApprovalRequest).where(
            ApprovalRequest.status == ApprovalStatus.PENDING,
            ApprovalRequest.expires_at.is_not(None),
            ApprovalRequest.expires_at <= now,
        )
        approvals = list((await self.session.scalars(statement)).all())
        for approval in approvals:
            approval.status = ApprovalStatus.EXPIRED
        await self.session.flush()
        return len(approvals)

    async def record_decision(
        self,
        approval: ApprovalRequest,
        *,
        status: ApprovalStatus,
        responded_at: datetime,
        response_note: str | None = None,
    ) -> ApprovalRequest:
        return await self.update(
            approval,
            {
                "status": status,
                "responded_at": responded_at,
                "response_note": response_note,
            },
        )

    async def mark_executed(
        self,
        approval: ApprovalRequest,
        executed_at: datetime,
    ) -> ApprovalRequest:
        return await self.update(approval, {"executed_at": executed_at})
