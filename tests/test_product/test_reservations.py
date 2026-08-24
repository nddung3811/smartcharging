from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import select

from src.product.persistence import DurableRequestService, ReservationError, ReservationService, database_from_url
from src.product.persistence.models import (
    OptimizationJobRow,
    OptimizationRunRow,
    OutboxEventRow,
    RecommendationOfferRow,
    UserNotificationRow,
)
from src.product.persistence.notifications import NotificationService
from src.product.persistence.outbox import OutboxService


def database_for(tmp_path: Path):
    database = database_from_url(f"sqlite:///{(tmp_path / 'reservations.db').as_posix()}", app_env="test")
    database.create_schema_for_test()
    return database


def ready_offer(database, *, now: datetime) -> tuple[dict, str]:
    request = DurableRequestService(database).create_request(
        driver_session_id="driver-one", utterance="Cần sạc", idempotency_key="reservation-request"
    )
    with database.transaction() as session:
        job = session.get(OptimizationJobRow, request["optimization"]["job_id"])
        assert job is not None
        job.status = "COMPLETED"
        run = OptimizationRunRow(
            run_id="run-one", job_id=job.job_id, request_id=request["request_id"], trigger_reason="TEST",
            network_snapshot_version="snapshot", input_snapshot={}, status="COMPLETED", objective_version="test", solver_metadata={}, started_at=now, completed_at=now,
        )
        session.add(run)
        session.add(RecommendationOfferRow(
            offer_id="offer-one", optimization_run_id=run.run_id, request_id=request["request_id"], station_id="station-one", charger_id="charger-one", rank=1,
            status="VERIFIED_FEASIBLE", source_version="snapshot", payload={"travel_time_min": 5}, expires_at=now + timedelta(minutes=5),
        ))
    return request, "offer-one"


def test_reservation_check_in_and_no_show_are_durable(tmp_path: Path) -> None:
    database = database_for(tmp_path)
    now = datetime(2026, 8, 24, 8, 0, tzinfo=UTC)
    request, offer_id = ready_offer(database, now=now)
    service = ReservationService(database)

    reservation = service.create(driver_session_id="driver-one", request_id=request["request_id"], offer_id=offer_id, expected_request_version=request["version"], now=now)
    assert reservation["status"] == "RESERVED"
    assert reservation["hold_until"] == "2026-08-24T08:15:00Z"
    with database.transaction() as session:
        assert len(list(session.scalars(select(UserNotificationRow)))) == 3
    assert NotificationService().activate_due(database, now=now + timedelta(minutes=5)) == 2
    checked_in = service.check_in(driver_session_id="driver-one", reservation_id=reservation["reservation_id"], expected_version=reservation["version"], now=now + timedelta(minutes=5))
    assert checked_in["status"] == "CHECKED_IN"
    assert service.expire_due(now=now + timedelta(hours=1)) == []


def test_expired_reservation_becomes_no_show_without_deleting_request(tmp_path: Path) -> None:
    database = database_for(tmp_path)
    now = datetime(2026, 8, 24, 8, 0, tzinfo=UTC)
    request, offer_id = ready_offer(database, now=now)
    reservation = ReservationService(database).create(driver_session_id="driver-one", request_id=request["request_id"], offer_id=offer_id, expected_request_version=request["version"], now=now)

    expired = ReservationService(database).expire_due(now=now + timedelta(minutes=15))
    assert expired == [{"reservation_id": reservation["reservation_id"], "request_id": request["request_id"]}]
    with pytest.raises(ReservationError, match="RESERVATION_NOT_ACTIVE"):
        ReservationService(database).check_in(driver_session_id="driver-one", reservation_id=reservation["reservation_id"], expected_version=reservation["version"], now=now + timedelta(minutes=16))
    assert DurableRequestService(database).get_request(request["request_id"]) is not None
    with database.transaction() as session:
        assert any(item.notification_type == "RESERVATION_NO_SHOW" for item in session.scalars(select(UserNotificationRow)))
        outbox = list(session.scalars(select(OutboxEventRow)))
        assert len(outbox) == 1
        assert outbox[0].payload["request_id"] == request["request_id"]


def test_cancel_is_durable_supersedes_reminders_and_dispatches_once(tmp_path: Path) -> None:
    database = database_for(tmp_path)
    now = datetime(2026, 8, 24, 8, 0, tzinfo=UTC)
    request, offer_id = ready_offer(database, now=now)
    reservations = ReservationService(database)
    reservation = reservations.create(
        driver_session_id="driver-one", request_id=request["request_id"], offer_id=offer_id,
        expected_request_version=request["version"], now=now,
    )

    cancelled = reservations.cancel(
        driver_session_id="driver-one", reservation_id=reservation["reservation_id"],
        expected_version=reservation["version"], now=now + timedelta(minutes=1),
    )
    assert cancelled["status"] == "CANCELLED"
    assert reservations.cancel(
        driver_session_id="driver-one", reservation_id=reservation["reservation_id"],
        expected_version=cancelled["version"], now=now + timedelta(minutes=2),
    )["status"] == "CANCELLED"
    handled: list[dict] = []
    dispatched = OutboxService().dispatch_due(
        database, now=now + timedelta(minutes=2), handler=handled.append,
    )
    assert dispatched == {"claimed": 1, "completed": 1, "failed": 0}
    assert handled[0]["reason"] == "RESERVATION_CANCELLED"
    assert OutboxService().dispatch_due(
        database, now=now + timedelta(minutes=3), handler=handled.append,
    )["claimed"] == 0
    with database.transaction() as session:
        statuses = {item.status for item in session.scalars(select(UserNotificationRow))}
        assert statuses == {"SUPERSEDED"}


def test_operator_can_extend_then_release_with_audit_and_reoptimization(tmp_path: Path) -> None:
    database = database_for(tmp_path)
    now = datetime(2026, 8, 24, 8, 0, tzinfo=UTC)
    request, offer_id = ready_offer(database, now=now)
    service = ReservationService(database)
    reservation = service.create(
        driver_session_id="driver-one", request_id=request["request_id"], offer_id=offer_id,
        expected_request_version=request["version"], now=now,
    )
    extended = service.operator_intervene(
        reservation_id=reservation["reservation_id"], action="EXTEND",
        expected_version=reservation["version"], reason="Tài xế đang đến", now=now,
    )
    assert extended["hold_until"] == "2026-08-24T08:25:00Z"
    released = service.operator_intervene(
        reservation_id=reservation["reservation_id"], action="RELEASE",
        expected_version=extended["version"], reason="Điều phối lại", now=now + timedelta(minutes=1),
    )
    assert released["status"] == "CANCELLED"
    with database.transaction() as session:
        assert session.scalar(select(OutboxEventRow)).payload["reason"] == "OPERATOR_RELEASED_RESERVATION"
