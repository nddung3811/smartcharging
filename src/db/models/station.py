import enum
import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy import CheckConstraint, DateTime, Enum, Numeric, String, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.db.base import Base

if TYPE_CHECKING:
    from src.db.models.charger import Charger
    from src.db.models.pricing import PricingPolicy


class StationStatus(enum.StrEnum):
    DRAFT = "draft"
    ACTIVE = "active"
    BUSY = "busy"
    INACTIVE = "inactive"
    MAINTENANCE = "maintenance"


class ChargingStation(Base):
    __tablename__ = "charging_stations"
    __table_args__ = (
        CheckConstraint("latitude >= -90 AND latitude <= 90", name="latitude_range"),
        CheckConstraint("longitude >= -180 AND longitude <= 180", name="longitude_range"),
        CheckConstraint("grid_power_limit_kw > 0", name="grid_power_limit_positive"),
        CheckConstraint("reserved_power_kw >= 0", name="reserved_power_non_negative"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(50), nullable=False, unique=True, index=True)
    provisioning_key: Mapped[str | None] = mapped_column(String(100), nullable=True, unique=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    address: Mapped[str | None] = mapped_column(String(255), nullable=True)
    latitude: Mapped[Decimal] = mapped_column(Numeric(9, 6), nullable=False)
    longitude: Mapped[Decimal] = mapped_column(Numeric(9, 6), nullable=False)
    timezone: Mapped[str] = mapped_column(String(50), nullable=False, default="Asia/Ho_Chi_Minh")
    status: Mapped[StationStatus] = mapped_column(
        Enum(StationStatus, name="station_status", values_callable=lambda c: [i.value for i in c]),
        nullable=False,
        default=StationStatus.DRAFT,
        server_default=StationStatus.DRAFT.value,
        index=True,
    )
    grid_power_limit_kw: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    reserved_power_kw: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), nullable=False, default=Decimal("0"), server_default="0"
    )
    operating_hours: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    metadata_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    chargers: Mapped[list["Charger"]] = relationship(
        back_populates="station", cascade="all, delete-orphan"
    )
    pricing_policies: Mapped[list["PricingPolicy"]] = relationship(back_populates="station")
