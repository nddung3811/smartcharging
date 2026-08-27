import importlib
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models.charging_request import ChargingRequestStatus

schedule_tools = importlib.import_module("src.agents.tools.schedule")


@pytest.mark.asyncio
async def test_history_tool_requests_only_ten_recent_schedules(monkeypatch) -> None:
    list_history = AsyncMock(return_value=[])
    monkeypatch.setattr(
        schedule_tools.ChargingScheduleRepository,
        "list_for_user",
        list_history,
    )

    result = await schedule_tools.get_charging_schedule.ainvoke(
        {
            "include_history": True,
            "user_id": uuid.uuid4(),
            "db": MagicMock(spec=AsyncSession),
        }
    )

    assert result == {"ok": True, "data": []}
    assert list_history.await_args.kwargs["limit"] == 10


@pytest.mark.asyncio
async def test_verified_recommendation_reports_authoritative_request_source(
    monkeypatch,
) -> None:
    request = SimpleNamespace(
        status=ChargingRequestStatus.PENDING,
        current_soc=Decimal("10"),
        target_soc=Decimal("80"),
        departure_time=datetime(2026, 8, 28, 7, tzinfo=UTC),
        charge_immediately=False,
    )
    monkeypatch.setattr(
        schedule_tools.UserRepository,
        "get_active_by_id",
        AsyncMock(return_value=SimpleNamespace(id=uuid.uuid4())),
    )
    get_request = AsyncMock(return_value=request)
    monkeypatch.setattr(
        schedule_tools.ChargingRequestService,
        "get_for_user",
        get_request,
    )
    monkeypatch.setattr(
        schedule_tools.VerifiedDecisionService,
        "recommend",
        AsyncMock(return_value=("PASS", "ok", [])),
    )
    request_id = uuid.uuid4()
    user_id = uuid.uuid4()

    result = await schedule_tools.recommend_verified_charging_request.ainvoke(
        {
            "charging_request_id": request_id,
            "user_id": user_id,
            "db": MagicMock(spec=AsyncSession),
        }
    )

    assert result["ok"] is True
    assert result["data"]["non_binding"] is True
    assert result["data"]["request_summary"] == {
        "status": "pending",
        "current_soc": "10",
        "target_soc": "80",
        "departure_time": "2026-08-28T07:00:00+00:00",
        "charge_immediately": False,
    }
    get_request.assert_awaited_once_with(request_id, user_id)
