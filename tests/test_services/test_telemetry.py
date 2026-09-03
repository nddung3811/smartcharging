import uuid
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.db.models.charging_request import ChargingRequest
from src.db.models.charging_session import ChargingSessionStatus
from src.db.models.user import User
from src.db.models.vehicle import Vehicle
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


@pytest.mark.asyncio
async def test_fault_reroute_notification_carries_verdict_and_fresh_evidence() -> None:
    charger_id = uuid.uuid4()
    session_id = uuid.uuid4()
    request_id = uuid.uuid4()
    user_id = uuid.uuid4()
    active = SimpleNamespace(
        id=session_id,
        request_id=request_id,
        vehicle_id=uuid.uuid4(),
        status=ChargingSessionStatus.CHARGING,
    )
    request = SimpleNamespace(id=request_id, status=None)
    vehicle = SimpleNamespace(user_id=user_id)
    actor = SimpleNamespace(id=user_id)
    offer = SimpleNamespace(
        id=uuid.uuid4(),
        station_id=uuid.uuid4(),
        station_name="Station B",
        source_version="minute-20|station-b:4",
        travel_minutes=9,
        charging_start_at=utc_now(),
        completion_at=utc_now(),
        user_energy_fee=Decimal("39000"),
        verification_status="VERIFIED",
        evidence_refs=["network-result:req", "offer:station-b"],
        requested_target_soc=Decimal("100"),
        expected_final_soc=Decimal("72.5"),
        verified_energy_kwh=Decimal("40"),
        is_partial_fulfillment=True,
    )
    db = MagicMock()

    async def get(model, identity):
        if model is ChargingRequest:
            return request
        if model is Vehicle:
            return vehicle
        if model is User:
            return actor
        return None

    db.get = AsyncMock(side_effect=get)
    service = TelemetryService(db)
    service.sessions = SimpleNamespace(
        get_active_by_charger=AsyncMock(return_value=active),
        update=AsyncMock(),
    )
    create_once = AsyncMock()
    recommend = AsyncMock(
        return_value=("VERIFIED_FEASIBLE", "grounded", [offer])
    )

    with (
        patch(
            "src.services.verified_decision.VerifiedDecisionService.recommend",
            recommend,
        ),
        patch(
            "src.services.telemetry.NotificationService.create_once",
            create_once,
        ),
    ):
        occurred_at = utc_now()
        await service._recover_from_charger_fault(charger_id, occurred_at)

    notification = create_once.await_args.args[0]
    assert request.status.value == "waiting"
    assert notification.payload["facts"]["decision_verdict"] == "VERIFIED_FEASIBLE"
    assert notification.payload["facts"]["decision_reason"] == "FRESH_VERIFIED_ALTERNATIVES"
    assert notification.payload["evidence"]["requires_fresh_acceptance"] is True
    assert notification.payload["evidence"]["faulted_charger_id"] == str(charger_id)
    assert notification.payload["evidence"]["verified_offers"][0]["source_version"] == offer.source_version
    assert notification.payload["evidence"]["verified_offers"][0]["evidence_refs"] == offer.evidence_refs
    assert notification.payload["evidence"]["verified_offers"][0]["is_partial_fulfillment"] is True
