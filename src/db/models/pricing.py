import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Numeric, String, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.db.base import Base

if TYPE_CHECKING:
    from src.db.models.station import ChargingStation


DEFAULT_IDLE_FEE_TIERS: list[dict[str, Any]] = [
    {"from_minute": 1, "to_minute": 10, "rate_vnd_per_minute": 0},
    {"from_minute": 11, "to_minute": 60, "rate_vnd_per_minute": 1000},
    {"from_minute": 61, "to_minute": 120, "rate_vnd_per_minute": 2000},
    {"from_minute": 121, "to_minute": None, "rate_vnd_per_minute": 4000},
]


class PricingPolicy(Base):
    __tablename__ = "pricing_policies"
    __table_args__ = (
        CheckConstraint("energy_rate_vnd_per_kwh >= 0", name="energy_rate_non_negative"),
        CheckConstraint("version > 0", name="version_positive"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    station_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("charging_stations.id", ondelete="CASCADE"), nullable=True, index=True
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    version: Mapped[int] = mapped_column(nullable=False, default=1)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="VND", server_default="VND")
    energy_rate_vnd_per_kwh: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("3858"), server_default="3858"
    )
    idle_fee_tiers: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=lambda: list(DEFAULT_IDLE_FEE_TIERS)
    )
    effective_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    effective_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    station: Mapped["ChargingStation | None"] = relationship(back_populates="pricing_policies")
