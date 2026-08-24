from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.db.models.charging_request import ChargingRequestStatus
from src.db.models.charging_schedule import ChargingScheduleStatus
from src.db.models.user import UserRole
from src.services.base import InvalidStateError
from src.services.charging_schedule import ChargingScheduleService
from src.services.charging_session import ChargingSessionService
from src.services.smart_charging import SmartChargingService


@pytest.mark.asyncio
async def test_expire_missed_schedule_releases_stale_request() -> None:
    schedule = SimpleNamespace(id="schedule", request_id="request")
    request = SimpleNamespace(status=ChargingRequestStatus.SCHEDULED)
    scalar_result = MagicMock()
    scalar_result.all.return_value = [schedule]
    session = AsyncMock()
    session.scalars.return_value = scalar_result
    service = ChargingSessionService(session)
    service.schedules = AsyncMock()
    service.schedules.get_latest_for_request.return_value = schedule
    service.requests = AsyncMock()
    service.requests.get_by_id.return_value = request

    count = await service.expire_missed_confirmed_schedules(
        datetime(2026, 8, 16, tzinfo=UTC)
    )

    assert count == 1
    service.schedules.update_status.assert_awaited_once_with(
        schedule, ChargingScheduleStatus.CANCELLED
    )
    service.requests.update_status.assert_awaited_once_with(
        request, ChargingRequestStatus.CANCELLED
    )


@pytest.mark.asyncio
async def test_expire_proposal_releases_vehicle_request_after_three_minutes() -> None:
    schedule = SimpleNamespace(id="schedule", request_id="request")
    request = SimpleNamespace(status=ChargingRequestStatus.SCHEDULED)
    session = MagicMock()
    session.in_transaction.return_value = True
    service = ChargingScheduleService(session)
    service.schedules = AsyncMock()
    service.schedules.list_expired_proposals.return_value = [schedule]
    service.requests = AsyncMock()
    service.requests.get_by_id.return_value = request
    moment = datetime(2026, 8, 20, tzinfo=UTC)

    count = await service.expire_proposals(moment)

    assert count == 1
    service.schedules.list_expired_proposals.assert_awaited_once_with(
        moment,
        ttl_seconds=180,
    )
    service.schedules.update_status.assert_awaited_once_with(
        schedule, ChargingScheduleStatus.CANCELLED
    )
    service.requests.update_status.assert_awaited_once_with(
        request, ChargingRequestStatus.CANCELLED
    )


@pytest.mark.asyncio
async def test_expire_orphaned_request_after_its_window_closes() -> None:
    request = SimpleNamespace(status=ChargingRequestStatus.PENDING)
    session = MagicMock()
    session.in_transaction.return_value = True
    service = ChargingScheduleService(session)
    service.requests = AsyncMock()
    service.requests.list_expired_without_live_schedule.return_value = [request]
    moment = datetime(2026, 8, 21, tzinfo=UTC)

    count = await service.expire_orphaned_requests(moment)

    assert count == 1
    service.requests.list_expired_without_live_schedule.assert_awaited_once_with(moment)
    service.requests.update_status.assert_awaited_once_with(
        request, ChargingRequestStatus.CANCELLED
    )


@pytest.mark.asyncio
async def test_confirming_expired_proposal_commits_release_before_conflict() -> None:
    request = SimpleNamespace(
        id="request",
        user_id="resident",
        status=ChargingRequestStatus.SCHEDULED,
    )
    proposal = SimpleNamespace(
        id="schedule",
        request_id=request.id,
        status=ChargingScheduleStatus.PROPOSED,
        created_at=datetime(2020, 1, 1, tzinfo=UTC),
    )
    actor = SimpleNamespace(id=request.user_id, role=UserRole.RESIDENT)
    session = MagicMock()
    session.in_transaction.return_value = True
    session.commit = AsyncMock()
    service = SmartChargingService(session)
    service.schedules = AsyncMock()
    service.schedules.get_with_slots.return_value = proposal
    service.requests = AsyncMock()
    service.requests.get_by_id.return_value = request

    with pytest.raises(InvalidStateError, match="quá 3 phút"):
        await service.confirm_schedule(proposal.id, actor)

    service.schedules.update_status.assert_awaited_once_with(
        proposal, ChargingScheduleStatus.CANCELLED
    )
    service.requests.update_status.assert_awaited_once_with(
        request, ChargingRequestStatus.CANCELLED
    )
    session.commit.assert_awaited_once()
