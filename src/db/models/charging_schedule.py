import enum
import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.db.base import Base

if TYPE_CHECKING:
    from src.db.models.charger import Charger
    from src.db.models.charging_request import ChargingRequest
    from src.db.models.charging_session import ChargingSession
    from src.db.models.schedule_slot import ScheduleSlot


class ChargingScheduleStatus(str, enum.Enum):
    """Trạng thái của một phiên bản lịch sạc."""

    PROPOSED = "proposed"
    CONFIRMED = "confirmed"
    ACTIVE = "active"
    COMPLETED = "completed"
    SUPERSEDED = "superseded"
    CANCELLED = "cancelled"


VERIFIED_OPTIMIZATION_METHOD = "verified_m3"


class ChargingSchedule(Base):
    """Một phương án lập lịch cho yêu cầu sạc."""

    __tablename__ = "charging_schedules"

    __table_args__ = (
        CheckConstraint(
            "version > 0",
            name="version_positive",
        ),
        CheckConstraint(
            "planned_end_time > planned_start_time",
            name="valid_schedule_window",
        ),
        CheckConstraint(
            "hold_until > arrival_due_at",
            name="valid_schedule_hold_window",
        ),
        CheckConstraint(
            "(released_at IS NULL AND release_reason IS NULL) OR "
            "(released_at IS NOT NULL AND release_reason IS NOT NULL)",
            name="schedule_release_audit_complete",
        ),
        CheckConstraint(
            "expected_energy_kwh > 0",
            name="expected_energy_positive",
        ),
        CheckConstraint(
            "expected_final_soc > 0 "
            "AND expected_final_soc <= 100",
            name="expected_final_soc_range",
        ),
        CheckConstraint(
            "expected_cost IS NULL OR expected_cost >= 0",
            name="expected_cost_non_negative",
        ),
        UniqueConstraint(
            "request_id",
            "version",
            name="uq_charging_schedules_request_version",
        ),
        UniqueConstraint(
            "request_id",
            "idempotency_key",
            name="uq_charging_schedules_request_idempotency_key",
        ),
        Index(
            "ix_charging_schedules_charger_window",
            "charger_id",
            "planned_start_time",
            "planned_end_time",
        ),
        Index(
            "ix_charging_schedules_request_status",
            "request_id",
            "status",
        ),
        Index(
            "ix_charging_schedules_status_start_time",
            "status",
            "planned_start_time",
        ),
        Index(
            "ix_charging_schedules_status_hold_until",
            "status",
            "hold_until",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    request_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "charging_requests.id",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )

    charger_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "chargers.id",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )

    station_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("charging_stations.id", ondelete="RESTRICT"), nullable=False, index=True
    )

    connector_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("charger_connectors.id", ondelete="RESTRICT"), nullable=False, index=True
    )

    route_distance_km: Mapped[Decimal | None] = mapped_column(Numeric(9, 2), nullable=True)
    route_duration_minutes: Mapped[Decimal | None] = mapped_column(Numeric(9, 2), nullable=True)
    route_source: Mapped[str | None] = mapped_column(String(30), nullable=True)

    version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default="1",
    )

    planned_start_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    planned_end_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    arrival_due_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    hold_until: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    released_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    release_reason: Mapped[str | None] = mapped_column(
        String(40),
        nullable=True,
    )

    expected_energy_kwh: Mapped[Decimal] = mapped_column(
        Numeric(10, 3),
        nullable=False,
    )

    expected_final_soc: Mapped[Decimal] = mapped_column(
        Numeric(5, 2),
        nullable=False,
    )

    expected_cost: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 2),
        nullable=True,
    )

    status: Mapped[ChargingScheduleStatus] = mapped_column(
        Enum(
            ChargingScheduleStatus,
            name="charging_schedule_status",
            values_callable=lambda enum_class: [
                item.value for item in enum_class
            ],
        ),
        nullable=False,
    )

    optimization_method: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )

    optimization_reason: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB,
        nullable=True,
    )

    idempotency_key: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    charging_request: Mapped["ChargingRequest"] = relationship(
        back_populates="schedules",
    )

    charger: Mapped["Charger"] = relationship(
        back_populates="schedules",
    )

    slots: Mapped[list["ScheduleSlot"]] = relationship(
        back_populates="schedule",
        cascade="all, delete-orphan",
        order_by="ScheduleSlot.sequence_number",
    )

    sessions: Mapped[list["ChargingSession"]] = relationship(
        back_populates="schedule",
    )
