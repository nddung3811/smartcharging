import uuid
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.db.models.charging_request import ChargingRequestStatus
from src.db.models.charging_schedule import ChargingSchedule, ChargingScheduleStatus
from src.repositories.charging_request import ChargingRequestRepository
from src.repositories.charging_schedule import ChargingScheduleRepository
from src.services.base import (
    InvalidStateError,
    ResourceNotFoundError,
    transaction,
)

SCHEDULE_TRANSITIONS = {
    ChargingScheduleStatus.PROPOSED: {
        ChargingScheduleStatus.CONFIRMED,
        ChargingScheduleStatus.SUPERSEDED,
        ChargingScheduleStatus.CANCELLED,
    },
    ChargingScheduleStatus.CONFIRMED: {
        ChargingScheduleStatus.ACTIVE,
        ChargingScheduleStatus.SUPERSEDED,
        ChargingScheduleStatus.CANCELLED,
    },
    ChargingScheduleStatus.ACTIVE: {
        ChargingScheduleStatus.COMPLETED,
        ChargingScheduleStatus.CANCELLED,
    },
}


class ChargingScheduleService:
    """Read and lifecycle operations for schedules; creation is verified-only."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.schedules = ChargingScheduleRepository(session)
        self.requests = ChargingRequestRepository(session)

    async def get(self, schedule_id: uuid.UUID) -> ChargingSchedule:
        schedule = await self.schedules.get_with_slots(schedule_id)
        if schedule is None:
            raise ResourceNotFoundError("Charging schedule not found")
        return schedule

    async def list_queue(self) -> list[ChargingSchedule]:
        await self.expire_proposals()
        return await self.schedules.list_by_statuses(
            [
                ChargingScheduleStatus.PROPOSED,
                ChargingScheduleStatus.CONFIRMED,
                ChargingScheduleStatus.ACTIVE,
                ChargingScheduleStatus.CANCELLED,
            ]
        )

    async def expire_proposals(self, moment: datetime | None = None) -> int:
        """Cancel unconfirmed proposals after the configured three-minute TTL.

        The request is cancelled as well so a stale proposal cannot keep its
        vehicle unavailable for a new charging request.
        """

        from src.services.base import utc_now

        moment = moment or utc_now()
        expired = 0
        async with transaction(self.session):
            proposals = await self.schedules.list_expired_proposals(
                moment,
                ttl_seconds=settings.proposal_ttl_seconds,
            )
            for proposal in proposals:
                await self.schedules.update_status(
                    proposal, ChargingScheduleStatus.CANCELLED
                )
                request = await self.requests.get_by_id(proposal.request_id)
                if request is not None and request.status in {
                    ChargingRequestStatus.SCHEDULED,
                    ChargingRequestStatus.WAITING,
                }:
                    await self.requests.update_status(
                        request, ChargingRequestStatus.CANCELLED
                    )
                expired += 1
        return expired

    async def expire_orphaned_requests(self, moment: datetime | None = None) -> int:
        """Release expired requests that never received a usable schedule."""

        from src.services.base import utc_now

        moment = moment or utc_now()
        expired = 0
        async with transaction(self.session):
            requests = await self.requests.list_expired_without_live_schedule(moment)
            for request in requests:
                await self.requests.update_status(
                    request, ChargingRequestStatus.CANCELLED
                )
                expired += 1
        return expired

    async def transition(
        self,
        schedule_id: uuid.UUID,
        target: ChargingScheduleStatus,
    ) -> ChargingSchedule:
        async with transaction(self.session):
            schedule = await self.schedules.get_by_id(schedule_id)
            if schedule is None:
                raise ResourceNotFoundError("Charging schedule not found")
            if target not in SCHEDULE_TRANSITIONS.get(schedule.status, set()):
                raise InvalidStateError(
                    f"Cannot transition schedule from {schedule.status.value} to {target.value}"
                )
            await self.schedules.update_status(schedule, target)
            loaded = await self.schedules.get_with_slots(schedule_id)
            if loaded is None:
                raise ResourceNotFoundError("Charging schedule not found")
            return loaded
