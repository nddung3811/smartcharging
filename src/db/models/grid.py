import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from src.db.base import Base


class GridTelemetry(Base):
    """Dữ liệu tải lưới nội khu theo thời gian."""

    __tablename__ = "grid_telemetry"

    __table_args__ = (
        CheckConstraint(
            "base_load_kw >= 0",
            name="base_load_non_negative",
        ),
        CheckConstraint(
            "ev_load_kw >= 0",
            name="ev_load_non_negative",
        ),
        CheckConstraint(
            "total_load_kw >= 0",
            name="total_load_non_negative",
        ),
        CheckConstraint(
            "power_limit_kw > 0",
            name="power_limit_positive",
        ),
        Index(
            "ix_grid_telemetry_measured_at",
            "measured_at",
        ),
    )

    id: Mapped[int] = mapped_column(
        BigInteger,
        primary_key=True,
        autoincrement=True,
    )
    station_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("charging_stations.id", ondelete="CASCADE"), nullable=False, index=True
    )

    measured_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    base_load_kw: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        nullable=False,
    )

    ev_load_kw: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        nullable=False,
    )

    total_load_kw: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        nullable=False,
    )

    power_limit_kw: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        nullable=False,
    )

    source: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        default="simulator",
        server_default="simulator",
    )

    raw_payload: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB,
        nullable=True,
    )
