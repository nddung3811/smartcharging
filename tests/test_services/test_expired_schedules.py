import uuid
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.db.models.charging_request import ChargingRequestStatus
from src.db.models.charging_schedule import ChargingScheduleStatus
from src.services.charging_schedule import ChargingScheduleService
from src.services.charging_session import ChargingSessionService


@pytest.mark.asyncio
async def test_expire_missed_schedule_releases_stale_request() -> None:
    schedule = SimpleNamespace(id="schedule", request_id="request")
    request = SimpleNamespace(
        status=ChargingRequestStatus.SCHEDULED,
        user_id=uuid.uuid4(),
    )
    session = AsyncMock()
    session.scalar.return_value = request
    service = ChargingSessionService(session)
    service.schedules = AsyncMock()
    service.schedules.list_expired_holds.return_value = [schedule]
    service.schedules.get_latest_for_request.return_value = schedule
    waiting_session = SimpleNamespace(plugged_at=None)
    service.sessions = AsyncMock()
    service.sessions.get_active_by_schedule.return_value = waiting_session
    service.requests = AsyncMock()

    with patch(
        "src.services.charging_session.NotificationService.create_once",
        new_callable=AsyncMock,
    ) as create_once:
        count = await service.expire_missed_confirmed_schedules(
            datetime(2026, 8, 16, tzinfo=UTC)
        )

    assert count == 1
    service.schedules.update.assert_awaited_once_with(
        schedule,
        {
            "status": ChargingScheduleStatus.CANCELLED,
            "released_at": datetime(2026, 8, 16, tzinfo=UTC),
            "release_reason": "no_show",
        },
    )
    service.sessions.update.assert_awaited_once()
    assert service.sessions.update.await_args.args[1]["status"].value == "released"
    service.requests.update_status.assert_awaited_once_with(
        request, ChargingRequestStatus.WAITING
    )
    notification = create_once.await_args.args[0]
    assert notification.payload["event"] == "reservation_no_show"
    assert notification.payload["facts"]["release_reason"] == "no_show"


@pytest.mark.asyncio
async def test_no_show_release_is_idempotent_after_first_transition() -> None:
    service = ChargingSessionService(AsyncMock())
    service.schedules = AsyncMock()
    service.schedules.list_expired_holds.side_effect = [[], []]

    assert (
        await service.expire_missed_confirmed_schedules(
            datetime(2026, 8, 16, tzinfo=UTC)
        )
        == 0
    )
    assert (
        await service.expire_missed_confirmed_schedules(
            datetime(2026, 8, 16, tzinfo=UTC)
        )
        == 0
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
