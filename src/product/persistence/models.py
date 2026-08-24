from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utc_now() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class DriverSessionRow(Base):
    __tablename__ = "driver_sessions"

    session_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    requests: Mapped[list[ProductRequestRow]] = relationship(back_populates="driver_session")


class UserAccountRow(Base):
    __tablename__ = "user_accounts"

    account_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    email: Mapped[str] = mapped_column(String(320), nullable=False, unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(String(300), nullable=False)
    driver_session_id: Mapped[str | None] = mapped_column(
        ForeignKey("driver_sessions.session_id", ondelete="RESTRICT"), nullable=True, unique=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class ProductRequestRow(Base):
    __tablename__ = "product_requests"

    request_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    driver_session_id: Mapped[str] = mapped_column(
        ForeignKey("driver_sessions.session_id", ondelete="CASCADE"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="REQUESTED")
    utterance: Mapped[str] = mapped_column(Text, nullable=False)
    projection: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    driver_session: Mapped[DriverSessionRow] = relationship(back_populates="requests")
    turns: Mapped[list[ConversationTurnRow]] = relationship(
        back_populates="request", cascade="all, delete-orphan", order_by="ConversationTurnRow.ordinal"
    )


class ConversationTurnRow(Base):
    __tablename__ = "conversation_turns"
    __table_args__ = (UniqueConstraint("request_id", "ordinal", name="uq_conversation_request_ordinal"),)

    turn_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    request_id: Mapped[str] = mapped_column(
        ForeignKey("product_requests.request_id", ondelete="CASCADE"), nullable=False, index=True
    )
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    request: Mapped[ProductRequestRow] = relationship(back_populates="turns")


class ProductEventRow(Base):
    __tablename__ = "product_events"
    __table_args__ = (Index("ix_product_events_request_sequence", "request_id", "sequence"),)

    sequence: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_id: Mapped[str] = mapped_column(String(80), nullable=False, unique=True)
    request_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    event_type: Mapped[str] = mapped_column(String(80), nullable=False)
    source: Mapped[str] = mapped_column(String(40), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class IdempotencyRow(Base):
    __tablename__ = "idempotency_records"
    __table_args__ = (UniqueConstraint("scope", "idempotency_key", name="uq_idempotency_scope_key"),)

    record_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    scope: Mapped[str] = mapped_column(String(80), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    request_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    response_payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class ServiceHeartbeatRow(Base):
    __tablename__ = "service_heartbeats"
    __table_args__ = (Index("ix_service_heartbeats_kind_updated", "service_kind", "last_heartbeat_at"),)

    service_id: Mapped[str] = mapped_column(String(140), primary_key=True)
    service_kind: Mapped[str] = mapped_column(String(40), nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    last_heartbeat_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class StationCatalogSnapshotRow(Base):
    __tablename__ = "station_catalog_snapshots"

    snapshot_version: Mapped[str] = mapped_column(String(80), primary_key=True)
    source_checksum: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    source_name: Mapped[str] = mapped_column(String(200), nullable=False)
    station_count: Mapped[int] = mapped_column(Integer, nullable=False)
    imported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class StationCatalogRow(Base):
    __tablename__ = "station_catalog"
    __table_args__ = (
        Index("ix_station_catalog_province_name", "province_code", "name"),
        Index("ix_station_catalog_coordinates", "latitude", "longitude"),
    )

    station_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    snapshot_version: Mapped[str] = mapped_column(
        ForeignKey("station_catalog_snapshots.snapshot_version", ondelete="RESTRICT"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(300), nullable=False, index=True)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    latitude: Mapped[float] = mapped_column(nullable=False)
    longitude: Mapped[float] = mapped_column(nullable=False)
    connector_types: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    charger_count: Mapped[int] = mapped_column(Integer, nullable=False)
    charger_power_kw: Mapped[float] = mapped_column(nullable=False)
    site_power_kw: Mapped[float] = mapped_column(nullable=False)
    province_code: Mapped[str | None] = mapped_column(String(30), nullable=True, index=True)
    commune_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    provenance: Mapped[str] = mapped_column(Text, nullable=False)
    config_src: Mapped[str | None] = mapped_column(Text, nullable=True)
    connector_provenance: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    operational_status: Mapped[str] = mapped_column(String(40), nullable=False, default="TELEMETRY_UNKNOWN")


class OptimizationJobRow(Base):
    __tablename__ = "optimization_jobs"
    __table_args__ = (
        UniqueConstraint("deduplication_key", name="uq_optimization_jobs_deduplication_key"),
        Index("ix_optimization_jobs_claim", "status", "available_at", "created_at"),
    )

    job_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    request_id: Mapped[str] = mapped_column(
        ForeignKey("product_requests.request_id", ondelete="CASCADE"), nullable=False, index=True
    )
    trigger_event_id: Mapped[str] = mapped_column(String(80), nullable=False)
    reason: Mapped[str] = mapped_column(String(80), nullable=False)
    deduplication_key: Mapped[str] = mapped_column(String(160), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="QUEUED")
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    worker_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    input_snapshot_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_error_code: Mapped[str | None] = mapped_column(String(80), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class OptimizationRunRow(Base):
    __tablename__ = "optimization_runs"

    run_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    job_id: Mapped[str] = mapped_column(
        ForeignKey("optimization_jobs.job_id", ondelete="CASCADE"), nullable=False, index=True
    )
    request_id: Mapped[str] = mapped_column(
        ForeignKey("product_requests.request_id", ondelete="CASCADE"), nullable=False, index=True
    )
    trigger_reason: Mapped[str] = mapped_column(String(80), nullable=False)
    network_snapshot_version: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    input_snapshot: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    objective_version: Mapped[str] = mapped_column(String(80), nullable=False)
    solver_metadata: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)


class RecommendationOfferRow(Base):
    __tablename__ = "recommendation_offers"
    __table_args__ = (
        UniqueConstraint("optimization_run_id", "request_id", "station_id", name="uq_offer_run_request_station"),
        Index("ix_recommendation_offers_current", "request_id", "invalidated_at", "rank"),
    )

    offer_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    optimization_run_id: Mapped[str] = mapped_column(
        ForeignKey("optimization_runs.run_id", ondelete="CASCADE"), nullable=False, index=True
    )
    request_id: Mapped[str] = mapped_column(
        ForeignKey("product_requests.request_id", ondelete="CASCADE"), nullable=False
    )
    station_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    charger_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    rank: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False)
    source_version: Mapped[str] = mapped_column(String(160), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    invalidated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    invalidation_reason: Mapped[str | None] = mapped_column(String(120), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class PolicyRunResultRow(Base):
    __tablename__ = "policy_run_results"
    __table_args__ = (
        UniqueConstraint("optimization_run_id", "policy_id", name="uq_policy_result_run_policy"),
    )

    result_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    optimization_run_id: Mapped[str] = mapped_column(
        ForeignKey("optimization_runs.run_id", ondelete="CASCADE"), nullable=False, index=True
    )
    network_snapshot_version: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    policy_id: Mapped[str] = mapped_column(String(80), nullable=False)
    policy_version: Mapped[str] = mapped_column(String(80), nullable=False)
    request_denominator: Mapped[int] = mapped_column(Integer, nullable=False)
    metrics: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
