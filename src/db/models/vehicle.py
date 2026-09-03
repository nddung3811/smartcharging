import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import ENUM, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.core.connectors import ConnectorType
from src.db.base import Base

if TYPE_CHECKING:
    from src.db.models.catalog import VehicleModel
    from src.db.models.charging_request import ChargingRequest
    from src.db.models.charging_session import ChargingSession
    from src.db.models.user import User


class Vehicle(Base):
    """Xe điện thuộc sở hữu của cư dân."""

    __tablename__ = "vehicles"

    __table_args__ = (
        CheckConstraint(
            "battery_capacity_kwh > 0",
            name="battery_capacity_positive",
        ),
        CheckConstraint(
            "max_charging_power_kw > 0",
            name="max_charging_power_positive",
        ),
        CheckConstraint(
            "charging_efficiency > 0 "
            "AND charging_efficiency <= 1",
            name="charging_efficiency_range",
        ),
        CheckConstraint(
            "energy_consumption_kwh_per_100_km > 0",
            name="energy_consumption_positive",
        ),
        CheckConstraint(
            "soc_source IS NULL OR soc_source IN "
            "('manual', 'charging_session', 'telemetry', 'simulator', 'legacy')",
            name="soc_source_valid",
        ),
        UniqueConstraint(
            "user_id",
            "license_plate",
            name="uq_vehicles_user_license_plate",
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
            ondelete="CASCADE",
        ),
        nullable=False,
        index=True,
    )

    vehicle_model_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("vehicle_models.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    license_plate: Mapped[str | None] = mapped_column(
        String(30),
        nullable=True,
    )

    battery_capacity_kwh: Mapped[Decimal] = mapped_column(
        Numeric(8, 2),
        nullable=False,
    )

    max_charging_power_kw: Mapped[Decimal] = mapped_column(
        Numeric(8, 2),
        nullable=False,
    )

    connector_type: Mapped[ConnectorType] = mapped_column(
        ENUM(
            ConnectorType,
            name="connector_type",
            values_callable=lambda enum_class: [item.value for item in enum_class],
            create_type=False,
        ),
        nullable=False,
        default=ConnectorType.TYPE_2,
        server_default=ConnectorType.TYPE_2.value,
    )

    current_soc: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    soc_observed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    soc_source: Mapped[str | None] = mapped_column(String(30), nullable=True)

    charging_efficiency: Mapped[Decimal] = mapped_column(
        Numeric(5, 4),
        nullable=False,
        default=Decimal("0.9000"),
        server_default="0.9000",
    )
    energy_consumption_kwh_per_100_km: Mapped[Decimal] = mapped_column(
        Numeric(7, 2),
        nullable=False,
        default=Decimal("20"),
        server_default="20",
    )

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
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

    owner: Mapped["User"] = relationship(
        back_populates="vehicles",
    )

    vehicle_model: Mapped["VehicleModel"] = relationship(back_populates="vehicles")

    charging_requests: Mapped[list["ChargingRequest"]] = relationship(
        back_populates="vehicle",
    )

    charging_sessions: Mapped[list["ChargingSession"]] = relationship(
        back_populates="vehicle",
    )
