import enum
import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Numeric,
    String,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.db.base import Base

if TYPE_CHECKING:
    from src.db.models.approval_request import ApprovalRequest
    from src.db.models.charger import Charger
    from src.db.models.charger_telemetry import ChargerTelemetry
    from src.db.models.charging_request import ChargingRequest
    from src.db.models.charging_schedule import ChargingSchedule
    from src.db.models.vehicle import Vehicle


class ChargingSessionStatus(str, enum.Enum):
    STARTING = "starting"
    RELEASED = "released"
    CHARGING = "charging"
    PAUSED = "paused"
    CHARGE_FINISHED = "charge_finished"
    UNPLUGGED = "unplugged"
    COMPLETED = "completed"  # legacy rows only; new flow uses charge_finished -> unplugged
    STOPPED = "stopped"
    FAILED = "failed"


class ChargingSession(Base):
    """Phiên sạc thực tế của một xe tại một cột sạc."""

    __tablename__ = "charging_sessions"

    __table_args__ = (
        CheckConstraint(
            "ended_at IS NULL OR started_at IS NULL OR ended_at > started_at",
            name="valid_session_window",
        ),
        CheckConstraint(
            "start_soc IS NULL OR (start_soc >= 0 AND start_soc <= 100)",
            name="start_soc_range",
        ),
        CheckConstraint(
            "end_soc IS NULL OR (end_soc >= 0 AND end_soc <= 100)",
            name="end_soc_range",
        ),
        CheckConstraint(
            "delivered_energy_kwh >= 0",
            name="delivered_energy_non_negative",
        ),
        CheckConstraint(
            "actual_cost IS NULL OR actual_cost >= 0",
            name="actual_cost_non_negative",
        ),
        CheckConstraint(
            "current_power_kw >= 0",
            name="current_power_non_negative",
        ),
        Index(
            "ix_charging_sessions_charger_status",
            "charger_id",
            "status",
        ),
        Index(
            "ix_charging_sessions_vehicle_status",
            "vehicle_id",
            "status",
        ),
        Index(
            "ix_charging_sessions_started_at",
            "started_at",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    request_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "charging_requests.id",
            ondelete="RESTRICT",
        ),
        nullable=True,
    )

    schedule_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "charging_schedules.id",
            ondelete="SET NULL",
        ),
        nullable=True,
    )

    charger_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "chargers.id",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )

    connector_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("charger_connectors.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    station_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("charging_stations.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    vehicle_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "vehicles.id",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )

    status: Mapped[ChargingSessionStatus] = mapped_column(
        Enum(
            ChargingSessionStatus,
            name="charging_session_status",
            values_callable=lambda enum_class: [
                item.value for item in enum_class
            ],
        ),
        nullable=False,
        default=ChargingSessionStatus.STARTING,
        server_default=ChargingSessionStatus.STARTING.value,
    )

    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    plugged_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    ended_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    start_soc: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 2),
        nullable=True,
    )

    end_soc: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 2),
        nullable=True,
    )

    current_soc: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    target_soc: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)

    current_power_kw: Mapped[Decimal] = mapped_column(
        Numeric(8, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default="0.00",
    )

    delivered_energy_kwh: Mapped[Decimal] = mapped_column(
        Numeric(12, 3),
        nullable=False,
        default=Decimal("0.000"),
        server_default="0.000",
    )

    actual_cost: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 2),
        nullable=True,
    )

    target_reached_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    charging_completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    unplugged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_meter_value_kwh: Mapped[Decimal | None] = mapped_column(Numeric(12, 3), nullable=True)
    last_meter_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    soc_source: Mapped[str] = mapped_column(String(20), nullable=False, default="estimated", server_default="estimated")
    energy_fee: Mapped[Decimal] = mapped_column(Numeric(14, 0), nullable=False, default=0, server_default="0")
    idle_fee: Mapped[Decimal] = mapped_column(Numeric(14, 0), nullable=False, default=0, server_default="0")
    total_amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 0), nullable=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="VND", server_default="VND")
    pricing_snapshot: Mapped[dict] = mapped_column(JSONB, nullable=False)
    plug_in_event_id: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    unplug_event_id: Mapped[str | None] = mapped_column(String(100), nullable=True, unique=True)
    session_source: Mapped[str] = mapped_column(String(30), nullable=False, default="simulator")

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

    charging_request: Mapped["ChargingRequest | None"] = relationship(
        back_populates="sessions",
    )

    schedule: Mapped["ChargingSchedule | None"] = relationship(
        back_populates="sessions",
    )

    charger: Mapped["Charger"] = relationship(
        back_populates="sessions",
    )

    vehicle: Mapped["Vehicle"] = relationship(
        back_populates="charging_sessions",
    )

    approval_requests: Mapped[list["ApprovalRequest"]] = relationship(
        back_populates="charging_session",
    )
    telemetry_records: Mapped[list["ChargerTelemetry"]] = relationship(
        back_populates="charging_session",
    )
