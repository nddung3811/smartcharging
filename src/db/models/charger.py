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
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.db.base import Base

if TYPE_CHECKING:
    from src.db.models.catalog import ChargerType
    from src.db.models.charging_schedule import ChargingSchedule
    from src.db.models.charging_session import ChargingSession
    from src.db.models.charger_telemetry import ChargerTelemetry
    from src.db.models.station import ChargingStation

class ChargerStatus(str, enum.Enum):
    """Trạng thái vận hành của cột sạc."""

    AVAILABLE = "available"
    RESERVED = "reserved"
    CHARGING = "charging"
    OFFLINE = "offline"
    FAULTED = "faulted"
    MAINTENANCE = "maintenance"


class ConnectorType(str, enum.Enum):
    """Các loại đầu nối được hệ thống hỗ trợ."""

    TYPE_2 = "type_2"
    CCS2 = "ccs2"
    CHADEMO = "chademo"
    GB_T = "gb_t"
    OTHER = "other"


class ConnectorStatus(str, enum.Enum):
    AVAILABLE = "available"
    PLUGGED = "plugged"
    OCCUPIED = "occupied"
    UNAVAILABLE = "unavailable"
    FAULTED = "faulted"


class Charger(Base):
    """Thông tin cấu hình và trạng thái hiện tại của cột sạc."""

    __tablename__ = "chargers"

    __table_args__ = (
        CheckConstraint(
            "max_power_kw > 0",
            name="max_power_positive",
        ),
        CheckConstraint(
            "current_power_kw >= 0",
            name="current_power_non_negative",
        ),
        CheckConstraint(
            "current_power_kw <= max_power_kw",
            name="current_power_within_limit",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    station_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("charging_stations.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    charger_type_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("charger_types.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    code: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        unique=True,
        index=True,
    )

    name: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )

    status: Mapped[ChargerStatus] = mapped_column(
        Enum(
            ChargerStatus,
            name="charger_status",
            values_callable=lambda enum_class: [
                item.value for item in enum_class
            ],
        ),
        nullable=False,
        default=ChargerStatus.AVAILABLE,
        server_default=ChargerStatus.AVAILABLE.value,
        index=True,
    )

    connector_type: Mapped[ConnectorType] = mapped_column(
        Enum(
            ConnectorType,
            name="connector_type",
            values_callable=lambda enum_class: [
                item.value for item in enum_class
            ],
        ),
        nullable=False,
        default=ConnectorType.TYPE_2,
        server_default=ConnectorType.TYPE_2.value,
    )

    max_power_kw: Mapped[Decimal] = mapped_column(
        Numeric(8, 2),
        nullable=False,
    )

    current_power_kw: Mapped[Decimal] = mapped_column(
        Numeric(8, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default="0.00",
    )

    location: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )

    is_enabled: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )

    last_seen_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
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

    schedules: Mapped[list["ChargingSchedule"]] = relationship(
        back_populates="charger",
    )


    sessions: Mapped[list["ChargingSession"]] = relationship(
        back_populates="charger",
    )

    telemetry_records: Mapped[list["ChargerTelemetry"]] = relationship(
        back_populates="charger",
    )

    station: Mapped["ChargingStation"] = relationship(back_populates="chargers")
    charger_type: Mapped["ChargerType"] = relationship(back_populates="chargers")
    connectors: Mapped[list["ChargerConnector"]] = relationship(
        back_populates="charger", cascade="all, delete-orphan", order_by="ChargerConnector.connector_number"
    )


class ChargerConnector(Base):
    """Physical port; plug/unplug, scheduling and locking happen at this level."""

    __tablename__ = "charger_connectors"
    __table_args__ = (
        CheckConstraint("max_power_kw > 0", name="max_power_positive"),
        CheckConstraint("current_power_kw >= 0", name="current_power_non_negative"),
        CheckConstraint("current_power_kw <= max_power_kw", name="current_power_within_limit"),
        UniqueConstraint("charger_id", "connector_number", name="uq_charger_connector_number"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    charger_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("chargers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    connector_number: Mapped[int] = mapped_column(Integer, nullable=False)
    connector_type: Mapped[ConnectorType] = mapped_column(
        Enum(ConnectorType, name="connector_type", values_callable=lambda c: [i.value for i in c]),
        nullable=False,
    )
    max_power_kw: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False)
    current_power_kw: Mapped[Decimal] = mapped_column(
        Numeric(8, 2), nullable=False, default=Decimal("0"), server_default="0"
    )
    status: Mapped[ConnectorStatus] = mapped_column(
        Enum(ConnectorStatus, name="connector_status", values_callable=lambda c: [i.value for i in c]),
        nullable=False,
        default=ConnectorStatus.AVAILABLE,
        server_default=ConnectorStatus.AVAILABLE.value,
        index=True,
    )
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    charger: Mapped["Charger"] = relationship(back_populates="connectors")
