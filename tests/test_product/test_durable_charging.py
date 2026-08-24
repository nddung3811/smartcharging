from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import select

from src.product.persistence import ChargingSessionService, ReservationService
from src.product.persistence.models import UserNotificationRow
from tests.test_product.test_reservations import database_for, ready_offer


def checked_in_reservation(tmp_path: Path):
    database = database_for(tmp_path)
    now = datetime(2026, 8, 24, 8, 0, tzinfo=UTC)
    request, offer_id = ready_offer(database, now=now)
    reservation = ReservationService(database).create(
        driver_session_id="driver-one", request_id=request["request_id"], offer_id=offer_id,
        expected_request_version=request["version"], now=now,
    )
    checked_in = ReservationService(database).check_in(
        driver_session_id="driver-one", reservation_id=reservation["reservation_id"],
        expected_version=reservation["version"], now=now + timedelta(minutes=2),
    )
    return database, checked_in, now


def test_charging_session_survives_service_restart_and_deduplicates_observations(tmp_path: Path) -> None:
    database, reservation, now = checked_in_reservation(tmp_path)
    service = ChargingSessionService(database)
    created = service.start_from_reservation(
        driver_session_id="driver-one", reservation_id=reservation["reservation_id"], now=now + timedelta(minutes=3)
    )
    connected = service.observe(
        driver_session_id="driver-one", charging_session_id=created["charging_session_id"],
        source_event_id="observation-connect", status="CONNECTED", delivered_energy_kwh=0,
        power_kw=None, observed_at=now + timedelta(minutes=4), expected_version=created["version"],
    )
    charging = service.observe(
        driver_session_id="driver-one", charging_session_id=created["charging_session_id"],
        source_event_id="observation-charge", status="CHARGING", delivered_energy_kwh=0.25,
        power_kw=30, observed_at=now + timedelta(minutes=5), expected_version=connected["version"],
    )
    repeated = service.observe(
        driver_session_id="driver-one", charging_session_id=created["charging_session_id"],
        source_event_id="observation-charge", status="CHARGING", delivered_energy_kwh=0.5,
        power_kw=30, observed_at=now + timedelta(minutes=6), expected_version=charging["version"],
    )
    assert repeated == charging
    assert ChargingSessionService(database).active_for_driver(driver_session_id="driver-one") == charging
    assert charging["source_kind"] == "SIMULATION"
    assert charging["estimated_completion_at"] is not None
    with database.transaction() as session:
        types = {item.notification_type for item in session.scalars(select(UserNotificationRow))}
    assert {"CHARGING_CONNECTED", "CHARGING_STARTED"}.issubset(types)


def test_zero_remaining_energy_completes_session(tmp_path: Path) -> None:
    database, reservation, now = checked_in_reservation(tmp_path)
    service = ChargingSessionService(database)
    created = service.start_from_reservation(
        driver_session_id="driver-one", reservation_id=reservation["reservation_id"], now=now
    )
    connected = service.observe(
        driver_session_id="driver-one", charging_session_id=created["charging_session_id"],
        source_event_id="connect", status="CONNECTED", delivered_energy_kwh=0,
        power_kw=None, observed_at=now, expected_version=created["version"],
    )
    charging = service.observe(
        driver_session_id="driver-one", charging_session_id=created["charging_session_id"],
        source_event_id="charging", status="CHARGING", delivered_energy_kwh=0,
        power_kw=30, observed_at=now, expected_version=connected["version"],
    )
    completed = service.observe(
        driver_session_id="driver-one", charging_session_id=created["charging_session_id"],
        source_event_id="complete", status="CHARGING", delivered_energy_kwh=1,
        power_kw=0, observed_at=now + timedelta(minutes=2), expected_version=charging["version"],
    )
    assert completed["status"] == "COMPLETED"
    assert service.active_for_driver(driver_session_id="driver-one") is None
    with database.transaction() as session:
        assert "CHARGING_COMPLETED" in {
            item.notification_type for item in session.scalars(select(UserNotificationRow))
        }
