"""Provenance-preserving station discovery import models."""

from __future__ import annotations

import enum
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from src.db.base import Base


class ImportSnapshotStatus(enum.StrEnum):
    IMPORTING = "importing"
    COMPLETED = "completed"
    FAILED = "failed"


class DiscoveryPromotionStatus(enum.StrEnum):
    DISCOVERED = "discovered"
    PROVISIONED_DEMO = "provisioned_demo"
    PROMOTED_VERIFIED = "promoted_verified"
    CONFLICTED = "conflicted"


class DataImportSnapshot(Base):
    """Immutable identity and outcome of one source dataset version."""

    __tablename__ = "data_import_snapshots"
    __table_args__ = (
        UniqueConstraint(
            "dataset_name",
            "dataset_version",
            "capability_profile_version",
            name="uq_import_snapshot_dataset_version_profile",
        ),
        UniqueConstraint(
            "dataset_name",
            "checksum_sha256",
            "capability_profile_version",
            name="uq_import_snapshot_dataset_checksum_profile",
        ),
        CheckConstraint("source_row_count >= 0", name="source_row_count_non_negative"),
        CheckConstraint("valid_row_count >= 0", name="valid_row_count_non_negative"),
        CheckConstraint("rejected_row_count >= 0", name="rejected_row_count_non_negative"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    dataset_name: Mapped[str] = mapped_column(String(80), nullable=False)
    dataset_version: Mapped[str] = mapped_column(String(80), nullable=False)
    checksum_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    source_identity: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    capability_profile_version: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default=ImportSnapshotStatus.IMPORTING.value)
    source_row_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    valid_row_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rejected_row_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    report_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class StationDiscoveryRecord(Base):
    """Dataset-scoped discovery projection; never the operational source of truth."""

    __tablename__ = "station_discovery_records"
    __table_args__ = (
        UniqueConstraint("snapshot_id", "source_record_id", name="uq_discovery_snapshot_record"),
        CheckConstraint("latitude >= -90 AND latitude <= 90", name="latitude_range"),
        CheckConstraint("longitude >= -180 AND longitude <= 180", name="longitude_range"),
        CheckConstraint("raw_max_power_kw IS NULL OR raw_max_power_kw > 0", name="raw_power_positive"),
        CheckConstraint("raw_connector_count >= 0", name="raw_connector_count_non_negative"),
        CheckConstraint("demo_site_power_kw > 0", name="demo_site_power_positive"),
        Index("ix_discovery_snapshot_latitude_id", "snapshot_id", "latitude", "id"),
        Index("ix_discovery_snapshot_longitude_id", "snapshot_id", "longitude", "id"),
        Index("ix_discovery_snapshot_status_id", "snapshot_id", "source_status", "id"),
        Index(
            "ix_discovery_capability_connectors_gin",
            "capability_connector_types",
            postgresql_using="gin",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    snapshot_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("data_import_snapshots.id", ondelete="RESTRICT"),
        nullable=False,
    )
    source_record_id: Mapped[str] = mapped_column(String(100), nullable=False)
    station_code: Mapped[str] = mapped_column(String(80), nullable=False)
    name: Mapped[str] = mapped_column(String(500), nullable=False)
    operator: Mapped[str | None] = mapped_column(String(120), nullable=True)
    province_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    latitude: Mapped[Decimal] = mapped_column(Numeric(10, 7), nullable=False)
    longitude: Mapped[Decimal] = mapped_column(Numeric(10, 7), nullable=False)
    h3_r8: Mapped[str | None] = mapped_column(String(20), nullable=True, index=True)
    raw_current_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    raw_max_power_kw: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    raw_connector_count: Mapped[int] = mapped_column(Integer, nullable=False)
    raw_connector_types: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    vehicle_class: Mapped[str | None] = mapped_column(String(30), nullable=True)
    source_status: Mapped[str] = mapped_column(String(30), nullable=False)
    raw_payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    capability_profile_version: Mapped[str] = mapped_column(String(80), nullable=False)
    capability_profile_kind: Mapped[str] = mapped_column(String(30), nullable=False)
    capability_connector_types: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    demo_site_power_kw: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    demo_equipment: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    capability_provenance: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    promotion_status: Mapped[str] = mapped_column(
        String(30), nullable=False, default=DiscoveryPromotionStatus.DISCOVERED.value
    )
    operational_station_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("charging_stations.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
