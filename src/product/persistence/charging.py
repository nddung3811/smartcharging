from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from src.product.persistence.models import (
    ChargingObservationRow,
    ChargingSessionRow,
    ProductRequestRow,
    ReservationRow,
    utc_now,
)
from src.product.persistence.notifications import NotificationService
from src.product.persistence.repositories import ConcurrentWriteError, ProductRepository

ACTIVE_CHARGING_STATUSES = ("WAITING_FOR_CONNECTION", "CONNECTED", "CHARGING", "PAUSED")
ALLOWED_SOURCE_KINDS = ("SIMULATION", "TELEMETRY")
ALLOWED_TRANSITIONS = {
    "WAITING_FOR_CONNECTION": {"CONNECTED", "CANCELLED"},
    "CONNECTED": {"CHARGING", "CANCELLED", "FAULTED"},
    "CHARGING": {"CHARGING", "PAUSED", "COMPLETED", "FAULTED", "CANCELLED"},
    "PAUSED": {"CHARGING", "FAULTED", "CANCELLED"},
}


class ChargingSessionError(ValueError):
    pass


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _iso(value: datetime | None) -> str | None:
    return None if value is None else _utc(value).isoformat().replace("+00:00", "Z")


def _payload(row: ChargingSessionRow) -> dict[str, Any]:
    return {
        "charging_session_id": row.charging_session_id,
        "reservation_id": row.reservation_id,
        "request_id": row.request_id,
        "station_id": row.station_id,
        "charger_id": row.charger_id,
        "connector_type": row.connector_type,
        "status": row.status,
        "version": row.version,
        "source_kind": row.source_kind,
        "required_energy_kwh": row.required_energy_kwh,
        "delivered_energy_kwh": row.delivered_energy_kwh,
        "remaining_energy_kwh": row.remaining_energy_kwh,
        "current_power_kw": row.current_power_kw,
        "started_at": _iso(row.started_at),
        "last_observed_at": _iso(row.last_observed_at),
        "estimated_completion_at": _iso(row.estimated_completion_at),
        "completed_at": _iso(row.completed_at),
        "eta_reason_code": row.eta_reason_code,
        "eta_confidence": row.eta_confidence,
    }


class ChargingSessionService:
    def __init__(self, database) -> None:
        self.database = database
        self.notifications = NotificationService()

    def start_from_reservation(
        self,
        *,
        driver_session_id: str,
        reservation_id: str,
        source_kind: str = "SIMULATION",
        now: datetime | None = None,
    ) -> dict[str, Any]:
        if source_kind not in ALLOWED_SOURCE_KINDS:
            raise ChargingSessionError("INVALID_CHARGING_SOURCE")
        command_time = _utc(now or utc_now())
        with self.database.transaction() as session:
            reservation = session.get(ReservationRow, reservation_id)
            if reservation is None or reservation.driver_session_id != driver_session_id:
                raise ChargingSessionError("RESERVATION_NOT_FOUND")
            existing = session.scalar(
                select(ChargingSessionRow).where(ChargingSessionRow.reservation_id == reservation_id)
            )
            if existing is not None:
                return _payload(existing)
            if reservation.status != "CHECKED_IN":
                raise ChargingSessionError("RESERVATION_NOT_CHECKED_IN")
            request = session.get(ProductRequestRow, reservation.request_id)
            canonical = dict(request.projection).get("canonical_request", {}) if request else {}
            required = float(canonical.get("required_energy_kwh") or 1.0)
            row = ChargingSessionRow(
                charging_session_id=str(uuid4()), reservation_id=reservation.reservation_id,
                request_id=reservation.request_id, driver_session_id=driver_session_id,
                station_id=reservation.station_id, charger_id=reservation.charger_id,
                connector_type=canonical.get("connector_type"), status="WAITING_FOR_CONNECTION",
                source_kind=source_kind, required_energy_kwh=required,
                delivered_energy_kwh=0.0, remaining_energy_kwh=required,
                created_at=command_time, updated_at=command_time,
            )
            session.add(row)
            reservation.status = "CONSUMED"
            reservation.version += 1
            reservation.updated_at = command_time
            session.flush()
            self._project(session, row, request_status="ACTIVE_CHARGING")
            ProductRepository(session).append_event(
                event_id=str(uuid4()), request_id=row.request_id, event_type="CHARGING_SESSION_CREATED",
                source="RUNTIME", payload={"charging_session_id": row.charging_session_id, "source_kind": source_kind},
            )
            return _payload(row)

    def observe(
        self,
        *,
        driver_session_id: str,
        charging_session_id: str,
        source_event_id: str,
        status: str,
        delivered_energy_kwh: float,
        power_kw: float | None,
        observed_at: datetime | None = None,
        expected_version: int,
    ) -> dict[str, Any]:
        at = _utc(observed_at or utc_now())
        with self.database.transaction() as session:
            row = session.get(ChargingSessionRow, charging_session_id)
            if row is None or row.driver_session_id != driver_session_id:
                raise ChargingSessionError("CHARGING_SESSION_NOT_FOUND")
            duplicate = session.scalar(
                select(ChargingObservationRow).where(
                    ChargingObservationRow.charging_session_id == charging_session_id,
                    ChargingObservationRow.source_event_id == source_event_id,
                )
            )
            if duplicate is not None:
                return _payload(row)
            if row.version != expected_version:
                raise ConcurrentWriteError("STALE_RESOURCE_VERSION")
            if status not in ALLOWED_TRANSITIONS.get(row.status, set()):
                raise ChargingSessionError("INVALID_CHARGING_TRANSITION")
            delivered = min(row.required_energy_kwh, max(row.delivered_energy_kwh, float(delivered_energy_kwh)))
            remaining = max(0.0, row.required_energy_kwh - delivered)
            effective_status = "COMPLETED" if remaining <= 0.001 else status
            previous_eta = row.estimated_completion_at
            eta = at + timedelta(hours=remaining / power_kw) if power_kw and power_kw > 0 and remaining > 0 else None
            observation = ChargingObservationRow(
                observation_id=str(uuid4()), charging_session_id=row.charging_session_id,
                source_event_id=source_event_id, observed_at=at, delivered_energy_kwh=delivered,
                remaining_energy_kwh=remaining, power_kw=power_kw, charger_status=effective_status,
                source_kind=row.source_kind, provenance={"schema_version": "charging-observation-v1"},
            )
            try:
                with session.begin_nested():
                    session.add(observation)
                    session.flush()
            except IntegrityError:
                return _payload(row)
            row.status = effective_status
            row.delivered_energy_kwh = delivered
            row.remaining_energy_kwh = remaining
            row.current_power_kw = power_kw
            row.last_observed_at = at
            row.estimated_completion_at = eta
            row.eta_confidence = "ESTIMATED" if eta else None
            row.eta_reason_code = self._eta_reason(previous_eta, eta)
            row.started_at = row.started_at or (at if effective_status == "CHARGING" else None)
            row.completed_at = at if effective_status == "COMPLETED" else row.completed_at
            row.version += 1
            row.updated_at = at
            self.notifications.charging_update(session, row, now=at)
            self._project(session, row, request_status="COMPLETED" if effective_status == "COMPLETED" else "ACTIVE_CHARGING")
            ProductRepository(session).append_event(
                event_id=str(uuid4()), request_id=row.request_id, event_type=f"CHARGING_{effective_status}",
                source="RUNTIME", payload={"charging_session_id": row.charging_session_id, "version": row.version, "source_event_id": source_event_id},
            )
            return _payload(row)

    def active_for_driver(self, *, driver_session_id: str) -> dict[str, Any] | None:
        with self.database.transaction() as session:
            row = session.scalar(
                select(ChargingSessionRow).where(
                    ChargingSessionRow.driver_session_id == driver_session_id,
                    ChargingSessionRow.status.in_(ACTIVE_CHARGING_STATUSES),
                ).order_by(ChargingSessionRow.updated_at.desc())
            )
            return None if row is None else _payload(row)

    @staticmethod
    def _eta_reason(previous: datetime | None, current: datetime | None) -> str | None:
        if previous is None or current is None:
            return "INITIAL_ESTIMATE" if current else "POWER_UNAVAILABLE"
        delta = (_utc(current) - _utc(previous)).total_seconds() / 60
        if delta >= 3:
            return "ESTIMATE_DELAYED"
        if delta <= -3:
            return "ESTIMATE_IMPROVED"
        return "ESTIMATE_STABLE"

    @staticmethod
    def _project(session, row: ChargingSessionRow, *, request_status: str) -> None:
        request = session.get(ProductRequestRow, row.request_id)
        if request is None:
            return
        projection = dict(request.projection)
        projection["charging_session"] = _payload(row)
        reservation = session.get(ReservationRow, row.reservation_id)
        if reservation is not None:
            projection["reservation"] = {
                **dict(projection.get("reservation") or {}),
                "status": reservation.status,
                "version": reservation.version,
            }
        request.projection = projection
        request.status = request_status
        request.version += 1
        request.updated_at = row.updated_at
