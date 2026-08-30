import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.core.connectors import ConnectorType
from src.db.models.charger import ConnectorStatus
from src.db.models.charging_request import ChargingRequestStatus
from src.db.models.charging_schedule import ChargingScheduleStatus
from src.db.models.charging_session import ChargingSessionStatus
from src.services.base import InvalidStateError
from src.services.charging_session import ChargingSessionService


def _service() -> ChargingSessionService:
    db = MagicMock()
    db.in_transaction.return_value = True
    service = ChargingSessionService(db)
    service.schedules = AsyncMock()
    service.requests = AsyncMock()
    service.sessions = AsyncMock()
    service.connectors = AsyncMock()
    service.chargers = AsyncMock()
    service.vehicles = AsyncMock()
    service._active_pricing_policy = AsyncMock(return_value=None)  # type: ignore[method-assign]
    service._refresh_charger_power = AsyncMock()  # type: ignore[method-assign]
    return service


@pytest.mark.asyncio
async def test_accepted_schedule_creates_waiting_session_without_auto_plug() -> None:
    service = _service()
    now = datetime(2026, 8, 29, 8, tzinfo=UTC)
    user_id = uuid.uuid4()
    vehicle = SimpleNamespace(id=uuid.uuid4())
    schedule = SimpleNamespace(
        id=uuid.uuid4(),
        request_id=uuid.uuid4(),
        station_id=uuid.uuid4(),
        charger_id=uuid.uuid4(),
        connector_id=uuid.uuid4(),
        status=ChargingScheduleStatus.CONFIRMED,
        planned_start_time=now - timedelta(minutes=1),
        expected_final_soc=Decimal("80"),
    )
    request = SimpleNamespace(
        id=schedule.request_id,
        user_id=user_id,
        vehicle=vehicle,
        current_soc=Decimal("30"),
    )
    connector = SimpleNamespace(
        id=schedule.connector_id,
        charger_id=schedule.charger_id,
        connector_type=ConnectorType.CCS2,
        max_power_kw=Decimal("60"),
        status=ConnectorStatus.AVAILABLE,
    )
    charger = SimpleNamespace(
        id=schedule.charger_id,
        station_id=schedule.station_id,
        is_enabled=True,
    )
    created = SimpleNamespace(id=uuid.uuid4())
    service.schedules.get_with_slots.return_value = schedule
    service.requests.get_with_vehicle.return_value = request
    service.sessions.get_active_by_schedule.return_value = None
    service.connectors.get_for_update.return_value = connector
    service.chargers.get_by_id.return_value = charger
    service.sessions.create.return_value = created

    result = await service.create_from_schedule(
        schedule.id,
        SimpleNamespace(id=user_id),
        moment=now,
    )

    assert result is created
    values = service.sessions.create.await_args.args[0]
    assert values["status"] is ChargingSessionStatus.STARTING
    assert values["plugged_at"] is None
    assert values["started_at"] is None
    assert values["current_power_kw"] == 0
    service.connectors.update.assert_not_awaited()
    service.requests.update_status.assert_awaited_once_with(request, ChargingRequestStatus.WAITING)


@pytest.mark.asyncio
async def test_expired_hold_rejects_late_check_in() -> None:
    service = _service()
    now = datetime(2026, 8, 29, 8, tzinfo=UTC)
    user_id = uuid.uuid4()
    session_id = uuid.uuid4()
    schedule_id = uuid.uuid4()
    candidate = SimpleNamespace(
        id=session_id,
        vehicle_id=uuid.uuid4(),
        schedule_id=schedule_id,
    )
    service.sessions.get_by_id.return_value = candidate
    service.vehicles.get_by_id_for_user.return_value = SimpleNamespace(id=candidate.vehicle_id)
    service.schedules.get_for_update.return_value = SimpleNamespace(
        id=schedule_id,
        status=ChargingScheduleStatus.CONFIRMED,
        released_at=None,
        hold_until=now - timedelta(seconds=1),
    )

    with pytest.raises(InvalidStateError) as exc_info:
        await service.plug_scheduled_session(
            session_id,
            SimpleNamespace(id=user_id),
            moment=now,
        )

    assert exc_info.value.detail_code == "reservation_hold_expired"
    service.sessions.get_for_update.assert_not_awaited()
    service.connectors.update.assert_not_awaited()


@pytest.mark.asyncio
async def test_early_check_in_records_plug_but_waits_for_verified_slot() -> None:
    service = _service()
    now = datetime(2026, 8, 29, 8, tzinfo=UTC)
    user_id = uuid.uuid4()
    session_id = uuid.uuid4()
    schedule_id = uuid.uuid4()
    connector_id = uuid.uuid4()
    candidate = SimpleNamespace(
        id=session_id,
        vehicle_id=uuid.uuid4(),
        schedule_id=schedule_id,
    )
    schedule = SimpleNamespace(
        id=schedule_id,
        status=ChargingScheduleStatus.CONFIRMED,
        released_at=None,
        hold_until=now + timedelta(minutes=10),
        planned_start_time=now + timedelta(minutes=5),
    )
    waiting = SimpleNamespace(
        id=session_id,
        vehicle_id=candidate.vehicle_id,
        schedule_id=schedule_id,
        connector_id=connector_id,
        status=ChargingSessionStatus.STARTING,
        plugged_at=None,
    )
    plugged = SimpleNamespace(**{**waiting.__dict__, "plugged_at": now})
    connector = SimpleNamespace(
        id=connector_id,
        charger_id=uuid.uuid4(),
        status=ConnectorStatus.AVAILABLE,
    )
    service.sessions.get_by_id.return_value = candidate
    service.vehicles.get_by_id_for_user.return_value = SimpleNamespace(id=candidate.vehicle_id)
    service.schedules.get_for_update.return_value = schedule
    service.sessions.get_for_update.return_value = waiting
    service.connectors.get_for_update.return_value = connector
    service.sessions.update.return_value = plugged

    result = await service.plug_scheduled_session(
        session_id,
        SimpleNamespace(id=user_id),
        moment=now,
    )

    assert result is plugged
    assert service.sessions.update.await_args.args[1]["plugged_at"] == now
    service.connectors.update.assert_awaited_once()
    connector_values = service.connectors.update.await_args.args[1]
    assert connector_values["status"] is ConnectorStatus.PLUGGED
    assert connector_values["current_power_kw"] == 0
