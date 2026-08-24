import uuid
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.services.base import utc_now
from src.services.telemetry import TelemetryService


@pytest.mark.asyncio
async def test_simulator_persists_station_capacity_utilization_sample() -> None:
    station_id = uuid.uuid4()
    service = TelemetryService(MagicMock())
    service.grid_telemetry = SimpleNamespace(
        get_latest_for_station=AsyncMock(return_value=None),
        create=AsyncMock(side_effect=lambda values: values),
    )
    service.stations = SimpleNamespace(
        get_design=AsyncMock(
            return_value=SimpleNamespace(
                chargers=[
                    SimpleNamespace(
                        is_enabled=True,
                        connectors=[
                            SimpleNamespace(max_power_kw=Decimal("30")),
                            SimpleNamespace(max_power_kw=Decimal("30")),
                        ],
                    )
                ]
            )
        )
    )
    service.sessions = SimpleNamespace(
        list_charging_for_station=AsyncMock(
            return_value=[SimpleNamespace(current_power_kw=Decimal("55"))]
        )
    )

    sample = await service.capture_simulated_station_load(station_id, utc_now())

    assert sample["ev_load_kw"] == Decimal("55")
    assert sample["total_load_kw"] == Decimal("55")
    assert sample["power_limit_kw"] == Decimal("60")
    assert sample["source"] == "simulator_worker"
