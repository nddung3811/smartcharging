import uuid
from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, call

import pytest

from src.db.models.charging_request import ChargingRequestStatus
from src.db.models.charging_schedule import ChargingScheduleStatus
from src.db.models.charging_session import ChargingSessionStatus
from src.schemas.charging_request import (
    ChargingRequestCreate,
    ChargingRequestUpdate,
)
from src.services.base import ConflictError, InvalidStateError
from src.services.charging_request import ChargingRequestService


@pytest.mark.asyncio
async def test_create_replays_request_with_same_idempotency_key() -> None:
    session = MagicMock()
    session.in_transaction.return_value = True
    service = ChargingRequestService(session)
    vehicle_id = uuid.uuid4()
    user_id = uuid.uuid4()
    vehicle = SimpleNamespace(
        id=vehicle_id,
        is_active=True,
        battery_capacity_kwh=Decimal("75"),
        charging_efficiency=Decimal("0.9"),
    )
    existing = _request(ChargingRequestStatus.PENDING)
    existing.vehicle_id = vehicle_id
    service.requests.get_by_idempotency_key = AsyncMock(return_value=existing)
    service.vehicles.get_by_id_for_user_for_update = AsyncMock(return_value=vehicle)
    service.requests.get_current_for_vehicle = AsyncMock(return_value=None)
    service.requests.create = AsyncMock()
    payload = ChargingRequestCreate(
        vehicle_id=vehicle_id,
        current_soc=Decimal("36"),
        target_soc=Decimal("90"),
        earliest_start_time=datetime(2099, 1, 1, tzinfo=UTC),
        departure_time=datetime(2099, 1, 2, tzinfo=UTC),
    )

    result = await service.create(user_id, payload, idempotency_key="same-operation")

    assert result is existing
    service.requests.get_by_idempotency_key.assert_awaited_once_with(
        user_id,
        "same-operation",
    )
    service.vehicles.get_by_id_for_user_for_update.assert_not_awaited()
    service.requests.create.assert_not_awaited()


@pytest.mark.asyncio
async def test_create_with_new_key_cancels_existing_pending_requests() -> None:
    session = MagicMock()
    session.in_transaction.return_value = True
    service = ChargingRequestService(session)
    vehicle_id = uuid.uuid4()
    user_id = uuid.uuid4()
    service.requests.get_by_idempotency_key = AsyncMock(return_value=None)
    service.vehicles.get_by_id_for_user_for_update = AsyncMock(
        return_value=SimpleNamespace(
            id=vehicle_id,
            is_active=True,
            battery_capacity_kwh=Decimal("75"),
            charging_efficiency=Decimal("0.9"),
            vehicle_model=SimpleNamespace(
                connector_types=["type_2", "ccs2"],
                max_ac_power_kw=Decimal("11"),
                max_dc_power_kw=Decimal("150"),
            ),
        )
    )
    old_requests = [
        _request(ChargingRequestStatus.PENDING),
        _request(ChargingRequestStatus.PENDING),
    ]
    replacement = _request(ChargingRequestStatus.PENDING)
    service.requests.get_blocking_for_new_request = AsyncMock(return_value=None)
    service.requests.list_pending_for_vehicle = AsyncMock(return_value=old_requests)
    service.requests.update_status = AsyncMock()
    service.requests.create = AsyncMock(return_value=replacement)
    payload = ChargingRequestCreate(
        vehicle_id=vehicle_id,
        current_soc=Decimal("36"),
        target_soc=Decimal("90"),
        earliest_start_time=datetime(2099, 1, 1, tzinfo=UTC),
        departure_time=datetime(2099, 1, 2, tzinfo=UTC),
    )

    result = await service.create(user_id, payload, idempotency_key="new-operation")

    assert result is replacement
    service.requests.list_pending_for_vehicle.assert_awaited_once_with(vehicle_id)
    assert service.requests.update_status.await_args_list == [
        call(old_requests[0], ChargingRequestStatus.CANCELLED),
        call(old_requests[1], ChargingRequestStatus.CANCELLED),
    ]
    service.requests.create.assert_awaited_once()
    assert service.requests.create.await_args.args[0]["connector_capabilities"] == [
        {"connector_type": "type_2", "max_power_kw": "11"},
        {"connector_type": "ccs2", "max_power_kw": "150"},
    ]


@pytest.mark.asyncio
async def test_create_still_rejects_request_with_real_reservation() -> None:
    session = MagicMock()
    session.in_transaction.return_value = True
    service = ChargingRequestService(session)
    vehicle_id = uuid.uuid4()
    user_id = uuid.uuid4()
    service.requests.get_by_idempotency_key = AsyncMock(return_value=None)
    service.vehicles.get_by_id_for_user_for_update = AsyncMock(
        return_value=SimpleNamespace(
            id=vehicle_id,
            is_active=True,
            battery_capacity_kwh=Decimal("75"),
            charging_efficiency=Decimal("0.9"),
            vehicle_model=SimpleNamespace(
                connector_types=["ccs2"],
                max_ac_power_kw=Decimal("11"),
                max_dc_power_kw=Decimal("150"),
            ),
        )
    )
    service.requests.get_blocking_for_new_request = AsyncMock(
        return_value=_request(ChargingRequestStatus.SCHEDULED)
    )
    service.requests.list_pending_for_vehicle = AsyncMock(return_value=[])
    service.requests.create = AsyncMock()
    payload = ChargingRequestCreate(
        vehicle_id=vehicle_id,
        current_soc=Decimal("36"),
        target_soc=Decimal("90"),
        earliest_start_time=datetime(2099, 1, 1, tzinfo=UTC),
        departure_time=datetime(2099, 1, 2, tzinfo=UTC),
    )

    with pytest.raises(ConflictError):
        await service.create(user_id, payload, idempotency_key="new-operation")

    service.requests.list_pending_for_vehicle.assert_awaited_once_with(vehicle_id)
    service.requests.create.assert_not_awaited()


def _request(status: ChargingRequestStatus):
    return SimpleNamespace(
        id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        vehicle_id=uuid.uuid4(),
        current_soc=Decimal("30"),
        target_soc=Decimal("80"),
        earliest_start_time=datetime(2099, 1, 1, tzinfo=UTC),
        departure_time=datetime(2099, 1, 2, tzinfo=UTC),
        status=status,
        priority=0,
        created_at=datetime(2026, 1, 1, tzinfo=UTC),
    )


@pytest.mark.asyncio
async def test_update_preserves_queue_identity_and_supersedes_old_proposal() -> None:
    session = MagicMock()
    session.in_transaction.return_value = True
    service = ChargingRequestService(session)
    request = _request(ChargingRequestStatus.SCHEDULED)
    schedule = SimpleNamespace(
        id=uuid.uuid4(), status=ChargingScheduleStatus.PROPOSED
    )
    service.requests.get_by_id_for_user = AsyncMock(return_value=request)
    service.vehicles.get_by_id = AsyncMock(
        return_value=SimpleNamespace(
            battery_capacity_kwh=Decimal("60"),
            charging_efficiency=Decimal("0.9"),
        )
    )
    service.schedules.get_latest_for_request = AsyncMock(return_value=schedule)
    service.sessions.get_active_by_schedule = AsyncMock(return_value=None)
    service.schedules.update_status = AsyncMock(return_value=schedule)
    service.requests.update = AsyncMock(return_value=request)

    await service.update(
        request.id,
        request.user_id,
        ChargingRequestUpdate(target_soc=Decimal("90")),
    )

    values = service.requests.update.await_args.args[1]
    assert values["target_soc"] == Decimal("90")
    assert values["required_energy_kwh"] == Decimal("40.000")
    assert values["status"] == ChargingRequestStatus.WAITING
    assert "id" not in values and "created_at" not in values and "priority" not in values
    service.schedules.update_status.assert_awaited_once_with(
        schedule, ChargingScheduleStatus.SUPERSEDED
    )


@pytest.mark.asyncio
async def test_confirmed_request_with_session_requires_approval() -> None:
    session = MagicMock()
    session.in_transaction.return_value = True
    service = ChargingRequestService(session)
    request = _request(ChargingRequestStatus.WAITING)
    schedule = SimpleNamespace(
        id=uuid.uuid4(), status=ChargingScheduleStatus.CONFIRMED
    )
    service.requests.get_by_id_for_user = AsyncMock(return_value=request)
    service.schedules.get_latest_for_request = AsyncMock(return_value=schedule)
    service.sessions.get_active_by_schedule = AsyncMock(
        return_value=SimpleNamespace(id=uuid.uuid4())
    )

    with pytest.raises(InvalidStateError, match="requires approval"):
        await service.update(
            request.id,
            request.user_id,
            ChargingRequestUpdate(
                departure_time=datetime(2099, 1, 3, tzinfo=UTC)
            ),
        )


@pytest.mark.asyncio
async def test_cancel_future_reservation_retires_session_and_schedule() -> None:
    session = MagicMock()
    session.in_transaction.return_value = True
    service = ChargingRequestService(session)
    request = _request(ChargingRequestStatus.WAITING)
    starting = SimpleNamespace(
        id=uuid.uuid4(), status=ChargingSessionStatus.STARTING
    )
    schedule = SimpleNamespace(
        id=uuid.uuid4(), status=ChargingScheduleStatus.CONFIRMED
    )
    service.requests.get_by_id_for_user = AsyncMock(return_value=request)
    service.sessions.get_active_by_request = AsyncMock(return_value=starting)
    service.sessions.update = AsyncMock(return_value=starting)
    service.schedules.get_latest_for_request = AsyncMock(return_value=schedule)
    service.schedules.update_status = AsyncMock(return_value=schedule)
    service.requests.update_status = AsyncMock(return_value=request)

    await service.cancel(request.id, request.user_id)

    session_values = service.sessions.update.await_args.args[1]
    assert session_values["status"] == ChargingSessionStatus.UNPLUGGED
    assert session_values["unplug_event_id"] == f"cancel:{request.id}"
    service.schedules.update_status.assert_awaited_once_with(
        schedule, ChargingScheduleStatus.CANCELLED
    )
    service.requests.update_status.assert_awaited_once_with(
        request, ChargingRequestStatus.CANCELLED
    )


@pytest.mark.asyncio
async def test_cancel_physical_session_requires_approval() -> None:
    session = MagicMock()
    session.in_transaction.return_value = True
    service = ChargingRequestService(session)
    request = _request(ChargingRequestStatus.CHARGING)
    service.requests.get_by_id_for_user = AsyncMock(return_value=request)
    service.sessions.get_active_by_request = AsyncMock(
        return_value=SimpleNamespace(status=ChargingSessionStatus.CHARGING)
    )

    with pytest.raises(InvalidStateError, match="requires approval"):
        await service.cancel(request.id, request.user_id)
