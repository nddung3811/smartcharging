import asyncio
import os
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy import func, select

from migrations.versions import f03600000010_add_schedule_hold_and_release as migration
from scripts.seed_demo_network import DEMO_STATION_CODE, seed_demo_network
from src.core.asyncio_compat import configure_windows_selector_event_loop
from src.core.connectors import ConnectorType
from src.core.database import AsyncSessionLocal
from src.db.models.catalog import CatalogStatus, VehicleModel
from src.db.models.charger import Charger, ChargerConnector
from src.db.models.charging_request import ChargingRequest, ChargingRequestStatus
from src.db.models.charging_schedule import ChargingSchedule, ChargingScheduleStatus
from src.db.models.charging_session import ChargingSession, ChargingSessionStatus
from src.db.models.station import ChargingStation
from src.db.models.user import User
from src.db.models.vehicle import Vehicle
from src.db.models.verified_decision import VerifiedActionProposal, VerifiedOffer
from src.services.charging_session import ChargingSessionService
from src.services.proactive_notifications import ProactiveNotificationService
from src.services.verified_decision import VerifiedDecisionService

configure_windows_selector_event_loop()


@pytest.mark.asyncio
async def test_postgresql_concurrent_accept_replays_one_committed_reservation() -> None:
    """A retry waits for the offer row lock and returns the original result."""
    if os.getenv("P036_TEST_MIGRATED_DATABASE") != "1":
        pytest.skip("requires the isolated fresh PostgreSQL service from CI")

    key = uuid.uuid4().hex[:12]
    now = datetime.now(UTC)
    await _create_postgresql_waiting_reservation(key, now)
    async with AsyncSessionLocal() as db:
        schedule = await db.scalar(
            select(ChargingSchedule).where(ChargingSchedule.idempotency_key == f"m8-{key}")
        )
        request = await db.get(ChargingRequest, schedule.request_id)
        # This fixture is a valid reservation so the unrelated no-show test
        # cannot expire it when the module runs against one isolated database.
        schedule.planned_start_time = now + timedelta(minutes=30)
        schedule.planned_end_time = now + timedelta(minutes=60)
        schedule.arrival_due_at = now + timedelta(minutes=30)
        schedule.hold_until = now + timedelta(minutes=45)
        charger = await db.get(Charger, schedule.charger_id)
        connector = await db.get(ChargerConnector, schedule.connector_id)
        offer = VerifiedOffer(
            user_id=request.user_id,
            request_id=request.id,
            station_id=schedule.station_id,
            station_name="Concurrent replay fixture",
            charger_id=charger.id,
            connector_id=connector.id,
            charger_code=charger.code,
            connector_number=connector.connector_number,
            offer_identity=f"replay-{key}",
            source_version=f"fixture-{key}",
            status="accepted",
            routing_source="fixture",
            route_distance_km=Decimal("1"),
            travel_minutes=1,
            arrival_at=now,
            charging_start_at=now,
            completion_at=now + timedelta(minutes=20),
            solver_payload={},
            evidence_payload={},
            expires_at=now - timedelta(minutes=1),
            accepted_at=now,
        )
        db.add(offer)
        await db.flush()
        proposal = VerifiedActionProposal(
            user_id=request.user_id,
            request_id=request.id,
            offer_id=offer.id,
            source_version=offer.source_version,
            status="committed",
            proposal_payload={"schedule_id": str(schedule.id)},
            committed_at=now,
        )
        db.add(proposal)
        await db.flush()
        offer_id, user_id = offer.id, request.user_id
        expected = (offer.id, proposal.id, schedule.id)
        await db.commit()

    first_locked = asyncio.Event()
    release_first = asyncio.Event()
    second_started = asyncio.Event()
    second_completed = asyncio.Event()

    async def accept(*, first: bool):
        async with AsyncSessionLocal() as db, db.begin():
            actor = await db.get(User, user_id)
            if not first:
                second_started.set()
            result = await VerifiedDecisionService(db).accept(offer_id, actor)
            identities = tuple(item.id for item in result)
            if first:
                first_locked.set()
                await release_first.wait()
            else:
                second_completed.set()
            return identities

    first = asyncio.create_task(accept(first=True))
    second = None
    try:
        await asyncio.wait_for(first_locked.wait(), timeout=5)
        second = asyncio.create_task(accept(first=False))
        await asyncio.wait_for(second_started.wait(), timeout=5)
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(second_completed.wait(), timeout=0.2)
    finally:
        release_first.set()
        tasks = [first] + ([second] if second is not None else [])
        results = await asyncio.wait_for(asyncio.gather(*tasks), timeout=5)
    assert results == [expected, expected]

    async with AsyncSessionLocal() as db:
        proposal_count = await db.scalar(
            select(func.count()).select_from(VerifiedActionProposal)
            .where(VerifiedActionProposal.offer_id == offer_id)
        )
        schedule_count = await db.scalar(
            select(func.count()).select_from(ChargingSchedule)
            .where(ChargingSchedule.request_id == request.id)
        )
        session_count = await db.scalar(
            select(func.count()).select_from(ChargingSession)
            .where(ChargingSession.schedule_id == expected[2])
        )
    assert (proposal_count, schedule_count, session_count) == (1, 1, 1)


def test_m8_migration_extends_m7_head_and_adds_reservation_audit() -> None:
    assert migration.down_revision == "f03600000009"
    assert migration.revision == "f03600000010"
    assert {
        "arrival_due_at",
        "hold_until",
        "released_at",
        "release_reason",
    } <= set(ChargingSchedule.__table__.columns.keys())
    constraints = {item.name for item in ChargingSchedule.__table__.constraints}
    assert "ck_charging_schedules_valid_schedule_hold_window" in constraints
    assert "ck_charging_schedules_schedule_release_audit_complete" in constraints
    assert ChargingSessionStatus.RELEASED.value == "released"


@pytest.mark.asyncio
async def test_hold_expiring_notification_is_persistent_and_deduplicated() -> None:
    now = datetime(2026, 8, 29, 8, tzinfo=UTC)
    schedule = SimpleNamespace(
        id=uuid.uuid4(),
        hold_until=now + timedelta(minutes=4),
    )
    user_id = uuid.uuid4()
    db = MagicMock()
    result = MagicMock()
    result.all.return_value = [(schedule, user_id)]
    db.execute = AsyncMock(return_value=result)
    service = ProactiveNotificationService(db)
    service.notifications = AsyncMock()
    service.notifications.create_from_facts.side_effect = [SimpleNamespace(), None]

    with patch(
        "src.services.proactive_notifications.utc_now",
        return_value=now,
    ):
        first = await service._notify_expiring_holds()
        second = await service._notify_expiring_holds()

    assert first == 1
    assert second == 0
    first_call = service.notifications.create_from_facts.await_args_list[0]
    assert first_call.kwargs["bundle"].event == "reservation_hold_expiring"
    assert first_call.kwargs["bundle"].facts["hold_until"] == schedule.hold_until.isoformat()


@pytest.mark.asyncio
async def test_schedule_reminder_is_rendered_from_facts() -> None:
    now = datetime(2026, 8, 29, 8, tzinfo=UTC)
    schedule = SimpleNamespace(
        id=uuid.uuid4(),
        station_id=uuid.uuid4(),
        arrival_due_at=now + timedelta(minutes=12),
        hold_until=now + timedelta(minutes=22),
        route_duration_minutes=Decimal("18"),
    )
    user_id = uuid.uuid4()
    db = MagicMock()
    result = MagicMock()
    result.all.return_value = [(schedule, user_id)]
    db.execute = AsyncMock(return_value=result)
    service = ProactiveNotificationService(db)
    service.notifications = AsyncMock()
    service.notifications.create_from_facts.return_value = SimpleNamespace()

    with patch(
        "src.services.proactive_notifications.utc_now",
        return_value=now,
    ):
        assert await service._notify_upcoming_schedules() == 1

    call = service.notifications.create_from_facts.await_args
    assert call.kwargs["bundle"].event == "schedule_start_reminder"
    assert call.kwargs["bundle"].facts["remaining_minutes"] == 12
    assert call.kwargs["bundle"].facts["travel_minutes"] == 18
    assert call.kwargs["bundle"].evidence["station_id"] == str(schedule.station_id)


@pytest.mark.asyncio
async def test_postgresql_network_lock_serializes_concurrent_verified_commits() -> None:
    if os.getenv("P036_TEST_MIGRATED_DATABASE") != "1":
        pytest.skip("requires the isolated fresh PostgreSQL service from CI")

    first_locked = asyncio.Event()
    release_first = asyncio.Event()
    second_locked = asyncio.Event()

    async def first_transaction() -> None:
        async with AsyncSessionLocal() as db, db.begin():
            await VerifiedDecisionService(db)._lock_network_state()
            first_locked.set()
            await release_first.wait()

    async def second_transaction() -> None:
        await first_locked.wait()
        async with AsyncSessionLocal() as db, db.begin():
            await VerifiedDecisionService(db)._lock_network_state()
            second_locked.set()

    first = asyncio.create_task(first_transaction())
    second = asyncio.create_task(second_transaction())
    await first_locked.wait()
    with pytest.raises(TimeoutError):
        await asyncio.wait_for(second_locked.wait(), timeout=0.2)
    release_first.set()
    await asyncio.wait_for(asyncio.gather(first, second), timeout=3)
    assert second_locked.is_set()


@pytest.mark.asyncio
async def test_postgresql_no_show_state_survives_restart_and_replay() -> None:
    if os.getenv("P036_TEST_MIGRATED_DATABASE") != "1":
        pytest.skip("requires the isolated fresh PostgreSQL service from CI")

    fixture_key = uuid.uuid4().hex[:12]
    now = datetime.now(UTC)
    await _create_postgresql_waiting_reservation(fixture_key, now)

    async with AsyncSessionLocal() as first_worker:
        assert await ChargingSessionService(first_worker).expire_missed_confirmed_schedules(now) == 1
        await first_worker.commit()

    async with AsyncSessionLocal() as restarted_worker:
        schedule = await restarted_worker.scalar(
            select(ChargingSchedule).where(ChargingSchedule.idempotency_key == f"m8-{fixture_key}")
        )
        assert schedule is not None
        session = await restarted_worker.scalar(
            select(ChargingSession).where(ChargingSession.schedule_id == schedule.id)
        )
        request = await restarted_worker.get(ChargingRequest, schedule.request_id)
        assert session is not None
        assert request is not None
        assert schedule.status is ChargingScheduleStatus.CANCELLED
        assert schedule.release_reason == "no_show"
        assert schedule.released_at == now
        assert session.status is ChargingSessionStatus.RELEASED
        assert session.plugged_at is None
        assert request.status is ChargingRequestStatus.WAITING
        assert (
            await ChargingSessionService(restarted_worker).expire_missed_confirmed_schedules(now + timedelta(minutes=1))
            == 0
        )


async def _create_postgresql_waiting_reservation(
    fixture_key: str,
    now: datetime,
) -> None:
    async with AsyncSessionLocal() as db:
        await seed_demo_network(db, environment="testing")
        station = await db.scalar(select(ChargingStation).where(ChargingStation.code == DEMO_STATION_CODE))
        vehicle_model = await db.scalar(
            select(VehicleModel)
            .where(VehicleModel.status == CatalogStatus.PUBLISHED)
            .order_by(VehicleModel.id)
            .limit(1)
        )
        assert station is not None
        assert vehicle_model is not None
        connector = await db.scalar(
            select(ChargerConnector)
            .join(Charger, Charger.id == ChargerConnector.charger_id)
            .where(Charger.station_id == station.id)
            .order_by(ChargerConnector.id)
            .limit(1)
        )
        assert connector is not None
        charger = await db.get(Charger, connector.charger_id)
        assert charger is not None

        user = User(
            email=f"m8-{fixture_key}@example.test",
            password_hash="test-only",
            full_name="M8 test resident",
        )
        db.add(user)
        await db.flush()
        vehicle = Vehicle(
            user_id=user.id,
            vehicle_model_id=vehicle_model.id,
            license_plate=f"M8-{fixture_key}",
            battery_capacity_kwh=vehicle_model.battery_capacity_kwh,
            max_charging_power_kw=Decimal("60"),
            connector_type=ConnectorType.CCS2,
            current_soc=Decimal("30"),
            charging_efficiency=Decimal("0.9000"),
            energy_consumption_kwh_per_100_km=Decimal("20"),
        )
        db.add(vehicle)
        await db.flush()
        request = ChargingRequest(
            user_id=user.id,
            vehicle_id=vehicle.id,
            current_soc=Decimal("30"),
            target_soc=Decimal("80"),
            required_energy_kwh=Decimal("30"),
            connector_capabilities=[{"connector_type": "ccs2", "max_power_kw": "60"}],
            earliest_start_time=now - timedelta(minutes=30),
            departure_time=now + timedelta(hours=2),
            status=ChargingRequestStatus.SCHEDULED,
        )
        db.add(request)
        await db.flush()
        schedule = ChargingSchedule(
            request_id=request.id,
            charger_id=charger.id,
            station_id=station.id,
            connector_id=connector.id,
            version=1,
            planned_start_time=now - timedelta(minutes=20),
            planned_end_time=now + timedelta(minutes=20),
            arrival_due_at=now - timedelta(minutes=20),
            hold_until=now - timedelta(minutes=5),
            expected_energy_kwh=Decimal("30"),
            expected_final_soc=Decimal("80"),
            status=ChargingScheduleStatus.CONFIRMED,
            optimization_method="verified_m3",
            optimization_reason={
                "offer_id": fixture_key,
                "allocation_fingerprint": fixture_key,
                "solver": {"test": "m8"},
            },
            idempotency_key=f"m8-{fixture_key}",
        )
        db.add(schedule)
        await db.flush()
        db.add(
            ChargingSession(
                request_id=request.id,
                schedule_id=schedule.id,
                station_id=station.id,
                charger_id=charger.id,
                connector_id=connector.id,
                vehicle_id=vehicle.id,
                status=ChargingSessionStatus.STARTING,
                target_soc=Decimal("80"),
                current_power_kw=Decimal("0"),
                delivered_energy_kwh=Decimal("0"),
                pricing_snapshot={"currency": "VND"},
                plug_in_event_id=f"reservation:{schedule.id}",
                session_source="schedule_reservation",
            )
        )
        await db.commit()
