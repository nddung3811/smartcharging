"""add verified P-036 decision artifacts

Revision ID: f03600000001
Revises: e9b1c3d5f7a9
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "f03600000001"
down_revision: str | Sequence[str] | None = "e9b1c3d5f7a9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "verified_offers",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("request_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("station_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("station_name", sa.String(length=120), nullable=False),
        sa.Column("station_address", sa.String(length=255), nullable=True),
        sa.Column("charger_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("connector_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("charger_code", sa.String(length=50), nullable=False),
        sa.Column("connector_number", sa.Integer(), nullable=False),
        sa.Column("offer_identity", sa.String(length=255), nullable=False),
        sa.Column("source_version", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("routing_source", sa.String(length=40), nullable=False),
        sa.Column("route_distance_km", sa.Numeric(precision=9, scale=2), nullable=False),
        sa.Column("travel_minutes", sa.Integer(), nullable=False),
        sa.Column("arrival_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("charging_start_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completion_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("solver_payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("evidence_payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "status IN ('verified_feasible', 'stale', 'accepted', 'rejected')",
            name=op.f("ck_verified_offers_status_valid"),
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["request_id"], ["charging_requests.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["station_id"], ["charging_stations.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["charger_id"], ["chargers.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["connector_id"], ["charger_connectors.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("request_id", "offer_identity", "source_version", name="uq_verified_offer_identity"),
    )
    op.create_index("ix_verified_offers_user_request", "verified_offers", ["user_id", "request_id"])
    op.create_index("ix_verified_offers_request_status", "verified_offers", ["request_id", "status"])

    op.create_table(
        "verified_action_proposals",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("request_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("offer_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("source_version", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("non_binding", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("proposal_payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("committed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('pending_approval', 'approved', 'rejected', 'committed', 'stale')",
            name=op.f("ck_verified_action_proposals_status_valid"),
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["request_id"], ["charging_requests.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["offer_id"], ["verified_offers.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("offer_id", name="uq_verified_action_proposal_offer"),
    )
    op.create_index(
        "ix_verified_action_proposals_user_status",
        "verified_action_proposals",
        ["user_id", "status"],
    )


def downgrade() -> None:
    op.drop_index("ix_verified_action_proposals_user_status", table_name="verified_action_proposals")
    op.drop_table("verified_action_proposals")
    op.drop_index("ix_verified_offers_request_status", table_name="verified_offers")
    op.drop_index("ix_verified_offers_user_request", table_name="verified_offers")
    op.drop_table("verified_offers")
