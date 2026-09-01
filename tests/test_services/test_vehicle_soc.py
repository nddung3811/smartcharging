import uuid
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.schemas.vehicle import VehicleSocUpdate
from src.services.base import ConflictError, InvalidStateError, utc_now
from src.services.vehicle import VehicleService


def service_with(vehicle):
    database = MagicMock()
    database.in_transaction.return_value = True
    service = VehicleService(database)
    service.vehicles = AsyncMock()
    service.vehicles.get_by_id_for_user.side_effect = [vehicle, vehicle]
    service.charging_sessions = AsyncMock()
    service.charging_sessions.get_active_by_vehicle.return_value = None
    return service


@pytest.mark.asyncio
async def test_manual_soc_update_records_source_and_observation_time() -> None:
    vehicle = SimpleNamespace(id=uuid.uuid4(), soc_observed_at=None)
    service = service_with(vehicle)

    result = await service.update_soc(
        vehicle.id,
        uuid.uuid4(),
        VehicleSocUpdate(current_soc=Decimal("35.5")),
    )

    assert result is vehicle
    values = service.vehicles.update.await_args.args[1]
    assert values["current_soc"] == Decimal("35.5")
    assert values["soc_source"] == "manual"
    assert values["soc_observed_at"].tzinfo is not None


@pytest.mark.asyncio
async def test_manual_soc_update_is_blocked_during_active_charging() -> None:
    vehicle = SimpleNamespace(id=uuid.uuid4(), soc_observed_at=None)
    service = service_with(vehicle)
    service.charging_sessions.get_active_by_vehicle.return_value = SimpleNamespace(id=uuid.uuid4())

    with pytest.raises(InvalidStateError) as error:
        await service.update_soc(vehicle.id, uuid.uuid4(), VehicleSocUpdate(current_soc=30))

    assert error.value.detail_code == "vehicle_soc_active_session"
    service.vehicles.update.assert_not_awaited()


@pytest.mark.asyncio
async def test_manual_soc_update_rejects_stale_observation() -> None:
    vehicle = SimpleNamespace(id=uuid.uuid4(), soc_observed_at=utc_now())
    service = service_with(vehicle)

    with pytest.raises(ConflictError) as error:
        await service.update_soc(
            vehicle.id,
            uuid.uuid4(),
            VehicleSocUpdate(
                current_soc=30,
                observed_at=vehicle.soc_observed_at - timedelta(minutes=1),
            ),
        )

    assert error.value.detail_code == "vehicle_soc_stale_observation"
