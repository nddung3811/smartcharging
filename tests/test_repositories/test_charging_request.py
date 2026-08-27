from unittest.mock import AsyncMock, MagicMock

import pytest

from src.db.models.charging_request import ChargingRequestStatus
from src.repositories.charging_request import ChargingRequestRepository


@pytest.mark.asyncio
async def test_schedulable_queue_keeps_fifo_position_when_deadline_changes() -> None:
    session = AsyncMock()
    result = MagicMock()
    result.all.return_value = []
    session.scalars.return_value = result

    assert await ChargingRequestRepository(session).list_schedulable() == []

    sql = str(session.scalars.await_args.args[0]).split("ORDER BY", maxsplit=1)[1]
    assert sql.index("charging_requests.created_at") < sql.index(
        "charging_requests.departure_time"
    )


@pytest.mark.asyncio
async def test_new_request_vehicle_filter_does_not_hide_unplanned_pending_request() -> None:
    session = AsyncMock()
    result = MagicMock()
    result.all.return_value = []
    session.scalars.return_value = result

    await ChargingRequestRepository(
        session
    ).list_unavailable_vehicle_ids_for_new_request(MagicMock())

    statement = session.scalars.await_args.args[0]
    parameter_values = statement.compile().params.values()
    statuses = next(
        value
        for value in parameter_values
        if isinstance(value, list)
        and ChargingRequestStatus.SCHEDULED in value
    )
    assert ChargingRequestStatus.PENDING not in statuses
    assert set(statuses) == {
        ChargingRequestStatus.SCHEDULED,
        ChargingRequestStatus.WAITING,
        ChargingRequestStatus.CHARGING,
    }


@pytest.mark.asyncio
async def test_new_request_blocker_excludes_unplanned_pending_request() -> None:
    session = AsyncMock()
    session.scalar.return_value = None

    await ChargingRequestRepository(session).get_blocking_for_new_request(
        MagicMock()
    )

    statement = session.scalar.await_args.args[0]
    parameter_values = statement.compile().params.values()
    statuses = next(
        value
        for value in parameter_values
        if isinstance(value, list)
        and ChargingRequestStatus.SCHEDULED in value
    )
    assert ChargingRequestStatus.PENDING not in statuses
    assert set(statuses) == {
        ChargingRequestStatus.SCHEDULED,
        ChargingRequestStatus.WAITING,
        ChargingRequestStatus.CHARGING,
    }
