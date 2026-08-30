from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.repositories.charging_session import ChargingSessionRepository


@pytest.mark.asyncio
async def test_starting_due_query_only_activates_confirmed_schedules() -> None:
    session = AsyncMock()
    result = MagicMock()
    result.all.return_value = []
    session.scalars.return_value = result

    items = await ChargingSessionRepository(session).list_starting_due(
        datetime(2026, 8, 14, tzinfo=UTC)
    )

    assert items == []
    sql = str(session.scalars.await_args.args[0])
    assert "charging_sessions.status" in sql
    assert "charging_sessions.plugged_at IS NOT NULL" in sql
    assert "charging_schedules.status" in sql
    assert "charging_schedules.planned_start_time <=" in sql
