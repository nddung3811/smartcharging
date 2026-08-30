"""Persistent artifacts produced by the verified P-036 decision workflow."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from src.core.connectors import ConnectorType, normalize_connector
from src.db.base import Base


class VerifiedOffer(Base):
    """One solver-verified offer bound to an exact request and state version."""

    __tablename__ = "verified_offers"
    __table_args__ = (
        CheckConstraint(
            "status IN ('verified_feasible', 'stale', 'accepted', 'rejected')",
            name="status_valid",
        ),
        UniqueConstraint("request_id", "offer_identity", "source_version", name="uq_verified_offer_identity"),
        Index("ix_verified_offers_user_request", "user_id", "request_id"),
        Index("ix_verified_offers_request_status", "request_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    request_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("charging_requests.id", ondelete="CASCADE"), nullable=False
    )
    optimization_run_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("optimization_runs.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    station_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("charging_stations.id", ondelete="RESTRICT"), nullable=False
    )
    station_name: Mapped[str] = mapped_column(String(120), nullable=False)
    station_address: Mapped[str | None] = mapped_column(String(255), nullable=True)
    charger_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("chargers.id", ondelete="RESTRICT"), nullable=False
    )
    connector_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("charger_connectors.id", ondelete="RESTRICT"),
        nullable=False,
    )
    charger_code: Mapped[str] = mapped_column(String(50), nullable=False)
    connector_number: Mapped[int] = mapped_column(Integer, nullable=False)
    offer_identity: Mapped[str] = mapped_column(String(255), nullable=False)
    source_version: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="verified_feasible")
    routing_source: Mapped[str] = mapped_column(String(40), nullable=False)
    route_distance_km: Mapped[Decimal] = mapped_column(Numeric(9, 2), nullable=False)
    travel_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    arrival_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    charging_start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completion_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    solver_payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    evidence_payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    @property
    def economics(self) -> dict[str, Any]:
        value = self.solver_payload.get("economics", {})
        return value if isinstance(value, dict) else {}

    @property
    def operator_energy_cost(self) -> Decimal | None:
        value = self.economics.get("operator_energy_cost")
        return Decimal(str(value)) if value is not None else None

    @property
    def user_energy_fee(self) -> Decimal | None:
        value = self.economics.get("user_energy_fee")
        return Decimal(str(value)) if value is not None else None

    @property
    def economic_rank(self) -> int | None:
        value = self.economics.get("economic_rank")
        return int(value) if value is not None else None

    @property
    def canonical_rank(self) -> int | None:
        value = self.economics.get("canonical_rank")
        return int(value) if value is not None else None

    @property
    def optimization_status(self) -> str | None:
        value = self.solver_payload.get("offer", {}).get("optimization_status")
        return str(value) if value is not None else None

    @property
    def verification_status(self) -> str | None:
        value = self.solver_payload.get("offer", {}).get("verification_status")
        return str(value) if value is not None else None

    @property
    def highest_proven_stage(self) -> str | None:
        value = self.solver_payload.get("offer", {}).get("highest_proven_stage")
        return str(value) if value is not None else None

    @property
    def evidence_refs(self) -> list[str]:
        records = self.evidence_payload.get("grounded_message", {}).get("evidence_refs", [])
        refs: list[str] = []
        for record in records if isinstance(records, list) else []:
            value = record.get("evidence_id") if isinstance(record, dict) else None
            if value:
                refs.append(str(value))
        return refs

    @property
    def diagnostic_reasons(self) -> list[str]:
        records = self.evidence_payload.get("grounded_message", {}).get(
            "supporting_evidence", []
        )
        reasons: list[str] = []
        for record in records if isinstance(records, list) else []:
            fields = record.get("factual_fields", []) if isinstance(record, dict) else []
            for field in fields if isinstance(fields, list) else []:
                if not isinstance(field, dict) or field.get("name") != "reason_code":
                    continue
                value = str(field.get("value") or "")
                if value and value != "NONE" and value not in reasons:
                    reasons.append(value)
        return reasons

    @property
    def currency(self) -> str:
        return str(self.economics.get("currency") or "VND")

    @property
    def connector_max_power_kw(self) -> Decimal | None:
        value = self.solver_payload.get("connector_max_power_kw")
        return Decimal(str(value)) if value is not None else None

    @property
    def connector_type(self) -> ConnectorType | None:
        value = self.solver_payload.get("connector_type")
        return normalize_connector(value) if value is not None else None

    @property
    def requested_energy_kwh(self) -> Decimal | None:
        value = self.solver_payload.get("requested_energy_kwh")
        return Decimal(str(value)) if value is not None else None

    @property
    def verified_energy_kwh(self) -> Decimal | None:
        value = self.solver_payload.get("verified_energy_kwh")
        return Decimal(str(value)) if value is not None else None

    @property
    def requested_target_soc(self) -> Decimal | None:
        value = self.solver_payload.get("requested_target_soc")
        return Decimal(str(value)) if value is not None else None

    @property
    def expected_final_soc(self) -> Decimal | None:
        value = self.solver_payload.get("expected_final_soc")
        return Decimal(str(value)) if value is not None else None

    @property
    def is_partial_fulfillment(self) -> bool:
        return self.solver_payload.get("is_partial_fulfillment") is True


class OptimizationRun(Base):
    """Immutable audit summary of one verified recommendation execution."""

    __tablename__ = "optimization_runs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('running', 'succeeded', 'failed', 'infeasible', 'unresolved')",
            name="status_valid",
        ),
        Index("ix_optimization_runs_user_created", "user_id", "created_at"),
        Index("ix_optimization_runs_request_created", "request_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    request_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("charging_requests.id", ondelete="CASCADE"), nullable=False
    )
    trigger_reason: Mapped[str] = mapped_column(String(50), nullable=False)
    input_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    input_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    network_snapshot_version: Mapped[str | None] = mapped_column(Text, nullable=True)
    objective_version: Mapped[str] = mapped_column(String(50), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="running")
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(80), nullable=True)
    solver_metadata: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    result_summary: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class VerifiedActionProposal(Base):
    """Non-binding proposal; only an approval/domain transaction may commit it."""

    __tablename__ = "verified_action_proposals"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending_approval', 'approved', 'rejected', 'committed', 'stale')",
            name="status_valid",
        ),
        UniqueConstraint("offer_id", name="uq_verified_action_proposal_offer"),
        Index("ix_verified_action_proposals_user_status", "user_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    request_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("charging_requests.id", ondelete="CASCADE"), nullable=False
    )
    offer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("verified_offers.id", ondelete="RESTRICT"), nullable=False
    )
    source_version: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending_approval")
    non_binding: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    proposal_payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    committed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
