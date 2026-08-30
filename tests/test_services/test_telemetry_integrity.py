from __future__ import annotations

import uuid
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.db.models.charger import ChargerStatus
from src.db.models.charger_telemetry import TelemetryProcessingStatus
from src.db.models.charging_session import ChargingSessionStatus
from src.schemas.charger_telemetry import ChargerTelemetryCreate
from src.services.base import utc_now
from src.services.telemetry import TelemetryService


def _payload(
    charger_id: uuid.UUID,
    *,
    event_id: str,
    occurred_at=None,
    status: str | None = None,
    session_id: uuid.UUID | None = None,
    energy_kwh: str | None = None,
) -> ChargerTelemetryCreate:
    return ChargerTelemetryCreate(
        charger_id=charger_id,
        charging_session_id=session_id,
        occurred_at=occurred_at or utc_now(),
        source="ocpp-test",
        source_event_id=event_id,
        status=status,
        power_kw=Decimal("10"),
        energy_kwh=Decimal(energy_kwh) if energy_kwh is not None else None,
        raw_payload={"event_id": event_id},
    )


def _service(charger, *, charging_session=None, replay=None):
    db = MagicMock()
    service = TelemetryService(db)
    observation = SimpleNamespace(processing_status="pending", processing_reason=None)

    async def update_observation(item, values):
        for key, value in values.items():
            setattr(item, key, value)
        return item

    async def update_charger(item, **values):
        for key, value in values.items():
            setattr(item, key, value)
        return item

    service.charger_telemetry = SimpleNamespace(
        get_by_source_event=AsyncMock(return_value=replay),
        create=AsyncMock(return_value=observation),
        update=AsyncMock(side_effect=update_observation),
    )
    service.chargers = SimpleNamespace(
        get_for_update=AsyncMock(return_value=charger),
        update_operational_status=AsyncMock(side_effect=update_charger),
    )
    service.sessions = SimpleNamespace(get_by_id=AsyncMock(return_value=charging_session))
    return service, observation


@pytest.mark.asyncio
async def test_duplicate_source_event_replays_without_domain_transition() -> None:
    charger = SimpleNamespace(
        id=uuid.uuid4(),
        status=ChargerStatus.AVAILABLE,
        current_power_kw=Decimal("0"),
        max_power_kw=Decimal("60"),
        last_seen_at=None,
    )
    replay = SimpleNamespace(
        id=41,
        charger_id=charger.id,
        processing_status=TelemetryProcessingStatus.APPLIED.value,
    )
    service, _ = _service(charger, replay=replay)

    result = await service.ingest_charger(_payload(charger.id, event_id="duplicate"))

    assert result is replay
    service.charger_telemetry.create.assert_not_awaited()
    service.chargers.update_operational_status.assert_not_awaited()


@pytest.mark.asyncio
async def test_out_of_order_fault_is_audited_without_overwriting_newer_recovery() -> None:
    recovered_at = utc_now()
    charger = SimpleNamespace(
        id=uuid.uuid4(),
        status=ChargerStatus.AVAILABLE,
        current_power_kw=Decimal("0"),
        max_power_kw=Decimal("60"),
        last_seen_at=recovered_at,
    )
    service, observation = _service(charger)

    result = await service.ingest_charger(
        _payload(
            charger.id,
            event_id="old-fault",
            occurred_at=recovered_at - timedelta(seconds=5),
            status="faulted",
        )
    )

    assert result is observation
    assert result.processing_status == TelemetryProcessingStatus.IGNORED_OUT_OF_ORDER.value
    assert charger.status is ChargerStatus.AVAILABLE
    service.chargers.update_operational_status.assert_not_awaited()


@pytest.mark.asyncio
async def test_meter_regression_is_retained_but_does_not_tick_session() -> None:
    last_meter_at = utc_now()
    charger = SimpleNamespace(
        id=uuid.uuid4(),
        status=ChargerStatus.CHARGING,
        current_power_kw=Decimal("10"),
        max_power_kw=Decimal("60"),
        last_seen_at=last_meter_at,
    )
    charging_session = SimpleNamespace(
        id=uuid.uuid4(),
        charger_id=charger.id,
        connector_id=uuid.uuid4(),
        status=ChargingSessionStatus.CHARGING,
        last_meter_at=last_meter_at,
        last_meter_value_kwh=Decimal("12"),
    )
    service, observation = _service(charger, charging_session=charging_session)
    tick = AsyncMock()

    with patch("src.services.telemetry.ChargingSessionService.tick", tick):
        result = await service.ingest_charger(
            _payload(
                charger.id,
                event_id="meter-regression",
                occurred_at=last_meter_at + timedelta(seconds=10),
                session_id=charging_session.id,
                energy_kwh="11.5",
            )
        )

    assert result is observation
    assert result.processing_status == TelemetryProcessingStatus.REJECTED_METER_REGRESSION.value
    assert charging_session.last_meter_value_kwh == Decimal("12")
    tick.assert_not_awaited()
    service.chargers.update_operational_status.assert_not_awaited()


@pytest.mark.asyncio
async def test_newer_fault_then_recovery_applies_in_event_order() -> None:
    initial = utc_now()
    charger = SimpleNamespace(
        id=uuid.uuid4(),
        status=ChargerStatus.AVAILABLE,
        current_power_kw=Decimal("10"),
        max_power_kw=Decimal("60"),
        last_seen_at=initial,
    )
    service, _ = _service(charger)
    service._recover_from_charger_fault = AsyncMock()

    fault_at = initial + timedelta(seconds=5)
    fault = await service.ingest_charger(
        _payload(charger.id, event_id="fault", occurred_at=fault_at, status="faulted")
    )
    service.charger_telemetry.get_by_source_event.return_value = None
    service.charger_telemetry.create.return_value = SimpleNamespace(
        processing_status="pending", processing_reason=None
    )
    recovery = await service.ingest_charger(
        _payload(
            charger.id,
            event_id="recovery",
            occurred_at=fault_at + timedelta(seconds=5),
            status="available",
        )
    )

    assert fault.processing_status == TelemetryProcessingStatus.APPLIED.value
    assert recovery.processing_status == TelemetryProcessingStatus.APPLIED.value
    assert charger.status is ChargerStatus.AVAILABLE
    assert charger.last_seen_at == fault_at + timedelta(seconds=5)
    service._recover_from_charger_fault.assert_awaited_once_with(charger.id, fault_at)


@pytest.mark.asyncio
async def test_invalid_status_is_audited_without_mutating_charger() -> None:
    charger = SimpleNamespace(
        id=uuid.uuid4(),
        status=ChargerStatus.AVAILABLE,
        current_power_kw=Decimal("0"),
        max_power_kw=Decimal("60"),
        last_seen_at=None,
    )
    service, observation = _service(charger)

    result = await service.ingest_charger(
        _payload(charger.id, event_id="bad-status", status="invented")
    )

    assert result is observation
    assert result.processing_status == TelemetryProcessingStatus.REJECTED_INVALID_STATUS.value
    service.chargers.update_operational_status.assert_not_awaited()
