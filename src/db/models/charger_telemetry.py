import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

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
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.db.base import Base


if TYPE_CHECKING:
    from src.db.models.charger import Charger
    from src.db.models.charging_session import ChargingSession


class ChargerTelemetry(Base):
    """Dữ liệu đo theo thời gian của cột sạc."""

    __tablename__ = "charger_telemetry"

    __table_args__ = (
        CheckConstraint(
            "power_kw IS NULL OR power_kw >= 0",
            name="power_non_negative",
        ),
        CheckConstraint(
            "energy_kwh IS NULL OR energy_kwh >= 0",
            name="energy_non_negative",
        ),
        CheckConstraint(
            "soc IS NULL OR (soc >= 0 AND soc <= 100)",
            name="soc_range",
        ),
        Index(
            "ix_charger_telemetry_charger_measured_at",
            "charger_id",
            "measured_at",
        ),
        Index(
            "ix_charger_telemetry_session_measured_at",
            "charging_session_id",
            "measured_at",
        ),
    )

    id: Mapped[int] = mapped_column(
        BigInteger,
        primary_key=True,
        autoincrement=True,
    )

    charger_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "chargers.id",
            ondelete="CASCADE",
        ),
        nullable=False,
    )
    connector_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("charger_connectors.id", ondelete="CASCADE"), nullable=True, index=True
    )

    charging_session_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "charging_sessions.id",
            ondelete="SET NULL",
        ),
        nullable=True,
    )

    measured_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    status: Mapped[str | None] = mapped_column(
        String(30),
        nullable=True,
    )

    power_kw: Mapped[Decimal | None] = mapped_column(
        Numeric(8, 2),
        nullable=True,
    )

    voltage: Mapped[Decimal | None] = mapped_column(
        Numeric(8, 2),
        nullable=True,
    )

    current_amp: Mapped[Decimal | None] = mapped_column(
        Numeric(8, 2),
        nullable=True,
    )

    energy_kwh: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 3),
        nullable=True,
    )

    soc: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 2),
        nullable=True,
    )

    connector_temperature: Mapped[Decimal | None] = mapped_column(
        Numeric(8, 2),
        nullable=True,
    )

    raw_payload: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB,
        nullable=True,
    )

    charger: Mapped["Charger"] = relationship(
        back_populates="telemetry_records",
    )

    charging_session: Mapped["ChargingSession | None"] = relationship(
        back_populates="telemetry_records",
    )
