import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.db.models.charging_schedule import ChargingScheduleStatus
from src.db.models.charging_session import ChargingSessionStatus
from src.schemas.charging_schedule import HoldExtensionAcceptance
from src.services.charging_schedule import ChargingScheduleService
from src.services.charging_session import ChargingSessionService
from src.services.proactive_notifications import ProactiveNotificationService
from src.services.verified_decision import reservation_arrival_buffer_minutes


def test_arrival_buffer_is_dynamic_and_bounded() -> None:
    assert reservation_arrival_buffer_minutes(Decimal("10")) == 10
    assert reservation_arrival_buffer_minutes(Decimal("75")) == 15
    assert reservation_arrival_buffer_minutes(Decimal("180")) == 20


@pytest.mark.asyncio
async def test_full_charge_warning_is_emitted_once_inside_ten_minute_window() -> None:
    now = datetime(2026, 8, 30, 8, tzinfo=UTC)
    session = SimpleNamespace(
        id=uuid.uuid4(),
        status=ChargingSessionStatus.CHARGING,
        current_soc=Decimal("90"),
        current_power_kw=Decimal("60"),
    )
    db = MagicMock()
    result = MagicMock()
    result.all.return_value = [
        (session, uuid.uuid4(), Decimal("60"), Decimal("0.90"))
    ]
    db.execute = AsyncMock(return_value=result)
    service = ProactiveNotificationService(db)
    service.notifications = AsyncMock()
    service.notifications.create_from_facts.side_effect = [SimpleNamespace(), None]

    with patch("src.services.proactive_notifications.utc_now", return_value=now):
        assert await service._notify_full_charge_soon() == 1
        assert await service._notify_full_charge_soon() == 0

    bundle = service.notifications.create_from_facts.await_args_list[0].kwargs["bundle"]
    assert bundle.event == "battery_full_soon"
    assert bundle.facts["remaining_minutes"] == 7
    assert "15:07 ngày 30/08/2026" in bundle.fallback_content


@pytest.mark.asyncio
async def test_expiring_hold_notification_displays_vietnam_datetime() -> None:
    now = datetime(2026, 8, 30, 12, 8, tzinfo=UTC)
    schedule = SimpleNamespace(
        id=uuid.uuid4(),
        station_id=uuid.uuid4(),
        status=ChargingScheduleStatus.CONFIRMED,
        hold_until=datetime(2026, 8, 30, 12, 18, tzinfo=UTC),
    )
    db = MagicMock()
    result = MagicMock()
    result.all.return_value = [(schedule, uuid.uuid4())]
    db.execute = AsyncMock(return_value=result)
    service = ProactiveNotificationService(db)
    service.notifications = AsyncMock()
    service.notifications.create_from_facts.return_value = SimpleNamespace()

    with patch("src.services.proactive_notifications.utc_now", return_value=now):
        assert await service._notify_expiring_holds() == 1

    bundle = service.notifications.create_from_facts.await_args.kwargs["bundle"]
    assert bundle.fallback_content.endswith("19:18 ngày 30/08/2026.")
    assert bundle.facts["hold_until"] == "2026-08-30T12:18:00+00:00"


@pytest.mark.asyncio
async def test_charging_started_notification_uses_session_deduplication_key() -> None:
    db = MagicMock()
    db.in_transaction.return_value = True
    service = ChargingSessionService(db)
    notification_service = AsyncMock()
    charging_session = SimpleNamespace(
        id=uuid.uuid4(),
        current_soc=Decimal("30"),
        current_power_kw=Decimal("60"),
    )

    with patch(
        "src.services.charging_session.NotificationService",
        return_value=notification_service,
    ):
        await service._notify_charging_started(charging_session, uuid.uuid4())

    bundle = notification_service.create_from_facts.await_args.kwargs["bundle"]
    assert bundle.event == "charging_started"
    assert bundle.entity_key == "session_id"
    assert bundle.entity_id == str(charging_session.id)


@pytest.mark.asyncio
async def test_hold_extension_records_fee_commitment_and_new_deadline() -> None:
    now = datetime(2026, 8, 30, 8, tzinfo=UTC)
    schedule = SimpleNamespace(
        id=uuid.uuid4(),
        status=ChargingScheduleStatus.CONFIRMED,
        hold_until=now + timedelta(minutes=10),
        expected_cost=Decimal("50000"),
        optimization_reason={},
    )
    db = MagicMock()
    db.in_transaction.return_value = True
    service = ChargingScheduleService(db)
    service.schedules = AsyncMock()
    service.schedules.update.side_effect = lambda item, values: SimpleNamespace(
        **{**item.__dict__, **values}
    )
    service._get_owned_schedule = AsyncMock(return_value=schedule)  # type: ignore[method-assign]
    service._assert_extendable = AsyncMock()  # type: ignore[method-assign]
    notification_service = AsyncMock()
    payload = HoldExtensionAcceptance(
        minutes=10,
        idempotency_key="extension-test-1",
        accepted_fee_vnd=Decimal("10000"),
        accept_fee=True,
    )

    with (
        patch("src.services.charging_schedule.utc_now", return_value=now),
        patch(
            "src.services.charging_schedule.NotificationService",
            return_value=notification_service,
        ),
    ):
        updated = await service.extend_hold(schedule.id, uuid.uuid4(), payload)

    assert updated.hold_until == schedule.hold_until + timedelta(minutes=10)
    assert updated.expected_cost == Decimal("60000")
    audit = updated.optimization_reason["hold_extensions"][0]
    assert audit["payment_status"] == "fee_commitment_recorded"
    assert audit["idempotency_key"] == "extension-test-1"
    assert audit["fee_vnd"] == "10000"
    assert notification_service.create_from_facts.await_count == 1


@pytest.mark.asyncio
async def test_hold_extension_idempotency_replay_does_not_charge_twice() -> None:
    schedule = SimpleNamespace(
        id=uuid.uuid4(),
        optimization_reason={
            "hold_extensions": [
                {
                    "idempotency_key": "same-request",
                    "minutes": 10,
                    "fee_vnd": "10000",
                }
            ]
        },
    )
    db = MagicMock()
    db.in_transaction.return_value = True
    service = ChargingScheduleService(db)
    service._get_owned_schedule = AsyncMock(return_value=schedule)  # type: ignore[method-assign]
    service._assert_extendable = AsyncMock()  # type: ignore[method-assign]
    service.schedules = AsyncMock()

    result = await service.extend_hold(
        schedule.id,
        uuid.uuid4(),
        HoldExtensionAcceptance(
            minutes=10,
            idempotency_key="same-request",
            accepted_fee_vnd=Decimal("10000"),
            accept_fee=True,
        ),
    )

    assert result is schedule
    service._assert_extendable.assert_not_awaited()
    service.schedules.update.assert_not_awaited()
