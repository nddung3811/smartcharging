import uuid
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.db.models.charging_schedule import ChargingScheduleStatus
from src.repositories.charging_schedule import ChargingScheduleRepository


@pytest.mark.asyncio
async def test_current_schedule_query_is_scoped_to_user_and_non_terminal() -> None:
    session = AsyncMock()
    session.scalar.return_value = None
    user_id = uuid.uuid4()

    result = await ChargingScheduleRepository(session).get_current_for_user(user_id, with_slots=True)

    assert result is None
    statement = session.scalar.await_args.args[0]
    sql = str(statement)
    assert "charging_requests.user_id" in sql
    assert "charging_requests.status NOT IN" in sql
    assert "charging_schedules.status NOT IN" in sql


@pytest.mark.asyncio
async def test_repository_rejects_schedule_without_verified_m3_provenance() -> None:
    repository = ChargingScheduleRepository(MagicMock())

    with pytest.raises(ValueError, match="verified M3 provenance"):
        await repository.create(
            {
                "status": "proposed",
                "optimization_method": "heuristic_cheapest_first",
                "optimization_reason": {"slot_count": 1},
            }
        )


@pytest.mark.asyncio
async def test_expired_hold_query_uses_check_in_not_session_existence() -> None:
    session = AsyncMock()
    result = MagicMock()
    result.all.return_value = []
    session.scalars.return_value = result
    moment = datetime(2026, 8, 29, tzinfo=UTC)

    rows = await ChargingScheduleRepository(session).list_expired_holds(moment)

    assert rows == []
    statement = session.scalars.await_args.args[0]
    sql = str(statement)
    assert "charging_schedules.status" in sql
    assert "charging_schedules.hold_until <=" in sql
    assert "charging_sessions.plugged_at IS NOT NULL" in sql
    assert ChargingScheduleStatus.CONFIRMED.value in statement.compile().params.values()


@pytest.mark.asyncio
async def test_current_schedule_list_excludes_expired_non_active_schedules() -> None:
    session = AsyncMock()
    scalar_result = MagicMock()
    scalar_result.unique.return_value.all.return_value = []
    session.scalars.return_value = scalar_result

    result = await ChargingScheduleRepository(session).list_current_for_user(
        uuid.uuid4(), datetime(2026, 8, 13, tzinfo=UTC)
    )

    assert result == []
    statement = session.scalars.await_args.args[0]
    sql = str(statement)
    assert "charging_schedules.planned_end_time >" in sql
    assert "charging_schedules.status =" in sql
    assert "charging_requests.user_id" in sql
