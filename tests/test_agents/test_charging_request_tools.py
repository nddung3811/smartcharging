import importlib
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models.charging_request import ChargingRequestSource, ChargingRequestStatus

charging_request_tools = importlib.import_module("src.agents.tools.charging_request")


@pytest.mark.asyncio
async def test_create_request_commits_before_returning_to_optimization(monkeypatch) -> None:
    now = datetime(2026, 8, 30, 8, tzinfo=UTC)
    request = SimpleNamespace(
        id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        vehicle_id=uuid.uuid4(),
        current_soc=Decimal("10"),
        target_soc=Decimal("100"),
        earliest_start_time=now,
        departure_time=now + timedelta(hours=2),
        charge_immediately=True,
        note=None,
        origin_latitude=None,
        origin_longitude=None,
        location_accuracy_m=None,
        location_observed_at=None,
        preferred_station_id=None,
        max_search_radius_km=Decimal("10"),
        required_energy_kwh=Decimal("54"),
        connector_capabilities=[],
        priority=0,
        status=ChargingRequestStatus.PENDING,
        source=ChargingRequestSource.CHAT,
        created_at=now,
        updated_at=now,
    )
    create = AsyncMock(return_value=request)
    monkeypatch.setattr(
        charging_request_tools,
        "ChargingRequestService",
        lambda db: SimpleNamespace(create=create),
    )
    db = MagicMock(spec=AsyncSession)
    db.commit = AsyncMock()

    result = await charging_request_tools.create_charging_request.ainvoke(
        {
            "vehicle_id": request.vehicle_id,
            "current_soc": Decimal("10"),
            "target_soc": Decimal("100"),
            "charge_immediately": True,
            "user_id": request.user_id,
            "db": db,
        }
    )

    assert result["ok"] is True
    db.commit.assert_awaited_once_with()
