from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from src.product.notification_renderer import live_notification_completion, render_notification
from src.product.persistence.models import ChargingSessionRow, ReservationRow, UserNotificationRow, utc_now


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _copy(notification_type: str, facts: dict[str, Any]) -> tuple[str, str]:
    station = str(facts.get("station_name") or facts.get("station_id") or "trạm đã chọn")
    if notification_type == "RESERVATION_REMINDER":
        return "Sắp đến giờ có mặt", f"Bạn vui lòng đến {station} đúng giờ để giữ chỗ sạc."
    if notification_type == "RESERVATION_DUE":
        return "Đã đến giờ dự kiến", f"Bạn đã có thể check-in tại {station}."
    if notification_type == "RESERVATION_EXPIRING":
        return "Sắp hết thời gian giữ chỗ", f"Bạn còn ít thời gian để check-in tại {station}."
    if notification_type == "RESERVATION_NO_SHOW":
        return "Đã hết thời gian giữ chỗ", f"Chỗ sạc tại {station} đã được giải phóng vì chưa có check-in."
    if notification_type == "RESERVATION_EXTENDED":
        return "Đã gia hạn thời gian giữ chỗ", f"Người vận hành đã gia hạn thời gian check-in tại {station}."
    if notification_type == "RESERVATION_RELEASED":
        return "Giữ chỗ đã được giải phóng", f"Chỗ sạc tại {station} đã được giải phóng và yêu cầu đang được điều phối lại."
    charging_copy = {
        "CHARGING_CONNECTED": ("Đã kết nối bộ sạc", f"Xe đã kết nối với bộ sạc tại {station}."),
        "CHARGING_STARTED": ("Đã bắt đầu sạc", "Tiến trình và thời gian hoàn tất sẽ được cập nhật tự động."),
        "CHARGING_SOON_COMPLETE": ("Sắp sạc xong", "Phiên sạc đang ở giai đoạn cuối. Bạn có thể chuẩn bị quay lại xe."),
        "CHARGING_COMPLETED": ("Đã sạc xong", "Nhu cầu năng lượng của phiên sạc đã hoàn tất."),
        "CHARGING_ETA_CHANGED": (
            "Thời gian sạc xong đã thay đổi",
            str(facts.get("reason_text") or "ETA đã được tính lại từ dữ liệu công suất mới nhất."),
        ),
        "CHARGING_PAUSED": ("Phiên sạc tạm dừng", "Phiên sạc vừa bị gián đoạn và đang chờ tiếp tục."),
        "CHARGING_FAULTED": ("Phiên sạc cần chú ý", "Bộ sạc vừa báo lỗi. Dữ liệu phiên sạc đã được giữ lại."),
    }
    if notification_type in charging_copy:
        return charging_copy[notification_type]
    return "Cập nhật yêu cầu sạc", "Yêu cầu sạc của bạn vừa có thay đổi."


class NotificationService:
    """Durable in-app notifications; rendering is deterministic by default."""

    def __init__(self) -> None:
        self.live_completion = live_notification_completion()

    def schedule_reservation_reminders(self, session, reservation: ReservationRow) -> None:
        marks = (
            ("RESERVATION_REMINDER", reservation.arrival_due_at - timedelta(minutes=15), "INFO"),
            ("RESERVATION_REMINDER", reservation.arrival_due_at - timedelta(minutes=5), "INFO"),
            ("RESERVATION_DUE", reservation.arrival_due_at, "INFO"),
            ("RESERVATION_EXPIRING", reservation.hold_until - timedelta(minutes=5), "WARNING"),
        )
        for notification_type, scheduled_for, severity in marks:
            if _utc(scheduled_for) < _utc(reservation.created_at):
                continue
            self._insert(session, reservation, notification_type, severity, scheduled_for)

    def no_show(self, session, reservation: ReservationRow, *, now: datetime) -> None:
        self._insert(session, reservation, "RESERVATION_NO_SHOW", "WARNING", now, immediate=True)

    def reservation_update(
        self, session, reservation: ReservationRow, *, notification_type: str, now: datetime
    ) -> None:
        self._insert(session, reservation, notification_type, "INFO", now, immediate=True)

    def charging_update(self, session, charging: ChargingSessionRow, *, now: datetime) -> None:
        types: list[tuple[str, str]] = []
        if charging.status == "CONNECTED":
            types.append(("CHARGING_CONNECTED", "INFO"))
        elif charging.status == "CHARGING" and charging.started_at == now:
            types.append(("CHARGING_STARTED", "INFO"))
        elif charging.status == "COMPLETED":
            types.append(("CHARGING_COMPLETED", "SUCCESS"))
        elif charging.status in {"PAUSED", "FAULTED"}:
            types.append((f"CHARGING_{charging.status}", "WARNING"))
        if charging.eta_reason_code in {"ESTIMATE_DELAYED", "ESTIMATE_IMPROVED"}:
            types.append(("CHARGING_ETA_CHANGED", "INFO"))
        if charging.status == "CHARGING" and (
            charging.remaining_energy_kwh <= charging.required_energy_kwh * 0.1
            or (
                charging.estimated_completion_at is not None
                and _utc(charging.estimated_completion_at) <= _utc(now) + timedelta(minutes=15)
            )
        ):
            types.append(("CHARGING_SOON_COMPLETE", "INFO"))
        for notification_type, severity in types:
            self._insert_charging(session, charging, notification_type, severity, now)

    def activate_due(self, database, *, now: datetime | None = None) -> int:
        current = _utc(now or utc_now())
        with database.transaction() as session:
            result = session.execute(
                update(UserNotificationRow)
                .where(UserNotificationRow.status == "SCHEDULED", UserNotificationRow.scheduled_for <= current)
                .values(status="UNREAD", updated_at=current)
            )
            return result.rowcount or 0

    def list_for_driver(self, database, *, driver_session_id: str, unread_only: bool = False) -> list[dict[str, Any]]:
        now = _utc(utc_now())
        with database.transaction() as session:
            statement = select(UserNotificationRow).where(
                UserNotificationRow.driver_session_id == driver_session_id,
                UserNotificationRow.status.in_(("UNREAD", "READ")),
                (UserNotificationRow.scheduled_for.is_(None) | (UserNotificationRow.scheduled_for <= now)),
            )
            if unread_only:
                statement = statement.where(UserNotificationRow.status == "UNREAD")
            return [self._payload(row) for row in session.scalars(statement.order_by(UserNotificationRow.created_at.desc()))]

    def mark_read(self, database, *, driver_session_id: str, notification_id: str) -> dict[str, Any] | None:
        now = _utc(utc_now())
        with database.transaction() as session:
            row = session.get(UserNotificationRow, notification_id)
            if row is None or row.driver_session_id != driver_session_id or row.status not in {"UNREAD", "READ"}:
                return None
            if row.status == "UNREAD":
                row.status = "READ"
                row.read_at = now
                row.updated_at = now
            return self._payload(row)

    @staticmethod
    def _payload(row: UserNotificationRow) -> dict[str, Any]:
        return {
            "notification_id": row.notification_id,
            "type": row.notification_type,
            "severity": row.severity,
            "status": row.status,
            "title": row.title,
            "body": row.body,
            "action": dict(row.action_payload),
            "render_mode": row.render_mode,
            "scheduled_for": None if row.scheduled_for is None else _utc(row.scheduled_for).isoformat().replace("+00:00", "Z"),
        }

    def _insert(
        self,
        session,
        reservation: ReservationRow,
        notification_type: str,
        severity: str,
        scheduled_for: datetime,
        *,
        immediate: bool = False,
    ) -> None:
        facts = {"station_id": reservation.station_id, "reservation_id": reservation.reservation_id}
        title, body = _copy(notification_type, facts)
        title, body, render_mode = render_notification(
            title=title, body=body, facts=facts, live_completion=self.live_completion
        )
        key = f"reservation:{reservation.reservation_id}:{notification_type}:{_utc(scheduled_for).isoformat()}"
        row = UserNotificationRow(
            notification_id=str(uuid4()), driver_session_id=reservation.driver_session_id, request_id=reservation.request_id,
            reservation_id=reservation.reservation_id, notification_type=notification_type, severity=severity,
            status="UNREAD" if immediate else "SCHEDULED", title=title, body=body, action_payload={"reservation_id": reservation.reservation_id},
            fact_bundle=facts, evidence_refs=[f"reservation:{reservation.reservation_id}"], render_mode=render_mode,
            deduplication_key=key, scheduled_for=_utc(scheduled_for),
        )
        try:
            with session.begin_nested():
                session.add(row)
                session.flush()
        except IntegrityError:
            pass

    def _insert_charging(
        self,
        session,
        charging: ChargingSessionRow,
        notification_type: str,
        severity: str,
        now: datetime,
    ) -> None:
        facts = {
            "station_id": charging.station_id,
            "charging_session_id": charging.charging_session_id,
            "estimated_completion_at": None
            if charging.estimated_completion_at is None
            else _utc(charging.estimated_completion_at).isoformat(),
            "eta_reason_code": charging.eta_reason_code,
            "reason_text": "Công suất khả dụng thay đổi nên thời gian hoàn tất đã được tính lại.",
        }
        title, body = _copy(notification_type, facts)
        title, body, render_mode = render_notification(
            title=title, body=body, facts=facts, live_completion=self.live_completion
        )
        version_key = charging.version if notification_type == "CHARGING_ETA_CHANGED" else notification_type
        row = UserNotificationRow(
            notification_id=str(uuid4()),
            driver_session_id=charging.driver_session_id,
            request_id=charging.request_id,
            reservation_id=charging.reservation_id,
            charging_session_id=charging.charging_session_id,
            notification_type=notification_type,
            severity=severity,
            status="UNREAD",
            title=title,
            body=body,
            action_payload={"charging_session_id": charging.charging_session_id},
            fact_bundle=facts,
            evidence_refs=[f"charging-session:{charging.charging_session_id}:v{charging.version}"],
            render_mode=render_mode,
            deduplication_key=f"charging:{charging.charging_session_id}:{notification_type}:{version_key}",
            scheduled_for=now,
        )
        try:
            with session.begin_nested():
                session.add(row)
                session.flush()
        except IntegrityError:
            pass

    def supersede_reservation_reminders(self, session, reservation_id: str, *, now: datetime) -> int:
        result = session.execute(
            update(UserNotificationRow)
            .where(UserNotificationRow.reservation_id == reservation_id, UserNotificationRow.status == "SCHEDULED")
            .values(status="SUPERSEDED", updated_at=now)
        )
        return result.rowcount or 0
