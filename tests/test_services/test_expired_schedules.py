from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.db.models.charging_request import ChargingRequestStatus
from src.db.models.charging_schedule import ChargingScheduleStatus
from src.services.charging_session import ChargingSessionService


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
        datetime(2026, 8, 16, tzinfo=timezone.utc)
    )

    assert count == 1
    service.schedules.update_status.assert_awaited_once_with(
        schedule, ChargingScheduleStatus.CANCELLED
    )
    service.requests.update_status.assert_awaited_once_with(
        request, ChargingRequestStatus.CANCELLED
    )
