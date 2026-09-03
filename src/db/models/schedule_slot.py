import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.db.base import Base

if TYPE_CHECKING:
    from src.db.models.charging_schedule import ChargingSchedule


class ScheduleSlot(Base):
    """Phân bổ công suất trong một khoảng thời gian của lịch sạc."""

    __tablename__ = "schedule_slots"

    __table_args__ = (
        CheckConstraint(
            "end_time > start_time",
            name="valid_slot_window",
        ),
        CheckConstraint(
            "planned_power_kw >= 0",
            name="planned_power_non_negative",
        ),
        CheckConstraint(
            "planned_energy_kwh >= 0",
            name="planned_energy_non_negative",
        ),
        CheckConstraint(
            "electricity_price IS NULL "
            "OR electricity_price >= 0",
            name="electricity_price_non_negative",
        ),
        CheckConstraint(
            "estimated_cost IS NULL "
            "OR estimated_cost >= 0",
            name="estimated_cost_non_negative",
        ),
        CheckConstraint(
            "sequence_number > 0",
            name="sequence_number_positive",
        ),
        UniqueConstraint(
            "schedule_id",
            "sequence_number",
            name="uq_schedule_slots_schedule_sequence",
        ),
        UniqueConstraint(
            "schedule_id",
            "start_time",
            name="uq_schedule_slots_schedule_start_time",
        ),
        Index(
            "ix_schedule_slots_schedule_window",
            "schedule_id",
            "start_time",
            "end_time",
        ),
        Index(
            "ix_schedule_slots_start_time",
            "start_time",
        ),
    )

    id: Mapped[int] = mapped_column(
        BigInteger,
        primary_key=True,
        autoincrement=True,
    )

    schedule_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "charging_schedules.id",
            ondelete="CASCADE",
        ),
        nullable=False,
    )

    start_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    end_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    planned_power_kw: Mapped[Decimal] = mapped_column(
        Numeric(8, 2),
        nullable=False,
    )

    planned_energy_kwh: Mapped[Decimal] = mapped_column(
        Numeric(10, 3),
        nullable=False,
    )

    electricity_price: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 4),
        nullable=True,
    )

    estimated_cost: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 2),
        nullable=True,
    )

    sequence_number: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    schedule: Mapped["ChargingSchedule"] = relationship(
        back_populates="slots",
    )
