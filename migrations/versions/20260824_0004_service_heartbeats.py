"""Create service heartbeat records.

Revision ID: 20260824_0004
Revises: 20260824_0003
Create Date: 2026-08-24
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20260824_0004"
down_revision: str | None = "20260824_0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "service_heartbeats",
        sa.Column("service_id", sa.String(length=140), nullable=False),
        sa.Column("service_kind", sa.String(length=40), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_heartbeat_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("service_id"),
    )
    op.create_index(
        "ix_service_heartbeats_kind_updated",
        "service_heartbeats",
        ["service_kind", "last_heartbeat_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_service_heartbeats_kind_updated", table_name="service_heartbeats")
    op.drop_table("service_heartbeats")
