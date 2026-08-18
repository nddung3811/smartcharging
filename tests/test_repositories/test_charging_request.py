from unittest.mock import AsyncMock, MagicMock

import pytest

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
