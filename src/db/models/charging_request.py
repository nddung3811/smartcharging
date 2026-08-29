import enum
import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.db.base import Base

if TYPE_CHECKING:
    from src.db.models.charging_schedule import ChargingSchedule
    from src.db.models.charging_session import ChargingSession
    from src.db.models.user import User
    from src.db.models.vehicle import Vehicle


class ChargingRequestStatus(str, enum.Enum):
    """Trạng thái xử lý của yêu cầu sạc."""

    PENDING = "pending"
    SCHEDULED = "scheduled"
    WAITING = "waiting"
    CHARGING = "charging"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    INFEASIBLE = "infeasible"


class ChargingRequestSource(str, enum.Enum):
    """Nguồn tạo yêu cầu sạc."""

    FORM = "form"
    CHAT = "chat"
    OPERATOR = "operator"
    SYSTEM = "system"


class ChargingRequest(Base):
    """Yêu cầu sạc do cư dân hoặc hệ thống tạo."""

    __tablename__ = "charging_requests"

    __table_args__ = (
        CheckConstraint(
            "current_soc >= 0 AND current_soc <= 100",
            name="current_soc_range",
        ),
        CheckConstraint(
            "target_soc > 0 AND target_soc <= 100",
            name="target_soc_range",
        ),
        CheckConstraint(
            "target_soc > current_soc",
            name="target_soc_greater_than_current",
        ),
        CheckConstraint(
            "required_energy_kwh IS NULL "
            "OR required_energy_kwh > 0",
            name="required_energy_positive",
        ),
        CheckConstraint(
            "departure_time > earliest_start_time",
            name="valid_charging_window",
        ),
        CheckConstraint(
            "priority >= 0",
            name="priority_non_negative",
        ),
        CheckConstraint(
            "max_search_radius_km > 0 AND max_search_radius_km <= 10",
            name="charging_request_max_search_radius_range",
        ),
        Index(
            "ix_charging_requests_user_status",
            "user_id",
            "status",
        ),
        Index(
            "ix_charging_requests_vehicle_status",
            "vehicle_id",
            "status",
        ),
        Index(
            "ix_charging_requests_departure_time",
            "departure_time",
        ),
        Index(
            "uq_charging_requests_user_idempotency_key",
            "user_id",
            "idempotency_key",
            unique=True,
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "users.id",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )

    vehicle_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "vehicles.id",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )

    current_soc: Mapped[Decimal] = mapped_column(
        Numeric(5, 2),
        nullable=False,
    )

    target_soc: Mapped[Decimal] = mapped_column(
        Numeric(5, 2),
        nullable=False,
    )

    required_energy_kwh: Mapped[Decimal | None] = mapped_column(
        Numeric(10, 3),
        nullable=True,
    )

    connector_capabilities: Mapped[list[dict[str, str]]] = mapped_column(
        JSONB,
        nullable=False,
    )

    earliest_start_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    departure_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    priority: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )

    status: Mapped[ChargingRequestStatus] = mapped_column(
        Enum(
            ChargingRequestStatus,
            name="charging_request_status",
            values_callable=lambda enum_class: [
                item.value for item in enum_class
            ],
        ),
        nullable=False,
        default=ChargingRequestStatus.PENDING,
        server_default=ChargingRequestStatus.PENDING.value,
    )

    source: Mapped[ChargingRequestSource] = mapped_column(
        Enum(
            ChargingRequestSource,
            name="charging_request_source",
            values_callable=lambda enum_class: [
                item.value for item in enum_class
            ],
        ),
        nullable=False,
        default=ChargingRequestSource.FORM,
        server_default=ChargingRequestSource.FORM.value,
    )

    idempotency_key: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )

    note: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    origin_latitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6), nullable=True)
    origin_longitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6), nullable=True)
    location_accuracy_m: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    location_observed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    preferred_station_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("charging_stations.id", ondelete="SET NULL"), nullable=True
    )
    max_search_radius_km: Mapped[Decimal] = mapped_column(
        Numeric(7, 2), nullable=False, default=Decimal("10"), server_default="10"
    )
    charge_immediately: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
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

    user: Mapped["User"] = relationship(
        back_populates="charging_requests",
    )

    vehicle: Mapped["Vehicle"] = relationship(
        back_populates="charging_requests",
    )

    schedules: Mapped[list["ChargingSchedule"]] = relationship(
        back_populates="charging_request",
    )

    sessions: Mapped[list["ChargingSession"]] = relationship(
        back_populates="charging_request",
    )
