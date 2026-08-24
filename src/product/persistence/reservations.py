from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

from sqlalchemy import select, update

from src.product.persistence.models import (
    ProductRequestRow,
    RecommendationOfferRow,
    ReservationRow,
    utc_now,
)
from src.product.persistence.notifications import NotificationService
from src.product.persistence.outbox import OutboxService
from src.product.persistence.repositories import ConcurrentWriteError, ProductRepository

ACTIVE_RESERVATION_STATUSES = ("RESERVED", "CHECKED_IN")


class ReservationError(ValueError):
    pass


@dataclass(frozen=True)
class ReservationPolicy:
    hold_grace: timedelta = timedelta(minutes=10)


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _payload(row: ReservationRow) -> dict[str, Any]:
    return {
        "reservation_id": row.reservation_id,
        "request_id": row.request_id,
        "station_id": row.station_id,
        "charger_id": row.charger_id,
        "status": row.status,
        "version": row.version,
        "arrival_due_at": _utc(row.arrival_due_at).isoformat().replace("+00:00", "Z"),
        "hold_until": _utc(row.hold_until).isoformat().replace("+00:00", "Z"),
        "checked_in_at": None if row.checked_in_at is None else _utc(row.checked_in_at).isoformat().replace("+00:00", "Z"),
        "release_reason": row.release_reason,
        "source_version": row.source_version,
    }


class ReservationService:
    """Durable reservation commands. Optimizer ownership is never duplicated here."""

    def __init__(self, database, *, policy: ReservationPolicy = ReservationPolicy()) -> None:
        self.database = database
        self.policy = policy
        self.notifications = NotificationService()
        self.outbox = OutboxService()

    def create(
        self,
        *,
        driver_session_id: str,
        request_id: str,
        offer_id: str,
        expected_request_version: int,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        command_time = _utc(now or utc_now())
        with self.database.transaction() as session:
            request = session.get(ProductRequestRow, request_id)
            if request is None or request.driver_session_id != driver_session_id:
                raise ReservationError("REQUEST_NOT_FOUND")
            existing = session.scalar(
                select(ReservationRow).where(
                    ReservationRow.request_id == request_id,
                    ReservationRow.status.in_(ACTIVE_RESERVATION_STATUSES),
                )
            )
            if existing is not None:
                if existing.offer_id == offer_id:
                    return _payload(existing)
                raise ReservationError("ACTIVE_RESERVATION_EXISTS")
            if request.version != expected_request_version:
                raise ConcurrentWriteError("STALE_RESOURCE_VERSION")
            offer = session.get(RecommendationOfferRow, offer_id)
            if (
                offer is None
                or offer.request_id != request_id
                or offer.invalidated_at is not None
                or offer.expires_at is None
                or _utc(offer.expires_at) <= command_time
                or offer.status != "VERIFIED_FEASIBLE"
            ):
                raise ReservationError("OFFER_STALE")
            travel_minutes = max(1, int(round(float(offer.payload.get("travel_time_min", offer.payload.get("travel_minutes", 1))))))
            arrival_due_at = command_time + timedelta(minutes=travel_minutes)
            row = ReservationRow(
                reservation_id=str(uuid4()),
                request_id=request_id,
                driver_session_id=driver_session_id,
                offer_id=offer_id,
                station_id=offer.station_id,
                charger_id=offer.charger_id,
                status="RESERVED",
                arrival_due_at=arrival_due_at,
                hold_until=arrival_due_at + self.policy.hold_grace,
                source_version=offer.source_version,
                created_at=command_time,
                updated_at=command_time,
            )
            session.add(row)
            session.flush()
            self.notifications.schedule_reservation_reminders(session, row)
            projection = dict(request.projection)
            projection["reservation"] = _payload(row)
            updated = ProductRepository(session).update_request(
                request_id,
                expected_version=request.version,
                status="RESERVED",
                projection=projection,
            )
            ProductRepository(session).append_event(
                event_id=str(uuid4()),
                request_id=request_id,
                event_type="RESERVATION_CREATED",
                source="PRODUCT",
                payload={"reservation_id": row.reservation_id, "version": updated.version},
            )
            return _payload(row)

    def cancel(
        self,
        *,
        driver_session_id: str,
        reservation_id: str,
        expected_version: int,
        reason: str = "DRIVER_CANCELLED",
        now: datetime | None = None,
    ) -> dict[str, Any]:
        cancelled_at = _utc(now or utc_now())
        with self.database.transaction() as session:
            row = session.get(ReservationRow, reservation_id)
            if row is None or row.driver_session_id != driver_session_id:
                raise ReservationError("RESERVATION_NOT_FOUND")
            if row.status == "CANCELLED":
                return _payload(row)
            if row.status not in ACTIVE_RESERVATION_STATUSES:
                raise ReservationError("RESERVATION_NOT_ACTIVE")
            if row.version != expected_version:
                raise ConcurrentWriteError("STALE_RESOURCE_VERSION")
            row.status = "CANCELLED"
            row.version += 1
            row.released_at = cancelled_at
            row.release_reason = reason
            row.updated_at = cancelled_at
            self.notifications.supersede_reservation_reminders(session, row.reservation_id, now=cancelled_at)
            self._project_release(session, row, request_status="CANCELLED")
            ProductRepository(session).append_event(
                event_id=str(uuid4()), request_id=row.request_id, event_type="RESERVATION_CANCELLED",
                source="DRIVER", payload={"reservation_id": row.reservation_id, "reason": reason},
            )
            self._enqueue_reoptimization(session, row, reason="RESERVATION_CANCELLED", now=cancelled_at)
            return _payload(row)

    def operator_intervene(
        self,
        *,
        reservation_id: str,
        action: str,
        expected_version: int,
        reason: str,
        extension_minutes: int = 10,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        command_time = _utc(now or utc_now())
        with self.database.transaction() as session:
            row = session.get(ReservationRow, reservation_id)
            if row is None:
                raise ReservationError("RESERVATION_NOT_FOUND")
            if row.status not in ACTIVE_RESERVATION_STATUSES:
                raise ReservationError("RESERVATION_NOT_ACTIVE")
            if row.version != expected_version:
                raise ConcurrentWriteError("STALE_RESOURCE_VERSION")
            if action == "EXTEND":
                row.hold_until = max(_utc(row.hold_until), command_time) + timedelta(
                    minutes=min(max(extension_minutes, 1), 30)
                )
                self.notifications.supersede_reservation_reminders(
                    session, row.reservation_id, now=command_time
                )
                self.notifications.schedule_reservation_reminders(session, row)
                self.notifications.reservation_update(
                    session, row, notification_type="RESERVATION_EXTENDED", now=command_time
                )
                event_type = "RESERVATION_EXTENDED"
            elif action == "RELEASE":
                row.status = "CANCELLED"
                row.released_at = command_time
                row.release_reason = reason
                self.notifications.supersede_reservation_reminders(
                    session, row.reservation_id, now=command_time
                )
                self.notifications.reservation_update(
                    session, row, notification_type="RESERVATION_RELEASED", now=command_time
                )
                event_type = "RESERVATION_RELEASED_BY_OPERATOR"
            else:
                raise ReservationError("INVALID_RESERVATION_ACTION")
            row.version += 1
            row.updated_at = command_time
            self._project_release(
                session, row, request_status="CANCELLED" if action == "RELEASE" else row.status
            )
            ProductRepository(session).append_event(
                event_id=str(uuid4()), request_id=row.request_id, event_type=event_type,
                source="OPERATOR", payload={
                    "reservation_id": row.reservation_id, "reason": reason,
                    "extension_minutes": extension_minutes if action == "EXTEND" else None,
                    "version": row.version,
                },
            )
            if action == "RELEASE":
                self._enqueue_reoptimization(
                    session, row, reason="OPERATOR_RELEASED_RESERVATION", now=command_time
                )
            return _payload(row)

    def check_in(self, *, driver_session_id: str, reservation_id: str, expected_version: int, now: datetime | None = None) -> dict[str, Any]:
        checked_at = _utc(now or utc_now())
        with self.database.transaction() as session:
            row = session.get(ReservationRow, reservation_id)
            if row is None or row.driver_session_id != driver_session_id:
                raise ReservationError("RESERVATION_NOT_FOUND")
            if row.status != "RESERVED":
                raise ReservationError("RESERVATION_NOT_ACTIVE")
            if row.version != expected_version:
                raise ConcurrentWriteError("STALE_RESOURCE_VERSION")
            if checked_at >= _utc(row.hold_until):
                raise ReservationError("RESERVATION_HOLD_EXPIRED")
            row.status = "CHECKED_IN"
            row.checked_in_at = checked_at
            row.version += 1
            row.updated_at = checked_at
            self.notifications.supersede_reservation_reminders(session, row.reservation_id, now=checked_at)
            request = session.get(ProductRequestRow, row.request_id)
            if request is not None:
                projection = dict(request.projection)
                projection["reservation"] = _payload(row)
                request.projection = projection
                request.version += 1
                request.updated_at = checked_at
            ProductRepository(session).append_event(
                event_id=str(uuid4()), request_id=row.request_id, event_type="RESERVATION_CHECKED_IN", source="DRIVER",
                payload={"reservation_id": row.reservation_id, "version": row.version},
            )
            return _payload(row)

    def expire_due(self, *, now: datetime | None = None) -> list[dict[str, Any]]:
        expired_at = _utc(now or utc_now())
        expired: list[dict[str, Any]] = []
        with self.database.transaction() as session:
            rows = list(session.scalars(select(ReservationRow).where(ReservationRow.status == "RESERVED", ReservationRow.hold_until <= expired_at)))
            repository = ProductRepository(session)
            for row in rows:
                result = session.execute(
                    update(ReservationRow).where(ReservationRow.reservation_id == row.reservation_id, ReservationRow.version == row.version, ReservationRow.status == "RESERVED").values(status="NO_SHOW", version=row.version + 1, released_at=expired_at, release_reason="CHECK_IN_DEADLINE_EXPIRED", updated_at=expired_at)
                )
                if result.rowcount != 1:
                    continue
                self.notifications.no_show(session, row, now=expired_at)
                request = session.get(ProductRequestRow, row.request_id)
                if request is not None:
                    projection = dict(request.projection)
                    projection["reservation"] = {
                        **_payload(row),
                        "status": "NO_SHOW",
                        "version": row.version + 1,
                        "release_reason": "CHECK_IN_DEADLINE_EXPIRED",
                    }
                    request.projection = projection
                    request.status = "NO_SHOW"
                    request.version += 1
                    request.updated_at = expired_at
                repository.append_event(event_id=str(uuid4()), request_id=row.request_id, event_type="RESERVATION_NO_SHOW", source="SCHEDULER", payload={"reservation_id": row.reservation_id, "reason": "CHECK_IN_DEADLINE_EXPIRED"})
                self._enqueue_reoptimization(session, row, reason="RESERVATION_NO_SHOW", now=expired_at)
                expired.append({"reservation_id": row.reservation_id, "request_id": row.request_id})
        return expired

    @staticmethod
    def _project_release(session, row: ReservationRow, *, request_status: str) -> None:
        request = session.get(ProductRequestRow, row.request_id)
        if request is None:
            return
        projection = dict(request.projection)
        projection["reservation"] = _payload(row)
        request.projection = projection
        request.status = request_status
        request.version += 1
        request.updated_at = row.updated_at

    def _enqueue_reoptimization(self, session, row: ReservationRow, *, reason: str, now: datetime) -> None:
        self.outbox.enqueue(
            session,
            event_type="REQUEST_REOPTIMIZATION_REQUIRED",
            aggregate_type="RESERVATION",
            aggregate_id=row.reservation_id,
            payload={"request_id": row.request_id, "reason": reason},
            deduplication_key=f"reservation-reoptimization:{row.reservation_id}:{reason}",
            available_at=now,
        )
