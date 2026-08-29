import enum
import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.core.connectors import ConnectorType
from src.db.base import Base

if TYPE_CHECKING:
    from src.db.models.charger import Charger
    from src.db.models.vehicle import Vehicle


class CatalogStatus(enum.StrEnum):
    DRAFT = "draft"
    PUBLISHED = "published"
    RETIRED = "retired"


class ChargingMode(enum.StrEnum):
    AC = "ac"
    DC = "dc"


class VehicleModel(Base):
    """Versioned technical specification selected by residents."""

    __tablename__ = "vehicle_models"
    __table_args__ = (
        CheckConstraint("battery_capacity_kwh > 0", name="battery_capacity_positive"),
        CheckConstraint(
            "max_ac_power_kw IS NULL OR max_ac_power_kw > 0",
            name="max_ac_power_positive",
        ),
        CheckConstraint(
            "max_dc_power_kw IS NULL OR max_dc_power_kw > 0",
            name="max_dc_power_positive",
        ),
        CheckConstraint(
            "charging_efficiency > 0 AND charging_efficiency <= 1",
            name="charging_efficiency_range",
        ),
        CheckConstraint(
            "energy_consumption_kwh_per_100_km > 0",
            name="energy_consumption_positive",
        ),
        UniqueConstraint("code", "specification_version", name="uq_vehicle_model_version"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    manufacturer: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    variant: Mapped[str | None] = mapped_column(String(80), nullable=True)
    battery_capacity_kwh: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False)
    max_ac_power_kw: Mapped[Decimal | None] = mapped_column(Numeric(8, 2), nullable=True)
    max_dc_power_kw: Mapped[Decimal | None] = mapped_column(Numeric(8, 2), nullable=True)
    connector_types: Mapped[list[ConnectorType]] = mapped_column(JSONB, nullable=False, default=list)
    charging_efficiency: Mapped[Decimal] = mapped_column(
        Numeric(5, 4), nullable=False, default=Decimal("0.9000"), server_default="0.9000"
    )
    energy_consumption_kwh_per_100_km: Mapped[Decimal] = mapped_column(
        Numeric(7, 2), nullable=False, default=Decimal("20"), server_default="20"
    )
    source: Mapped[str] = mapped_column(String(255), nullable=False)
    specification_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[CatalogStatus] = mapped_column(
        Enum(CatalogStatus, name="catalog_status", values_callable=lambda c: [i.value for i in c]),
        nullable=False,
        default=CatalogStatus.DRAFT,
        server_default=CatalogStatus.DRAFT.value,
        index=True,
    )
    metadata_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    vehicles: Mapped[list["Vehicle"]] = relationship(back_populates="vehicle_model")


class ChargerType(Base):
    """Published charger template used to provision a station."""

    __tablename__ = "charger_types"
    __table_args__ = (
        CheckConstraint("rated_power_kw > 0", name="rated_power_positive"),
        CheckConstraint("connector_count > 0", name="connector_count_positive"),
        UniqueConstraint("code", "specification_version", name="uq_charger_type_version"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    charging_mode: Mapped[ChargingMode] = mapped_column(
        Enum(ChargingMode, name="charging_mode", values_callable=lambda c: [i.value for i in c]),
        nullable=False,
    )
    rated_power_kw: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False)
    connector_count: Mapped[int] = mapped_column(Integer, nullable=False)
    connector_type: Mapped[ConnectorType] = mapped_column(String(30), nullable=False)
    connector_max_power_kw: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False)
    power_sharing_policy: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    source: Mapped[str] = mapped_column(String(255), nullable=False)
    specification_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[CatalogStatus] = mapped_column(
        Enum(CatalogStatus, name="catalog_status", values_callable=lambda c: [i.value for i in c]),
        nullable=False,
        default=CatalogStatus.DRAFT,
        server_default=CatalogStatus.DRAFT.value,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    chargers: Mapped[list["Charger"]] = relationship(back_populates="charger_type")
