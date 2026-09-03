import uuid
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.db.models.charging_request import ChargingRequestStatus
from src.db.models.charging_schedule import ChargingSchedule, ChargingScheduleStatus
from src.db.models.charging_session import ChargingSession
from src.db.models.notification import NotificationType
from src.repositories.charging_request import ChargingRequestRepository
from src.repositories.charging_schedule import ChargingScheduleRepository
from src.schemas.charging_schedule import HoldExtensionAcceptance, HoldExtensionQuote
from src.services.base import (
    ConflictError,
    InvalidStateError,
    ResourceNotFoundError,
    transaction,
    utc_now,
)
from src.services.notification import NotificationService
from src.services.notification_rendering import NotificationFactBundle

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

    async def quote_hold_extension(
        self, schedule_id: uuid.UUID, user_id: uuid.UUID, minutes: int
    ) -> HoldExtensionQuote:
        schedule = await self._get_extendable_schedule(schedule_id, user_id)
        self._validate_extension_limit(schedule, minutes)
        return self._hold_extension_quote(schedule, minutes)

    async def extend_hold(
        self,
        schedule_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: HoldExtensionAcceptance,
    ) -> ChargingSchedule:
        async with transaction(self.session):
            schedule = await self._get_owned_schedule(schedule_id, user_id, lock=True)
            reason = dict(schedule.optimization_reason or {})
            extensions = list(reason.get("hold_extensions") or [])
            replay = next(
                (
                    item
                    for item in extensions
                    if item.get("idempotency_key") == payload.idempotency_key
                ),
                None,
            )
            if replay is not None:
                if (
                    int(replay.get("minutes", 0)) != payload.minutes
                    or Decimal(str(replay.get("fee_vnd")))
                    != payload.accepted_fee_vnd
                ):
                    raise ConflictError(
                        "Idempotency key already belongs to another hold extension"
                    )
                return schedule
            await self._assert_extendable(schedule)
            self._validate_extension_limit(schedule, payload.minutes)
            quote = self._hold_extension_quote(schedule, payload.minutes)
            if payload.accepted_fee_vnd != quote.fee_vnd:
                raise InvalidStateError(
                    "Hold extension quote has changed",
                    detail_code="hold_extension_quote_changed",
                )
            total_minutes = sum(int(item.get("minutes", 0)) for item in extensions)
            accepted_at = utc_now()
            extension_id = payload.idempotency_key
            extensions.append(
                {
                    "extension_id": extension_id,
                    "idempotency_key": payload.idempotency_key,
                    "accepted_at": accepted_at.isoformat(),
                    "minutes": payload.minutes,
                    "rate_vnd_per_minute": str(quote.rate_vnd_per_minute),
                    "fee_vnd": str(quote.fee_vnd),
                    "previous_hold_until": schedule.hold_until.isoformat(),
                    "extended_hold_until": quote.extended_hold_until.isoformat(),
                    "payment_status": "fee_commitment_recorded",
                }
            )
            reason["hold_extensions"] = extensions
            reason["hold_extension_total_minutes"] = total_minutes + payload.minutes
            reason["hold_extension_total_fee_vnd"] = str(
                sum(Decimal(str(item["fee_vnd"])) for item in extensions)
            )
            expected_cost = schedule.expected_cost
            if expected_cost is not None:
                expected_cost += quote.fee_vnd
            updated = await self.schedules.update(
                schedule,
                {
                    "hold_until": quote.extended_hold_until,
                    "expected_cost": expected_cost,
                    "optimization_reason": reason,
                },
            )
            await NotificationService(self.session).create_from_facts(
                user_id=user_id,
                bundle=NotificationFactBundle(
                    event="reservation_hold_extended",
                    entity_key="extension_id",
                    entity_id=extension_id,
                    notification_type=NotificationType.SCHEDULE_CHANGED,
                    title="Đã gia hạn thời gian giữ chỗ",
                    fallback_content=(
                        f"Lịch được giữ thêm {payload.minutes} phút đến "
                        f"{quote.extended_hold_until.isoformat()}. "
                        f"Phí cam kết dự kiến là {quote.fee_vnd} VND."
                    ),
                    facts={
                        "minutes": payload.minutes,
                        "fee_vnd": str(quote.fee_vnd),
                        "extended_hold_until": quote.extended_hold_until.isoformat(),
                        "payment_status": "fee_commitment_recorded",
                    },
                    evidence={"schedule_id": str(schedule.id)},
                ),
            )
            return updated

    async def _get_extendable_schedule(
        self, schedule_id: uuid.UUID, user_id: uuid.UUID, *, lock: bool = False
    ) -> ChargingSchedule:
        schedule = await self._get_owned_schedule(schedule_id, user_id, lock=lock)
        await self._assert_extendable(schedule)
        return schedule

    async def _get_owned_schedule(
        self, schedule_id: uuid.UUID, user_id: uuid.UUID, *, lock: bool = False
    ) -> ChargingSchedule:
        schedule = (
            await self.schedules.get_for_update(schedule_id)
            if lock
            else await self.schedules.get_by_id(schedule_id)
        )
        if schedule is None:
            raise ResourceNotFoundError("Charging schedule not found")
        request = await self.requests.get_by_id(schedule.request_id)
        if request is None or request.user_id != user_id:
            raise ResourceNotFoundError("Charging schedule not found")
        return schedule

    async def _assert_extendable(self, schedule: ChargingSchedule) -> None:
        if (
            schedule.status != ChargingScheduleStatus.CONFIRMED
            or schedule.released_at is not None
            or utc_now() >= schedule.hold_until
        ):
            raise InvalidStateError(
                "Reservation can no longer be extended",
                detail_code="hold_extension_unavailable",
            )
        already_plugged = await self.session.scalar(
            select(
                exists().where(
                    ChargingSession.schedule_id == schedule.id,
                    ChargingSession.plugged_at.is_not(None),
                )
            )
        )
        if already_plugged:
            raise InvalidStateError(
                "Checked-in reservation does not need an extension",
                detail_code="hold_extension_not_needed",
            )

    @staticmethod
    def _validate_extension_limit(
        schedule: ChargingSchedule, minutes: int
    ) -> None:
        extensions = (schedule.optimization_reason or {}).get("hold_extensions") or []
        total_minutes = sum(int(item.get("minutes", 0)) for item in extensions)
        if total_minutes + minutes > settings.reservation_extension_max_total_minutes:
            raise InvalidStateError(
                "Maximum reservation extension exceeded",
                detail_code="hold_extension_limit_exceeded",
            )

    @staticmethod
    def _hold_extension_quote(
        schedule: ChargingSchedule, minutes: int
    ) -> HoldExtensionQuote:
        rate = Decimal(settings.reservation_extension_fee_vnd_per_minute)
        fee = rate * minutes
        return HoldExtensionQuote(
            schedule_id=schedule.id,
            minutes=minutes,
            rate_vnd_per_minute=rate,
            fee_vnd=fee,
            current_hold_until=schedule.hold_until,
            extended_hold_until=schedule.hold_until + timedelta(minutes=minutes),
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
