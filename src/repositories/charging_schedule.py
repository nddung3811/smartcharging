import uuid
from collections.abc import Mapping
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import case, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.db.models.charging_request import ChargingRequest, ChargingRequestStatus
from src.db.models.charging_schedule import (
    VERIFIED_OPTIMIZATION_METHOD,
    ChargingSchedule,
    ChargingScheduleStatus,
)
from src.db.models.charging_session import ChargingSession, ChargingSessionStatus
from src.repositories.base import BaseRepository


class ChargingScheduleRepository(BaseRepository[ChargingSchedule]):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(ChargingSchedule, session)

    async def create(self, values: Mapping[str, Any]) -> ChargingSchedule:
        """Persist only a confirmed schedule carrying verified M3 provenance."""

        reason = values.get("optimization_reason")
        has_provenance = isinstance(reason, dict) and all(
            reason.get(key) for key in ("offer_id", "allocation_fingerprint", "solver")
        )
        if (
            values.get("status") != ChargingScheduleStatus.CONFIRMED
            or values.get("optimization_method") != VERIFIED_OPTIMIZATION_METHOD
            or not has_provenance
            or values.get("arrival_due_at") is None
            or values.get("hold_until") is None
        ):
            raise ValueError(
                "Charging schedules must be confirmed, carry verified M3 provenance, "
                "and snapshot their hold window"
            )
        return await super().create(values)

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

    async def get_for_update(
        self,
        schedule_id: uuid.UUID,
    ) -> ChargingSchedule | None:
        return await self.session.scalar(
            select(ChargingSchedule)
            .where(ChargingSchedule.id == schedule_id)
            .with_for_update()
        )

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

    async def get_current_for_user(
        self,
        user_id: uuid.UUID,
        *,
        with_slots: bool = False,
    ) -> ChargingSchedule | None:
        """Return the user's newest non-terminal schedule without trusting an ID."""

        statement = (
            select(ChargingSchedule)
            .join(
                ChargingRequest,
                ChargingRequest.id == ChargingSchedule.request_id,
            )
            .where(
                ChargingRequest.user_id == user_id,
                ChargingRequest.status.not_in(
                    [
                        ChargingRequestStatus.COMPLETED,
                        ChargingRequestStatus.CANCELLED,
                        ChargingRequestStatus.INFEASIBLE,
                    ]
                ),
                ChargingSchedule.status.not_in(
                    [
                        ChargingScheduleStatus.CANCELLED,
                        ChargingScheduleStatus.SUPERSEDED,
                    ]
                ),
            )
            .order_by(
                case(
                    (ChargingSchedule.status == ChargingScheduleStatus.ACTIVE, 0),
                    (ChargingSchedule.status == ChargingScheduleStatus.CONFIRMED, 1),
                    else_=2,
                ),
                ChargingSchedule.created_at.desc(),
                ChargingSchedule.version.desc(),
            )
            .limit(1)
        )
        if with_slots:
            statement = statement.options(selectinload(ChargingSchedule.slots))
        return await self.session.scalar(statement)

    async def list_current_for_user(
        self,
        user_id: uuid.UUID,
        moment: datetime,
        *,
        limit: int = 100,
    ) -> list[ChargingSchedule]:
        """Return every active or future non-terminal schedule owned by a user."""

        statement = (
            select(ChargingSchedule)
            .join(ChargingRequest, ChargingRequest.id == ChargingSchedule.request_id)
            .where(
                ChargingRequest.user_id == user_id,
                ChargingSchedule.status.in_(
                    [
                        ChargingScheduleStatus.PROPOSED,
                        ChargingScheduleStatus.CONFIRMED,
                        ChargingScheduleStatus.ACTIVE,
                    ]
                ),
                or_(
                    ChargingSchedule.planned_end_time > moment,
                    exists(
                        select(1).where(
                            ChargingSession.schedule_id == ChargingSchedule.id,
                            ChargingSession.status.in_(
                                [
                                    ChargingSessionStatus.STARTING,
                                    ChargingSessionStatus.CHARGING,
                                    ChargingSessionStatus.PAUSED,
                                    ChargingSessionStatus.CHARGE_FINISHED,
                                    ChargingSessionStatus.STOPPED,
                                    ChargingSessionStatus.FAILED,
                                ]
                            ),
                        )
                    ),
                ),
            )
            .options(selectinload(ChargingSchedule.slots))
            .order_by(
                case(
                    (ChargingSchedule.status == ChargingScheduleStatus.ACTIVE, 0),
                    (ChargingSchedule.status == ChargingScheduleStatus.CONFIRMED, 1),
                    else_=2,
                ),
                ChargingSchedule.planned_start_time,
                ChargingSchedule.created_at.desc(),
            )
            .limit(limit)
        )
        result = await self.session.scalars(statement)
        return list(result.unique().all())

    async def list_for_user(self, user_id: uuid.UUID, *, limit: int = 10) -> list[ChargingSchedule]:
        """Return recent schedules owned by a user, newest first."""

        statement = (
            select(ChargingSchedule)
            .join(ChargingRequest, ChargingRequest.id == ChargingSchedule.request_id)
            .where(ChargingRequest.user_id == user_id)
            .options(selectinload(ChargingSchedule.slots))
            .order_by(ChargingSchedule.created_at.desc())
            .limit(limit)
        )
        result = await self.session.scalars(statement)
        return list(result.unique().all())

    async def list_by_statuses(
        self, statuses: list[ChargingScheduleStatus], *, limit: int = 100
    ) -> list[ChargingSchedule]:
        statement = (
            select(ChargingSchedule)
            .where(ChargingSchedule.status.in_(statuses))
            .options(selectinload(ChargingSchedule.slots))
            .order_by(ChargingSchedule.created_at.desc())
            .limit(limit)
        )
        result = await self.session.scalars(statement)
        return list(result.unique().all())

    async def list_expired_proposals(
        self,
        moment: datetime,
        *,
        ttl_seconds: int,
        limit: int = 500,
    ) -> list[ChargingSchedule]:
        """Return proposals whose short confirmation window has elapsed."""

        cutoff = moment - timedelta(seconds=ttl_seconds)
        result = await self.session.scalars(
            select(ChargingSchedule)
            .where(
                ChargingSchedule.status == ChargingScheduleStatus.PROPOSED,
                ChargingSchedule.created_at <= cutoff,
            )
            .order_by(ChargingSchedule.created_at)
            .limit(limit)
        )
        return list(result.all())

    async def list_expired_holds(
        self,
        moment: datetime,
        *,
        limit: int = 500,
    ) -> list[ChargingSchedule]:
        """Lock confirmed reservations whose hold elapsed without check-in."""

        result = await self.session.scalars(
            select(ChargingSchedule)
            .where(
                ChargingSchedule.status == ChargingScheduleStatus.CONFIRMED,
                ChargingSchedule.hold_until <= moment,
                ~exists(
                    select(ChargingSession.id).where(
                        ChargingSession.schedule_id == ChargingSchedule.id,
                        ChargingSession.plugged_at.is_not(None),
                    )
                ),
            )
            .order_by(ChargingSchedule.hold_until, ChargingSchedule.id)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        return list(result.all())

    async def get_next_version(self, request_id: uuid.UUID) -> int:
        statement = select(func.max(ChargingSchedule.version)).where(ChargingSchedule.request_id == request_id)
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
            statement = statement.where(ChargingSchedule.request_id != exclude_request_id)
        result = await self.session.scalars(statement.order_by(ChargingSchedule.planned_start_time))
        return list(result.all())

    async def list_overlapping_for_connector(
        self,
        connector_id: uuid.UUID,
        start_time: datetime,
        end_time: datetime,
        *,
        exclude_schedule_id: uuid.UUID | None = None,
        exclude_request_id: uuid.UUID | None = None,
    ) -> list[ChargingSchedule]:
        statement = select(ChargingSchedule).where(
            ChargingSchedule.connector_id == connector_id,
            ChargingSchedule.planned_start_time < end_time,
            ChargingSchedule.planned_end_time > start_time,
            ChargingSchedule.status.in_([ChargingScheduleStatus.CONFIRMED, ChargingScheduleStatus.ACTIVE]),
        )
        if exclude_schedule_id:
            statement = statement.where(ChargingSchedule.id != exclude_schedule_id)
        if exclude_request_id:
            statement = statement.where(ChargingSchedule.request_id != exclude_request_id)
        result = await self.session.scalars(statement.order_by(ChargingSchedule.planned_start_time))
        return list(result.all())

    async def update_status(
        self,
        schedule: ChargingSchedule,
        status: ChargingScheduleStatus,
    ) -> ChargingSchedule:
        return await self.update(schedule, {"status": status})
